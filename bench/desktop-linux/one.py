"""Run inside the offline container. One fresh X server and session bus per task."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from time import monotonic

from goals import solve, Blocked
from bounds import target


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, timeout=20)


def recognize(app, *glyph):
    # Read only a fresh Hush capture of the app. Never export pictures from this guest.
    with tempfile.TemporaryDirectory() as tmp:
        frame = Path(tmp) / "window.jpg"
        capture = run("hush", "see", app, "--width", "1920", "--out", frame)
        if capture.returncode:
            return capture
        if glyph == ("lines",):
            from PIL import Image

            with Image.open(frame) as picture:
                lines = Path(tmp) / "lines.png"
                picture.convert("L").resize((picture.width * 2, picture.height * 2)).save(lines)
            return run("tesseract", lines, "stdout", "--psm", "6")
        if glyph:
            from glyph import similarity

            return subprocess.CompletedProcess([], 0, str(similarity(frame, *glyph)), "")
        return run("tesseract", frame, "stdout", "--psm", "11")


def desktop_name(package):
    files = run("dpkg-query", "-L", package)
    choices = []
    for item in files.stdout.splitlines():
        if not item.startswith("/usr/share/applications/") or not item.endswith(".desktop"):
            continue
        text = Path(item).read_text().partition("[Desktop Entry]")[2].split("\n[", 1)[0]
        match = re.search(r"^Name=(.+)$", text, re.M)
        if match and not re.search(r"^(Hidden|NoDisplay)=true$", text, re.M):
            choices.append(match[1])
    if len(choices) != 1:
        raise Blocked("no unique desktop entry")
    return choices[0]


def trial(package, task, data):
    if not Path("/.dockerenv").exists() or os.getuid() == 0 or not os.environ.get("DISPLAY"):
        raise SystemExit("Run only in a disposable desktop")
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    runtime.mkdir(mode=0o700)
    app = desktop_name(package)
    data["app"] = app
    events = data["events"] = []

    def invoke(events, verb, *args):
        if len(events) >= 40 or verb not in {"observe", "act", "see", "controls"}:
            raise Blocked("call limit")
        start = monotonic()
        if verb == "controls":
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "native.json"
                reply = run("hush", "controls", app, "--out", path)
                if not reply.returncode:
                    screen = next(e["reply"] for e in reversed(events) if e["verb"] == "observe")
                    try:
                        reply.stdout = target(screen, args[0], json.loads(path.read_text()))
                    except (OSError, ValueError, IndexError, KeyError, TypeError):
                        reply.returncode = 1
                        reply.stderr = "unverified control bounds"
        else:
            reply = recognize(app, *args) if verb == "see" else run("hush", verb, app, *args)
        elapsed = round(1000 * (monotonic() - start), 2)
        text = reply.stdout if not reply.returncode else reply.stderr
        events.append(dict(verb=verb, args=args, ms=elapsed, reply=text[:16000], code=reply.returncode))
        if reply.returncode:
            raise Blocked(f"{verb} failed")
        if verb == "act":
            steps = len(args) - int("--full" in args) - 2 * int("--window" in args)
            if f"# {steps}/{steps} steps" not in text or "# stopped at step" in text:
                raise Blocked("action stopped")
        return text

    def call(verb, *args):
        return invoke(events, verb, *args)

    # Include the first launch in cold time. Count the proof reads inside the task time.
    started = monotonic()
    view = call("observe", "--full")
    while not re.search(r"^ *[a-z]\d+ ", view, re.M):
        if monotonic() - started > 12:
            data["apps"] = run("hush", "apps").stdout[:512]
            raise Blocked("no controls")
        if "isn't running" in view:
            # A different reported executable name must never trigger a second launch.
            listing = run("hush", "apps").stdout
            data["apps"] = listing[:512]
            names = re.findall(r"^(.+?) · running$", listing, re.M)
            if not names:
                continue
            if len(names) != 1 or names[0].casefold() != app.split()[0].casefold():
                raise Blocked("ambiguous running name")
            app = names[0]
            data["running_name"] = app
        view = call("observe", "--full", "--native")
    data["launch_ms"] = round(1000 * (monotonic() - started), 2)
    data["start_index"] = len(events)
    warm = monotonic()
    try:
        request = json.loads(Path("/prompts.json").read_text()).get(package)
        if request is not None:
            from language import predict

            before = monotonic()
            decoded = predict(request)
            data["intent_ms"] = round(1000 * (monotonic() - before), 3)
            data["predicted"] = decoded
            if decoded != task:
                raise Blocked("request mismatch")
            task = decoded
        solve(call, task)
        data["verified"] = True
    finally:
        data["warm_ms"] = round(1000 * (monotonic() - warm), 2)


def main():
    name = sys.argv[1]
    task = json.loads(Path("/tasks.json").read_text())[name]
    data = dict(package=name, verified=False)
    try:
        trial(name, task, data)
    except (Blocked, subprocess.TimeoutExpired) as exc:
        data["blocked"] = str(exc)
    print("\nHUSH-RESULT " + json.dumps(data), flush=True)


if __name__ == "__main__":
    main()
