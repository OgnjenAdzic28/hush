"""Optional local speech input. Never opens a device on import."""

import asyncio
from collections import deque
import wave
import numpy as np

RATE = 16000
BLOCK = 512


def read_audio(path):
    with wave.open(str(path), "rb") as source:
        if (source.getnchannels(), source.getframerate(), source.getsampwidth()) != (
            1,
            RATE,
            2,
        ):
            raise ValueError("Use 16 kHz mono 16-bit PCM WAV")
        if source.getnframes() > RATE * 60:
            raise ValueError("Audio exceeds one minute")
        return (
            np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").astype(
                np.float32
            )
            / 32768
        )


class Gate:
    """32 ms blocks with pre-roll. Drop an overlong command instead of acting on a fragment."""

    def __init__(self, floor=0.009):
        self.floor = floor
        self.reset()

    def reset(self):
        self.pre = deque(maxlen=10)
        self.frames = []
        self.quiet = self.loud = 0
        self.dropping = False

    def feed(self, frame):
        voiced = np.mean(frame * frame) >= self.floor**2
        self.quiet = 0 if voiced else self.quiet + 1
        if self.dropping:
            if self.quiet >= 20:
                self.reset()
            return
        if not self.frames:
            self.pre.append(frame)
            if not voiced:
                return
            self.frames = list(self.pre)
        else:
            self.frames.append(frame)
        self.loud += int(voiced)
        if len(self.frames) > 940:
            self.reset()
            self.dropping = True
            raise ValueError("Command was too long. Pause and repeat.")
        if self.quiet >= 20:
            audio = np.concatenate(self.frames) if self.loud >= 4 else None
            self.reset()
            return audio


class Speech:
    def __init__(self, model, language=None, *, download=False):
        from faster_whisper import WhisperModel

        self.language = language
        # Give English models the context that isolated one-word controls lack.
        self.prompt = (
            "Hush. Status. Pause task. Resume task. Stop task. Read. Check. Change task."
            if language == "en" or (not language and str(model).endswith(".en"))
            else None
        )
        self.model = WhisperModel(
            model,
            device="cpu",
            compute_type="int8",
            cpu_threads=2,
            local_files_only=not download,
        )

    def transcribe(self, audio):
        if not len(audio) or np.max(np.abs(audio)) < 0.001:
            return ""
        # Short recordings can start or stop mid speech-detector window.
        # Give the detector the same quiet context as an open mic.
        buffered = np.pad(audio, (RATE * 280 // 1000, RATE * 600 // 1000))
        segments, _ = self.model.transcribe(
            buffered,
            language=self.language,
            initial_prompt=self.prompt,
            beam_size=1,
            condition_on_previous_text=False,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 450},
        )
        return " ".join(
            s.text.strip() for s in segments if s.no_speech_prob < 0.65
        ).strip()


async def listen(speech, callback, emit, floor):
    import sounddevice as sd

    loop = asyncio.get_running_loop()
    gate = Gate(floor)
    utterances = asyncio.Queue(maxsize=3)

    def push(block, broken):
        if broken:
            gate.reset()
            gate.dropping = True
            emit({"error": "Audio overflow. Pause and repeat."})
            return
        try:
            chunk = gate.feed(block)
            if chunk is not None:
                utterances.put_nowait(chunk)
        except asyncio.QueueFull:
            emit({"error": "Transcription busy. Repeat the last command."})
        except ValueError as e:
            emit({"error": str(e)})

    def capture(data, frames, timing, status):
        loop.call_soon_threadsafe(push, data[:, 0].copy(), bool(status))

    with sd.InputStream(
        channels=1, samplerate=RATE, dtype="float32", blocksize=BLOCK, callback=capture
    ):
        emit({"listening": True})
        while True:
            audio = await utterances.get()
            text = await asyncio.to_thread(speech.transcribe, audio)
            if text:
                callback(text)
