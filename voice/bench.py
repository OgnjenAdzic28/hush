"""Offline, synthetic transcription and routing checks. No live desktop or mic."""

import argparse
import json
from pathlib import Path
import statistics
import subprocess
import tempfile
import time
from hush_voice.board import classify, split_goals
from hush_voice.driver import local_read
from hush_voice.speech import Speech, read_audio


def route(text):
    verb, number, rest = classify(text)
    if verb == "new":
        return [local_read(g, ["Notes", "Mail", "Calendar"]) for g in split_goals(rest)]
    return verb, number


def test_router():
    positive = negative = 0
    for i in range(1000):
        app = f"Application {i}"
        positive += local_read("Read " + app, [app]) == app
        for extra in (", then send a message", "X", " and delete it"):
            negative += local_read("Read " + app + extra, [app]) is None
    print(json.dumps(dict(exact_reads=positive, rejections=negative)))
    if (positive, negative) != (1000, 3000):
        raise AssertionError("unsafe local read matching")


def generate(folder, voice):
    phrases = [
        "Read Notes.",
        "Check Mail.",
        "Read Mail. Also check Calendar.",
        "Pause task two.",
        "Resume task two.",
        "Stop task one.",
        "Status.",
        "Pause everything.",
    ]
    for i, text in enumerate(phrases):
        raw = folder / f"{i}.aiff"
        wav = folder / f"{i}.wav"
        subprocess.run(["say", "-v", voice, "-o", raw, text], check=True, timeout=10)
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-i",
                raw,
                "-ac",
                "1",
                "-ar",
                "16000",
                wav,
            ],
            check=True,
            timeout=10,
        )
        yield text, read_audio(wav)


def run(name, clips, voice):
    speech = Speech(name)
    times = []
    hits = 0
    for phrase, clip in clips:
        start = time.monotonic()
        text = speech.transcribe(clip)
        times.append(time.monotonic() - start)
        try:
            ok = route(text) == route(phrase)
        except ValueError:
            ok = False
        hits += ok
        print(
            json.dumps(
                dict(
                    expected=phrase, heard=text, matched=ok, ms=round(times[-1] * 1000)
                )
            ),
            flush=True,
        )
    print(
        json.dumps(
            dict(
                model=name,
                voice=voice,
                hits=hits,
                clips=len(times),
                median_ms=round(statistics.median(times) * 1000),
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("models", nargs="+")
    parser.add_argument("--voice", default="Samantha")
    args = parser.parse_args()
    test_router()
    with tempfile.TemporaryDirectory() as root:
        samples = list(generate(Path(root), args.voice))
        for model in args.models:
            run(model, samples, args.voice)
