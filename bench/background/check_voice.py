"""Check a pair of spoken tasks and one reviewed field change."""

import asyncio
import json
import os
import subprocess
from pathlib import Path


async def review(python, resources, planner, env, root, a, field_value):
    process = await asyncio.create_subprocess_exec(
        python,
        "-m",
        "hush_voice",
        "--json",
        "--planner",
        planner,
        "--allow",
        a,
        cwd=resources,
        env=dict(
            env, PATH=str(root) + os.pathsep + env["PATH"], PYTHONDONTWRITEBYTECODE="1"
        ),
        stdin=-1,
        stdout=-1,
    )

    async def until(states):
        while line := await process.stdout.readline():
            update = json.loads(line)
            if update.get("error"):
                raise RuntimeError(update["error"])
            if update.get("jobs"):
                job = update["jobs"][0]
                if job["state"] in states or job["state"] in {
                    "failed",
                    "stopped",
                    "paused",
                }:
                    print(json.dumps(job), flush=True)
                    return job
        raise RuntimeError("Voice helper exited unexpectedly")

    try:
        process.stdin.write(b"/spoken Change the Name field to bench-701\n")
        job = await asyncio.wait_for(until({"done", "review"}), 30)
        if (
            job["state"] != "review"
            or job["step"] != 'set t1 "bench-701"'
        ):
            raise RuntimeError("Did not propose the exact field change")
        if field_value() != -1:
            raise RuntimeError("Field changed without approval")
        process.stdin.write(b"approve 1\n")
        result = await asyncio.wait_for(until({"done", "review"}), 30)
        if field_value() != 701 or result["state"] != "done" or result["steps"] != 1:
            raise RuntimeError("Edit was not verified")
    finally:
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), 5)
        except TimeoutError:
            process.kill()
            await process.wait()


def voice(root, env, a, b, field_value):
    bundle = os.environ.get("VOICE_APP")
    if bundle:
        resources = Path(bundle).resolve() / "Contents" / "Resources"
        planner = resources / "bin" / "local-planner"
        python = (resources / "python").read_text()
        phrase = (
            "Hush, what is the current count? Also, what is the title of the window?"
        )
        options = ["--wake", "Hush"]
    else:
        resources = Path("voice")
        planner = Path(__file__).resolve().with_name("planner.py")
        python = os.environ["VOICE_PYTHON"]
        phrase = "Read the first window. Also read the second window."
        options = ["--allow", b]
    aiff = root / "pair.aiff"
    wav = root / "pair.wav"
    subprocess.run(
        ["say", "-v", "Samantha", "-o", aiff, phrase], check=True, timeout=10
    )
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-i", aiff, "-ar", "16000", "-ac", "1", wav],
        check=True,
        timeout=10,
    )
    result = subprocess.run(
        [
            python,
            "-m",
            "hush_voice",
            "--json",
            "--wav",
            wav,
            "--planner",
            planner,
            "--allow",
            a,
            *options,
        ],
        check=False,
        cwd=resources,
        env=dict(
            env,
            PATH=str(root) + os.pathsep + env["PATH"],
            HF_HUB_OFFLINE="1",
            PYTHONDONTWRITEBYTECODE="1",
        ),
        capture_output=True,
        text=True,
        timeout=65,
    )
    print(result.stdout, flush=True)
    if result.returncode:
        raise RuntimeError(result.stderr)
    events = [json.loads(line) for line in result.stdout.splitlines()]
    jobs = events[-1]["jobs"]
    if [(j["id"], j["state"]) for j in jobs] != [(1, "done"), (2, "done")]:
        raise RuntimeError("Expected two finished jobs")
    evidence = [j.get("evidence", "") for j in jobs]
    if bundle:
        if (
            evidence[0] not in ("Count 0", "0")
            or "First target" not in evidence[1]
        ):
            raise RuntimeError("Expected the current count and window title")
    elif [j["note"] for j in jobs] != ["Read window"] * 2 or evidence != ["First target", "Second target"]:
        raise RuntimeError("Both tasks must independently verify their target")
    if not any(
        [j["state"] for j in e.get("jobs", [])] == ["working", "working"]
        for e in events
    ):
        raise RuntimeError("Tasks never ran together")
    if bundle:
        asyncio.run(review(python, resources, planner, env, root, a, field_value))
    print(
        json.dumps({"parallel_reads": 2, "reviewed_edits": int(bool(bundle))}),
        flush=True,
    )
