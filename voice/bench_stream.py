"""Replay identical PCM at microphone speed. Measure from the last voiced block."""
import asyncio
import json
import statistics
import tempfile
from pathlib import Path

import numpy as np
from bench import generate, route
from hush_voice.speech import BLOCK, RATE, Gate, Speech, Stream


async def trial(speech, audio, streaming):
    loop = asyncio.get_running_loop()
    previews, final = [], loop.create_future()

    def preview(event):
        if "error" in event:
            raise ValueError(event["error"])
        if event.get("partial"):
            previews.append(loop.time())

    stream = Stream(speech, final.set_result, preview)
    worker = asyncio.create_task(stream.run())
    gate = Gate()
    start = last = loop.time()
    try:
        for i in range(0, len(audio), BLOCK):
            # Pace by sample count, matching the 512-sample input callback.
            await asyncio.sleep(start + (i + BLOCK) / RATE - loop.time())
            block = audio[i : i + BLOCK]
            if np.mean(block * block) >= gate.floor**2:
                last = loop.time()
            if streaming:
                stream.push(block)
                if stream.finals:
                    break
            else:
                chunk = gate.feed(block)
                if chunk is not None:
                    final.set_result(await asyncio.to_thread(speech.transcribe, chunk))
                    break
        text = await asyncio.wait_for(final, 5)
        return dict(
            heard=text, ms=round(1000 * (loop.time() - last)),
            preview_lead_ms=round(1000 * (last - previews[0])) if previews else None,
        )
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)


async def main():
    models = {"batch": Speech("base.en", accelerate=False), "stream": Speech("base.en")}
    with tempfile.TemporaryDirectory() as folder:
        clips = list(generate(Path(folder), "Samantha"))
    for speech in models.values():
        speech.transcribe(clips[0][1])
    times = {"batch": [], "stream": []}
    for i, (phrase, clip) in enumerate(clips):
        audio = np.pad(clip, (BLOCK * 10, BLOCK * 30))
        for mode in list(times)[::1 if i % 2 else -1]:
            result = await trial(models[mode], audio, mode == "stream")
            times[mode].append(result["ms"])
            try:
                hit = route(phrase) == route(result["heard"])
            except ValueError:
                hit = False
            print(json.dumps(dict(mode=mode, phrase=phrase, hit=hit, **result)), flush=True)
    print(json.dumps({mode: statistics.median(t) for mode, t in times.items()}))


if __name__ == "__main__":
    asyncio.run(main())
