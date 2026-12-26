"""Run two disposable AppKit targets behind the wallpaper, never a user app."""

import concurrent.futures
import json
import os
import plistlib
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from check_voice import voice

flags = set(sys.argv[2:])
everyday = "--everyday" in flags
switch_test = "--switch" in flags
if (switch_test and not everyday) or (everyday and flags - {"--everyday", "--switch"}):
    sys.exit("Use --everyday alone or --everyday --switch")

root = Path(tempfile.mkdtemp(prefix="hb-", dir="/tmp"))
token = uuid.uuid4().hex[:8]
hush = root / "hush"
source = (
    Path(os.environ["VOICE_APP"]) / "Contents/Resources/bin/hush"
    if os.environ.get("VOICE_APP")
    else Path(sys.argv[1])
)
shutil.copy2(source, hush)
env = dict(os.environ, TMPDIR=str(root))
env.pop("HUSH_NO_DAEMON", None)
env.pop("HUSH_SESSION", None)
host = None
launcher = None
dirs = []
rows = []


def run(*args, session="bench"):
    return subprocess.run(
        [hush, *args],
        env=dict(env, HUSH_SESSION=session),
        timeout=35 if everyday else 8,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def wait_for(predicate):
    deadline = time.monotonic() + 3
    while not predicate():
        if time.monotonic() > deadline:
            raise TimeoutError("Target did not reach expected state")
        time.sleep(0.015)


def start(name, *, focus_trial=False):
    folder = root / name
    dirs.append(folder)
    contents = folder / (name + ".app") / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    if everyday:
        (folder / "Input file.txt").write_text("decoy")
        (folder / "Folder").mkdir()
        (folder / "Folder/Input file.txt").write_text("fixture")
        if switch_test and name.startswith("BenchA"):
            (folder / "switch-test").touch()
    if focus_trial:
        (folder / "focus-trial").touch()
    shutil.copy2(root / "Fixture", contents / "MacOS" / name)
    with (contents / "Info.plist").open("wb") as info:
        plistlib.dump(
            {
                "CFBundleName": name,
                "CFBundleExecutable": name,
                "CFBundleIdentifier": "local.Hush." + name,
                "CFBundlePackageType": "APPL",
                "CFBundleVersion": "1",
            },
            info,
        )
    subprocess.run(["codesign", "--force", "--sign", "-", contents.parent], check=True)
    run("open", contents.parent)
    wait_for(lambda: (folder / "state.json").exists())
    return str(state(folder, expect_activation=focus_trial)["pid"])


def state(folder, *, expect_activation=False):
    path = folder / "state.json"
    data = json.loads(path.read_text())
    if data["front"] and not (expect_activation or (switch_test and folder == dirs[0])):
        raise RuntimeError("A fixture came to the front")
    if time.time() - path.stat().st_mtime > 3:
        raise RuntimeError("Fixture heartbeat stale")
    return data


def trial(name, action, check):
    before = [state(p) for p in dirs]
    t = time.perf_counter()
    try:
        outcome = action()
        latency = time.perf_counter() - t
        for reply in outcome if isinstance(outcome, (tuple, list)) else [outcome]:
            if "# stopped at" in reply:
                raise ValueError(reply[:260])
        wait_for(lambda: check(before, [state(p) for p in dirs], outcome))
        row = {"task": name, "ms": round(latency * 1000, 2), "passed": True}
    except subprocess.TimeoutExpired as e:
        row = {
            "task": name,
            "passed": False,
            "reason": f"Command timed out after {e.timeout} seconds",
        }
    except (subprocess.CalledProcessError, TimeoutError, ValueError) as e:
        row = {
            "task": name,
            "passed": False,
            "reason": getattr(e, "stderr", str(e))[:180],
        }
    rows.append(row)
    print(json.dumps(row), flush=True)


def suite(i):
    def act(*steps):
        return run("act", a, *steps)

    def inc(field):
        return lambda x, y, _: y[0][field] > x[0][field]

    def value(n):
        return lambda _, y, out: y[0]["name"] == n

    n = 100 + i
    trial("click", lambda: act('click button "Increment"'), inc("count"))
    trial("field", lambda: act(f'set field[1] "bench-{n}"'), value(n))
    trial(
        "slider",
        lambda: act(f"set slider[1] {i * 9}"),
        lambda _, y, out: y[0]["amount"] == i * 9,
    )
    trial(
        "checkbox",
        lambda: act('click checkbox "Agree"'),
        lambda x, y, out: x[0]["agree"] != y[0]["agree"],
    )
    trial("menu", lambda: act("menu Test > Mark"), inc("mark"))
    trial(
        "selection",
        lambda: act(f'select-text field[1] "{n}"', f'paste field[1] "{n + 100}"'),
        value(n + 100),
    )
    trial("canvas", lambda: act("click 65,280"), inc("click"))
    trial("drag", lambda: act("drag 60,280 to 225,280"), inc("drag"))
    trial("hover", lambda: act("hover 120,280"), inc("hover"))
    trial(
        "batch",
        lambda: act('click button "Increment"', f'set field[1] "bench-{n + 200}"'),
        lambda x, y, out: inc("count")(x, y, out) and value(n + 200)(x, y, out),
    )
    trial(
        "cross_app",
        lambda: (act("keep total field[1]"), run("act", b, 'set field[1] "{total}"')),
        lambda x, y, out: y[1]["name"] == n + 200 and x[1]["name"] != n + 200,
    )
    trial(
        "wait",
        lambda: act(f'wait field[1] = "bench-{n + 200}"'),
        lambda x, y, out: "# 1/1 steps" in out and value(n + 200)(x, y, out),
    )
    run("end-session")

    def both():
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            return list(
                pool.map(
                    lambda app: run(
                        "act",
                        app,
                        f'set field[1] "bench-{n + 400 + int(app == b)}"',
                        session=app,
                    ),
                    [a, b],
                )
            )

    trial(
        "parallel",
        both,
        lambda x, y, out: value(n + 400)(x, y, out) and y[1]["name"] == n + 401,
    )
    for app in [a, b]:
        run("end-session", session=app)


def check_self_activation():
    pid = start("BenchA" + token, focus_trial=True)

    def read():
        return state(dirs[0], expect_activation=True)

    run("act", pid, "lane")
    initial = read()
    if initial["active"] in (0, initial["pid"]):
        raise RuntimeError("Need a different front app before testing recovery")
    for _ in range(3):
        before = read()
        (dirs[0] / "activate").touch()
        wait_for(lambda: read()["activations"] > before["activations"])
        reply = run("act", pid, "key cmd+9")
        if "# stopped" in reply:
            raise RuntimeError(reply)
        wait_for(lambda: read()["mark"] == before["mark"] + 1)
        wait_for(lambda: read()["active"] == initial["active"])
        print("Self-activation, shortcut and front app recovery confirmed", flush=True)
    for key in ("pointer", "clipboard"):
        if read()[key] != initial[key]:
            raise RuntimeError(f"{key} changed during the focus check")


def interrupted(*_):
    raise KeyboardInterrupt


signal.signal(signal.SIGTERM, interrupted)
try:
    subprocess.run(
        [
            "scripts/quiet",
            "swiftc",
            Path(__file__).with_name("Fixture.swift"),
            "-o",
            root / "Fixture",
        ],
        check=True,
    )
    host = subprocess.Popen([hush, "daemon"], env=env)
    wait_for(lambda: (root / "hush.sock").exists())
    if "--focus-only" in sys.argv[2:]:
        check_self_activation()
        sys.exit(0)
    a = start("BenchA" + token)
    b = start("BenchB" + token)
    if everyday:
        from everyday import exercise

        # Start a second host after the apps exist. Its workspace sees
        # existing documents, just as it does on an agent's first call.
        launcher, host = host, None
        second = root / "second"
        second.mkdir()
        env["TMPDIR"] = str(second)
        host = subprocess.Popen([hush, "daemon"], env=env)
        wait_for(lambda: (second / "hush.sock").exists())
        if switch_test:
            launcher.terminate()
            launcher.wait(5)
            (dirs[0] / "restore").touch()
            wait_for(lambda: (dirs[0] / "ready").exists())
        exercise(a, dirs[0], root, run, state, wait_for, switch_test)
        state(dirs[1])
        sys.exit(0)
    start_sample = [state(p) for p in dirs]
    if os.environ.get("VOICE_PYTHON") or os.environ.get("VOICE_APP"):
        voice(root, env, a, b, lambda: state(dirs[0])["name"])
    elif "--voice-only" in sys.argv[2:]:
        raise ValueError("Set VOICE_PYTHON to a Python with voice dependencies")
    if "--voice-only" not in sys.argv[2:]:
        for i in range(1, 4):
            suite(i)
    last = [state(p) for p in dirs]
    print(
        json.dumps(
            {
                "delta": {
                    key: max(y[key] - x[key] for x, y in zip(start_sample, last))
                    for key in [
                        "front",
                        "clipboard",
                        "switch",
                        "pointer",
                        "samples",
                        "received",
                    ]
                }
            }
        )
    )
    passed = [r["ms"] for r in rows if r["passed"]]
    if rows:
        print(
            json.dumps(
                {
                    "passed": len(passed),
                    "attempts": len(rows),
                    "median_ms": statistics.median(passed) if passed else None,
                }
            )
        )
    if any(
        y[k] != x[k]
        for x, y in zip(start_sample, last)
        for k in ("front", "pointer", "clipboard", "switch")
    ):
        sys.exit(
            "Interference signals changed. Inspect the counters before attributing cause."
        )
    if len(passed) != len(rows):
        sys.exit(1)
finally:
    for path in dirs:
        if path.exists():
            (path / "stop").touch()
    for process in (host, launcher):
        if process and process.poll() is None:
            process.send_signal(signal.SIGTERM)
            try:
                process.wait(4)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
    original_error = sys.exc_info()[1]
    try:
        for path in dirs:
            if (path / "state.json").exists():
                pid = json.loads((path / "state.json").read_text())["pid"]
                wait_for(
                    lambda pid=pid: (
                        subprocess.run(
                            ["ps", "-p", str(pid)], check=False, capture_output=True
                        ).returncode
                        != 0
                    )
                )
    except TimeoutError as exc:
        print(f"Fixture shutdown delayed: {exc}", file=sys.stderr)
        if original_error is None:
            raise
    finally:
        shutil.rmtree(root)
