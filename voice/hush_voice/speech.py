"""Optional local speech input. Never opens a device on import."""

import asyncio
import platform
from collections import deque
import wave
import numpy as np

from .decoder import Decoder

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
    def __init__(self, model, language=None, *, download=False, accelerate=True):
        from faster_whisper import WhisperModel

        self.language = language
        # Give English models the context that isolated one-word controls lack.
        self.prompt = (
            "Hush. Status. Pause task. Resume task. Stop task. Change task."
            if language == "en" or (not language and str(model).endswith(".en"))
            else None
        )
        self.name = model
        self.metal = False
        if (accelerate and not download and model == "base.en"
                and platform.system() == "Darwin" and platform.machine() == "arm64"):
            import ctranslate2
            try:
                if "float16" in ctranslate2.get_supported_compute_types("mps"):
                    self.model = WhisperModel(
                        model, device="mps", compute_type="float16",
                        cpu_threads=2, local_files_only=True,
                    )
                    self.metal = True
            except (RuntimeError, ValueError):
                pass
        if not self.metal:
            self.use_cpu(download)

    def prepare_input(self):
        # Compile Metal kernels before the first decode. No microphone samples
        # or decoder prompts are needed to initialize the audio encoder.
        if self.metal:
            try:
                features = self.model.feature_extractor(np.zeros(RATE, np.float32))
                self.model.encode(features)
            except (RuntimeError, ValueError):
                self.use_cpu()

    def use_cpu(self, download=False):
        from faster_whisper import WhisperModel

        self.metal = False
        self.model = WhisperModel(
            self.name, device="cpu", compute_type="int8", cpu_threads=2,
            local_files_only=not download,
        )

    def transcribe(self, audio):
        if not len(audio) or np.max(np.abs(audio)) < 0.001:
            return ""
        # Short recordings can start or stop mid speech-detector window.
        # Give the detector the same quiet context as an open mic.
        buffered = np.pad(audio, (RATE * 280 // 1000, RATE * 600 // 1000))
        try:
            return self.decode(buffered)
        except (RuntimeError, ValueError):
            if not self.metal:
                raise
            self.use_cpu()
            return self.decode(buffered)

    def decode(self, buffered):
        segments, _ = self.model.transcribe(
            buffered,
            language=self.language,
            initial_prompt=self.prompt,
            beam_size=3 if self.metal else 1,
            condition_on_previous_text=False,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 450},
        )
        return " ".join(
            s.text.strip() for s in segments if s.no_speech_prob < 0.65
        ).strip()


class Stream:
    """One decoder. A newer draft replaces an older one, never a finished turn."""

    def __init__(self, speech, callback, emit, floor=0.009, *, preview=None, activity=False):
        self.gate = Gate(floor)
        self.speech, self.callback, self.emit = speech, callback, emit
        self.live = isinstance(speech, Decoder)
        self.preview = preview
        self.activity = activity
        self.speaking = False
        self.proposed = False
        self.pending = ""
        self.ready = asyncio.Event()
        self.finals = deque()
        self.draft = None
        self.turn = self.block = 0

    def show_preview(self):
        # A mid-sentence pause can span eight 32 ms blocks before a correction.
        if self.pending and self.gate.quiet >= 9:
            self.preview(self.pending)
            self.proposed = True
            self.pending = ""

    def withdraw(self):
        self.pending = ""
        if self.proposed:
            self.preview("")
            self.proposed = False

    def set_speaking(self, active):
        if self.activity and self.speaking != active:
            self.speaking = active
            self.emit({"speaking": active})

    def clear(self):
        self.set_speaking(False)
        self.withdraw()
        self.turn += 1
        self.draft = None
        self.emit({"partial": ""})

    def abort(self, message):
        self.clear()
        # No decoder result will follow. End this utterance before the
        # next one can inherit a pending action from its partials.
        self.emit({"transcript": ""})
        self.emit({"error": message})

    def push(self, block, broken=False):
        gate = self.gate
        if broken:
            gate.reset()
            gate.dropping = True
            self.abort("Audio overflow. Pause and repeat.")
            return
        self.block += 1
        try:
            chunk = gate.feed(block)
        except ValueError as e:
            self.abort(str(e))
            return
        if chunk is not None:
            if len(self.finals) < 3:
                self.proposed = False  # The final transcript owns this proposal now.
                self.finals.append((self.turn, self.block - 20, chunk))
                self.ready.set()
                self.clear()
            else:
                self.abort("Transcription busy. Repeat the last command.")
        elif gate.frames and gate.loud >= 4:
            # Use the existing four-block speech threshold. Bridge short gaps
            # between words without waiting for a decoder or a final transcript.
            self.set_speaking(gate.quiet < 9)
            if self.live and gate.loud == 4 and not gate.quiet:
                # Start loading during speech, before we need the first draft.
                self.ready.set()
            if gate.quiet == 0:
                self.withdraw()
            else:
                self.show_preview()
            # With local review enabled, overlap recognition with the pause.
            candidate = gate.quiet == (2 if self.preview and self.speech.metal else 9)
            # A slow CPU preview can block the final by a full decode.
            interval = 24 if self.speech.metal else 96
            if candidate or (not gate.quiet and len(gate.frames) % interval == 0):
                audio = np.concatenate(gate.frames)
                if candidate:
                    # Keep the same trailing context as a full 20-block pause.
                    audio = np.pad(audio, (0, (20 - gate.quiet) * BLOCK))
                self.draft = (self.turn, self.block - gate.quiet, audio, candidate)
                self.ready.set()

    async def recognize(self, chunk):
        if self.live:
            return await self.speech.decode(chunk)
        return await asyncio.to_thread(self.speech.transcribe, chunk)

    async def run(self):
        try:
            await self.consume()
        finally:
            if self.live:
                await self.speech.close()

    async def consume(self):
        cached = None
        while True:
            if self.live and self.speech.process is not None:
                try:
                    async with asyncio.timeout(self.speech.idle_seconds):
                        await self.ready.wait()
                except TimeoutError:
                    await self.speech.close()
                    continue
            else:
                await self.ready.wait()
            if self.live and self.gate.loud >= 4:
                await self.speech.start()
            if self.finals:
                turn, end, chunk = self.finals.popleft()
                if cached and cached[:2] == (turn, end):
                    text = cached[2]
                else:
                    text = await self.recognize(chunk)
                cached = None
                if text:
                    self.callback(text)
                else:
                    # End any partial without submitting an empty task.
                    self.emit({"transcript": ""})
            elif self.draft is not None:
                turn, end, chunk, candidate = self.draft
                self.draft = None
                text = await self.recognize(chunk)
                if candidate and text:
                    cached = (turn, end, text)
                if text and self.turn == turn:
                    if candidate and self.preview and self.block - self.gate.quiet == end:
                        self.pending = text
                        self.show_preview()
                    self.emit({"partial": text})
            else:
                self.ready.clear()


async def listen(speech, callback, emit, floor, preview=None, *, activity=False):
    import sounddevice as sd

    loop = asyncio.get_running_loop()
    stream = Stream(speech, callback, emit, floor, preview=preview, activity=activity)

    def capture(data, frames, timing, status):
        loop.call_soon_threadsafe(stream.push, data[:, 0].copy(), bool(status))

    with sd.InputStream(
        channels=1, samplerate=RATE, dtype="float32", blocksize=BLOCK, callback=capture
    ):
        emit({"listening": True})
        await stream.run()
