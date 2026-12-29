"""Run inside the offline container. One fresh X server and session bus per task."""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic

from bounds import target
from goals import solve
from view import Blocked


def run(*args):
    return subprocess.run(args, check=False, capture_output=True, text=True, timeout=20)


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


def desktop_name(package, data):
    files = run("dpkg-query", "-L", package)
    choices = {}
    for item in files.stdout.splitlines():
        if not item.startswith("/usr/share/applications/") or not item.endswith(".desktop"):
            continue
        text = Path(item).read_text().partition("[Desktop Entry]")[2].split("\n[", 1)[0]
        match = re.search(r"^Name=(.+)$", text, re.MULTILINE)
        if (
            match
            and re.search(r"^Type=Application$", text, re.MULTILINE)
            and not re.search(r"^(Hidden|NoDisplay)=true$", text, re.MULTILINE)
        ):
            choices[Path(item).stem] = match[1]
    data["entries"] = sorted(choices)
    return choose_entry(package, choices)


def choose_entry(package, choices):
    if package in choices:
        return choices[package]
    if len(choices) == 1:
        return next(iter(choices.values()))
    raise Blocked("no unique desktop entry")


def trial(package, task, data):
    if not Path("/.dockerenv").exists() or os.getuid() == 0 or not os.environ.get("DISPLAY"):
        raise SystemExit("Run only in a disposable desktop")
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    runtime.mkdir(mode=0o700)
    # Serve a disposable silent sound device. The guest has no hardware or host sockets.
    audio = run(
        "pulseaudio",
        "--start",
        "--exit-idle-time=-1",
        "-n",
        "--load=module-null-sink",
        "--load=module-native-protocol-unix",
    )
    data["virtual_audio"] = audio.returncode == 0
    for folder in ("Documents", "Desktop", "Pictures", "Videos", "Music", "Downloads"):
        (Path.home() / folder).mkdir(exist_ok=True)
    app = desktop_name(package, data)
    data["app"] = app
    events = data["events"] = []

    def call(verb, *args):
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
                        view = json.loads(path.read_text())
                        # Keep only geometry and refs so an overlap or a panel using
                        # its own coordinate system can be diagnosed after teardown.
                        data["layout"] = {
                            item["ref"]: item["frame"] for item in view["elements"][:2500]
                        }
                        reply.stdout = target(screen, args[0], view)
                    except (OSError, ValueError, IndexError, KeyError, TypeError):
                        reply.returncode = 1
                        reply.stderr = "unverified control bounds"
        else:
            reply = recognize(app, *args) if verb == "see" else run("hush", verb, app, *args)
        elapsed = round(1000 * (monotonic() - start), 2)
        text = reply.stdout if not reply.returncode else reply.stderr
        events.append(
            {"verb": verb, "args": args, "ms": elapsed, "reply": text[:16000], "code": reply.returncode}
        )
        if reply.returncode:
            if verb == "observe" and "start_index" not in data:
                data["apps"] = run("hush", "apps").stdout[:512]
            raise Blocked(f"{verb} failed")
        if verb == "act":
            steps = len(args)
            if f"# {steps}/{steps} steps" not in text or "# stopped at step" in text:
                raise Blocked("action stopped")
        return text

    # Include the first launch in cold time. Count the proof reads inside the task time.
    started = monotonic()
    view = call("observe", "--full")
    while not re.search(r"^ *[a-z]\d+ ", view, re.MULTILINE):
        if monotonic() - started > 12:
            data["apps"] = run("hush", "apps").stdout[:512]
            raise Blocked("no controls")
        # Observe the already launched process without starting a second copy.
        view = call("observe", "--full", "--native")
    data["launch_ms"] = round(1000 * (monotonic() - started), 2)
    data["start_index"] = len(events)
    warm = monotonic()
    try:
        solve(call, task)
        data["verified"] = True
    finally:
        data["warm_ms"] = round(1000 * (monotonic() - warm), 2)


def main():
    name = sys.argv[1]
    task = json.loads(Path("/tasks.json").read_text())[name]
    data = {"package": name, "verified": False}
    try:
        trial(name, task, data)
    except (Blocked, subprocess.TimeoutExpired) as exc:
        data["blocked"] = str(exc)
    print("\nHUSH-RESULT " + json.dumps(data), flush=True)


if __name__ == "__main__":
    main()
