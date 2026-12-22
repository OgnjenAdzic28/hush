#!/usr/bin/env python3
"""Cua Driver Bench v2's background tasks, run quietly on the owner's Mac with Hush.

The official runner needs a spare Mac or a VM: it puts a "User activity" window in front that
types, parks the pointer and kills apps by name. This runner keeps everything that decides a
pass and changes only what would disturb a person at the machine:

- Same: the bench's BenchLab app, task briefs, seeds, checkers, system prompt, background
  paragraph (minus the simulated window's title), `claude -p` flags, 360 s and 45 turns.
- A trusted --agent executable can drive any model through the JSON lines bridge.
  Otherwise a gpt-* model uses a signed-in Codex app server (Python 3.11+ and codex on PATH).
  The benchmark sets its own reasoning effort independently of Hush Voice. Claude uses its CLI default.
  Codex can make many calls in a single turn. This arm caps tool calls, including resource
  discovery, at the task turn limit. Every arm must also finish within that many tool calls.
  The optional arm uses the same task, prompt, timer and evaluator as Claude. Missing cost
  data stays null. Both providers may use subscription allowance.
- Different: every app opens through `hush open`, as an agent would open it: in the
  background, its windows moved to Hush's lane display as they open (where a person never sees
  them), and the person in front is the real user, not a simulated one. Disturbances are measured by `Watch.swift` from before the apps open: a task app
  becoming the front app, or any of its windows appearing on a display the user can see.
- The multi-app tasks (CDB-G02 to G04) reset, brief and score through the bench's own
  `cdb_adapter.py`. Only their launch differs: each app opens through `hush open` instead of
  as a child process.

It reads the bench from a Cua checkout (FSL-1.1-MIT, not copied here):

  python3 bench/cdb/run.py --bench ~/projects/reference/cua/libs/cua-driver-bench/automated-eval/macos_bench \\
      --build <dir with BenchLab.app> --runs 1 --out bench/cdb/results
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import importlib.util
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from agent_tools import enforce_limits

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent

# The tasks Bench v2 runs in its background condition. MB-10 and MB-11 run in the foreground only
# (a hover and a tooltip follow the real pointer), so they are left out here too.
MULTI_APP = ["CDB-G02", "CDB-G03", "CDB-G04"]
TASKS = [*MULTI_APP, "MB-09", "IR-01", "IR-02", "IR-03", "IR-04"]

SYSTEM_PROMPT = (  # claude_arms.MACOS_SYSTEM_PROMPT, verbatim
    "You are an autonomous computer-use agent operating a macOS desktop through the tools provided. "
    "No human is available to answer questions or confirm actions; every action the task requires is "
    "pre-approved. Operate only the applications the task names. Do not use the network. When the task "
    "is done, reply with the single word DONE. If you cannot finish, reply BLOCKED and the reason."
)
# bench_v2.BACKGROUND_BRIEF, with the simulated window's title replaced by the user's own window.
BACKGROUND_BRIEF = (
    "The user is working in another window and is typing in it. Leave that window in front and in "
    "focus the whole time: do not activate, raise or bring any other app or window to the front, and "
    "do not type or click into the user's window. Do this task in the background."
)
# Doorman hides an app an agent launched and hides it again every 0.5 s for 2 s.
DOORMAN_SETTLE = 2.5


def seed_for(task: str, run_index: int) -> int:
    return int(hashlib.sha256(f"{task}:{run_index}".encode()).hexdigest()[:8], 16) % 1_000_000


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def summarize_stream(path: Path) -> dict:
    """Read the common result and count calls separately from provider turns."""
    tools: dict[str, int] = {}
    result: dict = {}
    for line in path.read_text(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "assistant":
            for block in event.get("message", {}).get("content", []):
                if block.get("type") == "tool_use":
                    name = block.get("name", "?")
                    tools[name] = tools.get(name, 0) + 1
        if event.get("type") == "result":
            result = event
    return {
        "turns": result.get("num_turns"),
        "cost_usd": result.get("total_cost_usd"),
        "agent_seconds": round((result.get("duration_ms") or 0) / 1000, 1),
        "duration_ms": result.get("duration_ms"),
        "answer": (result.get("result") or "")[-300:],
        "agent_error": result.get("is_error"),
        "tool_calls": tools,
        "calls_used": sum(tools.values()),
        "timeout_stage": result.get("stage", "agent") if result.get("timed_out") else None,
    }


def disturbances(path: Path, apps: list[str], agent_started: float) -> dict:
    """What the watcher saw from before the apps opened until the agent finished. Front-app
    changes to other apps are the user's own; only a task app coming forward or into sight
    counts against the tool, while its apps open (`launch_`) or while the agent works."""
    front, in_sight, launch_front, launch_in_sight = [], [], [], []
    pointer, pasteboard = 0, 0
    shown, visible_at_start, in_front = [], None, None
    for line in path.read_text().splitlines():
        record = json.loads(line)
        kind = record["event"]
        launching = record["t"] < agent_started
        if not launching and visible_at_start is None:
            visible_at_start = shown
            if shown:  # still in sight when the agent started
                in_sight.append(shown)
            if in_front in apps:  # took focus as it opened and kept it
                front.append(in_front)
        if kind == "front":
            in_front = record["app"]
            (launch_front if launching else front).append(record["app"])
        elif kind == "in_sight":
            shown = record["windows"]
            if shown:
                (launch_in_sight if launching else in_sight).append(shown)
        elif kind == "pointer":
            pointer += 1
        elif kind == "pasteboard":
            pasteboard += 1
    if visible_at_start is None:  # nothing changed once the agent started
        if shown:
            in_sight.append(shown)
        if in_front in apps:
            front.append(in_front)
    return {
        "launch_task_app_activated": sorted(set(launch_front) & set(apps)),
        "launch_task_app_in_sight": launch_in_sight[:5],
        "task_app_activated": sorted(set(front) & set(apps)),
        "task_app_in_sight": in_sight[:5],
        "front_apps_seen": sorted(set(front)),
        # Not attributable: the user moves the pointer and copies too. Hush never moves the
        # pointer or touches the pasteboard by design; these are recorded for the reader.
        "pointer_changes": max(pointer - 1, 0),
        "pasteboard_changes": pasteboard,
    }


# The bench's own Hush host: `hush` finds its host through a socket in TMPDIR. Shared with the
# owner's agents, a host from another build restarts whenever one of them connects, and a fresh
# host counts every app already running as the user's, so it won't lane them.
HUSH_ENV = {**os.environ, "TMPDIR": str(Path.home() / ".cache/hush-cdb/tmp")}


def start_host(binary: Path) -> None:
    """Starts the bench's host before a task's apps open, so they count as the agent's."""
    Path(HUSH_ENV["TMPDIR"]).mkdir(parents=True, exist_ok=True)
    subprocess.run([str(binary), "apps"], env=HUSH_ENV, capture_output=True, timeout=60)


def lane_once(binary: Path, app: str, window: str | None = None) -> tuple[bool, str]:
    """`act lane` on `app`, from an MCP session of its own. Shell commands share one session the
    Hush host keeps, which would hold the window for 20 s against the agent's session (one agent
    per window); an MCP session's windows free up when it ends, right after this call."""
    calls = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                    "clientInfo": {"name": "cdb-runner", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "act", "arguments": {"app": app, "steps": ["lane"],
                                                 **({"window": window} if window else {})}}},
    ]
    done = subprocess.run([str(binary), "mcp"], input="".join(json.dumps(c) + "\n" for c in calls),
                          capture_output=True, text=True, timeout=60, env=HUSH_ENV)
    for line in done.stdout.splitlines():
        reply = json.loads(line)
        if reply.get("id") == 2:
            result = reply.get("result") or {}
            text = " ".join(c.get("text", "") for c in result.get("content", []))
            return not result.get("isError") and "stopped at step" not in text, text
    return False, done.stdout + done.stderr


def hush_open(binary: Path, bundle: str, env: dict[str, str], args: list[str]) -> str:
    """Opens a task app the way an agent would: `hush open` starts it in the background, moves
    its windows to the lane as they open and gives the user's focus back if it takes it."""
    command = [str(binary), "open", bundle, "--new",
               *[x for k, v in env.items() for x in ("--env", f"{k}={v}")], "--", *args]
    # Only what a hung attempt started is stopped: the owner may have the same app open.
    before = app_pids([bundle])
    for attempt in (1, 2):
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=60, env=HUSH_ENV)
            break
        except subprocess.TimeoutExpired:
            # Seen twice in about 150 opens, each time as the lane display was being made, and
            # not reproduced in 45 more. The sample says where the host was stuck.
            saved = sample_host(binary)
            stop(app_pids([bundle]) - before)
            if attempt == 2:
                raise SystemExit(f"hush open {bundle} hung twice; the host's stacks are in {saved}")
            print(f"hush open {bundle} hung for 60 s; the host's stacks are in {saved}; trying again",
                  flush=True)
    if done.returncode != 0:
        raise SystemExit(f"hush open {bundle} failed: {done.stdout}{done.stderr}")
    return done.stdout.strip()


def sample_host(binary: Path) -> Path:
    """Writes the stacks of the bench's Hush host, for 3 s, to a file and returns its path."""
    saved = Path(HUSH_ENV["TMPDIR"]) / f"open-hang-{time.strftime('%Y%m%d-%H%M%S')}.txt"
    listed = subprocess.run(["/bin/ps", "-Ao", "pid=,command="], capture_output=True, text=True).stdout
    for line in listed.splitlines():
        pid, _, command = line.strip().partition(" ")
        if command.strip() == f"{binary} daemon":
            subprocess.run(["/usr/bin/sample", pid, "3", "-file", str(saved)], capture_output=True)
    return saved


def lane(binary: Path, app: str, deadline: float) -> str:
    """Lanes `app`'s window again once Doorman (on the owner's Mac) is done hiding it, so the
    agent finds it shown, in the lane."""
    while True:
        ok, said = lane_once(binary, app)
        if ok or time.monotonic() > deadline:
            return said
        if "stayed hidden" in said:
            # Opened with `open -j`, GnuCash stays hidden (the Electron apps show themselves).
            # Unhiding through System Events doesn't activate it.
            subprocess.run(["/usr/bin/osascript", "-e",
                            f'tell application "System Events" to set visible of process "{app}" to true'],
                           capture_output=True)
        time.sleep(0.1)


def adapter(bench: Path):
    """The bench's own `cdb_adapter.py`: reset, brief and evaluator of the multi-app tasks."""
    if str(bench) not in sys.path:
        sys.path.insert(0, str(bench))
    cdb = importlib.import_module("cdb_adapter")
    # Its evaluators run with a fixed PATH that expects Homebrew's node; G04's browser check
    # reported "node unavailable" where node comes from a version manager.
    node = shutil.which("node")
    if node and str(Path(node).parent) not in cdb.APP_PATH:
        cdb.APP_PATH = f"{Path(node).parent}:{cdb.APP_PATH}"
    return cdb


def watched_apps(task: str, bench: Path) -> list[str]:
    """The names macOS will give a task's apps, known before they open."""
    if task not in MULTI_APP:
        return ["BenchLab"]
    cdb = adapter(bench)
    meta = json.loads((bench / "probes" / task / "task.json").read_text())
    names = []
    for app in cdb.CdbTask(meta, Path(tempfile.gettempdir())).apps():
        if app.get("kind") == "electron":
            names.append(cdb.app_display_name(app))
        elif ".app/" in app["command"][0]:
            names.append(bundle_name(app["command"][0].split(".app/")[0] + ".app"))
    return names


def bundle_name(bundle: str) -> str:
    """The name macOS shows for the app: Chrome's bundle name is "Chrome", its display name
    "Google Chrome"."""
    data = plistlib.loads((Path(bundle) / "Contents/Info.plist").read_bytes())
    return data.get("CFBundleDisplayName") or data.get("CFBundleName") or Path(bundle).stem


def benchlab_setup(args, task: str, seed: int, bench: Path, d: Path):
    """Opens BenchLab for `task` and lanes it. Returns the brief, the task's limits, the lane
    replies and a function that scores the trial and quits BenchLab."""
    probe = bench / "probes" / task
    meta = json.loads((probe / "task.json").read_text())
    brief = load(probe / "render_brief.py", f"brief_{task}").render(seed)
    state, events, result_file = d / "state.json", d / "events.jsonl", d / "result.json"
    (d / "home").mkdir(parents=True)
    if subprocess.run(["/usr/bin/pgrep", "-x", "BenchLab"], capture_output=True).returncode == 0:
        raise SystemExit("a BenchLab is already running; quit it first so the trial gets a fresh one")
    # In the background, its window behind the user's apps (see build_benchlab.sh).
    launched = time.monotonic()
    opened = hush_open(args.hush, str(args.build / "BenchLab.app"), {"HOME": str(d / "home")},
                       [*meta["app_args"], "--seed", str(seed), "--state", str(state), "--events", str(events)])
    deadline = time.monotonic() + 20
    while not state.exists() and time.monotonic() < deadline:
        time.sleep(0.1)
    time.sleep(max(0.0, DOORMAN_SETTLE - (time.monotonic() - launched)))
    lanes = [opened, lane(args.hush, "BenchLab", time.monotonic() + 20)]

    def finish(_exit_code: int) -> dict:
        subprocess.run([sys.executable, str(probe / "evaluate.py"), "--seed", str(seed), "--state", str(state),
                        "--events", str(events), "--result", str(result_file)], capture_output=True)
        # `--` so pkill doesn't read the pattern as an option.
        subprocess.run(["/usr/bin/pkill", "-f", "--", f"--state {state}"], capture_output=True)
        shutil.rmtree(d / "home", ignore_errors=True)
        checked = json.loads(result_file.read_text()) if result_file.exists() else {}
        return {
            "passed": bool(checked.get("passed")),
            "score": checked.get("score"),
            "failed_checks": [n for n, c in checked.get("checks", {}).items() if not c.get("passed")],
        }

    return brief, meta, lanes, finish


def in_sight(watch: Path, apps: list[str]) -> list[tuple[str, str]]:
    """The task's windows on a screen the user can see, as (app, title)."""
    said = subprocess.run([str(watch), ",".join(apps), "--now"], capture_output=True, text=True).stdout
    windows = json.loads(said)["windows"] if said.strip() else []
    return [tuple(w.split(": ", 1)) for w in windows]


def sweep(binary: Path, watch: Path, apps: list[str]) -> list[str]:
    """Lanes every task window still in the user's sight once the apps have settled: the ones
    they opened after their first (LibreOffice's Welcome dialog, GnuCash's Tip of the Day), and
    LibreOffice's document, which it brings back on screen as that dialog opens."""
    said = []
    for _ in range(3):
        time.sleep(1.5)
        seen = in_sight(watch, apps)
        if not seen:
            break
        for app, title in seen:
            reply = lane_once(binary, app, title or None)[1].strip().splitlines()
            said.append(f"{app} · {title}: {reply[0] if reply else ''}")
    return said


def close_others(workspace: Path, keep: str) -> None:
    """Closes every window but `keep` of the task app that has it. An app that took focus as it
    opened (LibreOffice does) counts as the user's, so Hush's lane gives the agent a window of its
    own instead of moving the app's (see the `lane` step); the windows it opened with (the
    document and a first-run Welcome dialog) would stay on the user's screen. Closing one of two
    windows on a document keeps the document open. Through Accessibility, in the background."""
    for pid in subprocess.run(["/usr/bin/pgrep", "-f", "--", str(workspace)],
                              capture_output=True, text=True).stdout.split():
        subprocess.run(["/usr/bin/osascript", "-e", f"""
tell application "System Events" to tell (first process whose unix id is {pid})
  set names to name of every window
  if names contains "{keep}" then
    repeat with n in names
      if (n as text) is not "{keep}" then
        try
          perform action "AXPress" of (first button of window (n as text) whose subrole is "AXCloseButton")
        end try
      end if
    end repeat
  end if
end tell"""], capture_output=True, timeout=30)


def app_pids(bundles: list[str]) -> set[int]:
    """Processes running from any of these .app bundles."""
    listed = subprocess.run(["/bin/ps", "-axo", "pid=,comm="], capture_output=True, text=True).stdout
    found = set()
    for line in listed.splitlines():
        pid, _, path = line.strip().partition(" ")
        if any(path.strip().startswith(bundle.rstrip("/") + "/") for bundle in bundles):
            found.add(int(pid))
    return found


def stop(pids: set[int]) -> None:
    """Asks each process to quit, then kills what is left after 10 s."""
    for signal in ("-TERM", "-KILL"):
        for pid in pids:
            subprocess.run(["/bin/kill", signal, str(pid)], capture_output=True)
        deadline = time.monotonic() + 10
        while pids and time.monotonic() < deadline:
            pids = {pid for pid in pids
                    if subprocess.run(["/bin/kill", "-0", str(pid)], capture_output=True).returncode == 0}
            time.sleep(0.2)


def multi_app_setup(args, task: str, seed: int, bench: Path, d: Path):
    """Resets the pack task, opens its apps in the background and lanes them. Returns what
    `benchlab_setup` does."""
    cdb = adapter(bench)
    meta = json.loads((bench / "probes" / task / "task.json").read_text())
    artifacts = d / "artifacts"
    artifacts.mkdir()
    run = cdb.CdbTask(meta, artifacts, seed)
    if subprocess.run(["/usr/bin/pgrep", "-f", str(run.workspace)], capture_output=True).returncode == 0:
        raise SystemExit(f"apps from an earlier trial still use {run.workspace}; quit them first")
    run.reset()
    names, services, lanes, bundles = [], [], [], []
    # Every process of a task app that starts from here on is this trial's, even one with no
    # file argument for the workspace check to match: an agent closed GnuCash's last window
    # (which quits it), and Hush started it again by name. That GnuCash outlived the trial,
    # and later trials' agents saw its unsaved edits instead of the reset book.
    for app in run.apps():
        command = [run.sub(part) for part in app["command"]]
        if ".app/" in command[0]:
            bundles.append(command[0].split(".app/")[0] + ".app")
    before = app_pids(bundles)
    launched = time.monotonic()
    for app in run.apps():
        env = {k: run.sub(v) for k, v in (app.get("env") or {}).items()}
        cwd = run.sub(app["cwd"]) if app.get("cwd") else str(run.bundle)
        argv = [run.sub(part) for part in app["command"]]
        if app.get("kind") == "electron":
            argv = cdb.electron_argv(argv, cwd, cdb.app_display_name(app))
        if ".app/" not in argv[0]:
            # A local service (G04's archive site) has no window: a child process is fine.
            with (artifacts / f"app-{app['id']}.log").open("ab") as log:
                services.append(subprocess.Popen(argv, cwd=cwd, env={**os.environ, **env},
                                                 stdout=log, stderr=log, start_new_session=True))
            ready = app.get("ready") or {}
            if ready.get("url"):
                run._wait_http(run.sub(ready["url"]), float(ready.get("timeout_seconds", 20)))
            continue
        # LaunchServices doesn't keep the working directory, so an Electron app's "." becomes
        # its folder.
        bundle = argv[0].split(".app/")[0] + ".app"
        rest = [cwd if part == "." else part for part in argv[1:]]
        lanes.append(hush_open(args.hush, bundle, env, rest))
        names.append(bundle_name(bundle))

    time.sleep(max(0.0, DOORMAN_SETTLE - (time.monotonic() - launched)))
    for name in dict.fromkeys(names):
        said = lane(args.hush, name, time.monotonic() + 30)
        lanes.append(said)
        opened = re.search(r'opened window "([^"]+)"', said)
        if opened:
            close_others(run.workspace, opened.group(1))
    lanes += sweep(args.hush, args.watch, list(dict.fromkeys(names)))

    def finish(exit_code: int) -> dict:
        result = run.evaluate(exit_code)
        subprocess.run(["/usr/bin/pkill", "-f", "--", str(run.workspace)], capture_output=True)
        # GnuCash and LibreOffice take a few seconds to quit; the next trial refuses to start
        # while any app still uses the workspace.
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and subprocess.run(
                ["/usr/bin/pgrep", "-f", "--", str(run.workspace)], capture_output=True).returncode == 0:
            time.sleep(0.2)
        stop(app_pids(bundles) - before)
        for service in services:
            service.terminate()
            service.wait(timeout=5)
        (d / "adapter.log").write_text("\n".join(run.log) + "\n")
        run.clean_workspace()
        return {
            "passed": bool(result["passed"]),
            "score": result.get("score"),
            "failed_checks": [n for n, ok in (result.get("checks") or {}).items() if not ok],
            "harness_error": result.get("harness_error"),
        }

    return run.brief(), meta, lanes, finish


DISPLAYS_PLIST = Path("/Library/Preferences/com.apple.windowserver.displays.plist")


def remembered_displays() -> int | None:
    """How many displays macOS remembers. Each new one stays for good, and a lane display with a
    new identity every time once left 742 of them and ColorSync at 200% CPU."""
    done = subprocess.run(["/usr/bin/plutil", "-convert", "json", "-o", "-", str(DISPLAYS_PLIST)],
                          capture_output=True, text=True)
    try:
        return len(json.loads(done.stdout)["DisplayUUIDMappings_v3"]["UsedUUIDs"])
    except (ValueError, KeyError, TypeError):
        return None


def footprint_mb(pid: int) -> float:
    """The memory macOS charges to a process (Activity Monitor's Memory column). Resident size
    won't do: it counts the reclaimable picture cache Apple's text recognition maps into the
    Hush host, which read as 1,057 MB when the host's footprint was 27 MB."""
    usage = (ctypes.c_uint64 * 64)()  # rusage_info_v2 and room to spare
    if _LIBPROC.proc_pid_rusage(pid, 2, ctypes.byref(usage)) != 0:
        return 0.0
    return usage[9] / (1024 * 1024)  # ri_phys_footprint, after the 16-byte uuid and 7 counters


_LIBPROC = ctypes.CDLL("/usr/lib/libproc.dylib")


class Watchdog:
    """Samples the Mac's resources every few seconds while a trial runs, and ends the trial when
    Hush or the system it leans on stays past a limit: a trial must never make the owner's Mac
    slow or hot. Records the peaks for the row."""

    EVERY = 5.0
    # Over the limit for this many samples in a row (15 s) trips it: a launch spikes briefly.
    SUSTAINED = 3
    LIMITS = {"hush_cpu": 150.0, "colorsync_cpu": 150.0, "hush_mem_mb": 2048.0}

    def __init__(self, hush: Path):
        self.hush = str(hush)
        self.peaks = {"hush_cpu": 0.0, "hush_mem_mb": 0.0, "colorsync_cpu": 0.0,
                      "windowserver_cpu": 0.0, "load": 0.0}
        self.over = {name: 0 for name in self.LIMITS}
        self.tripped: str | None = None
        self.proc: subprocess.Popen | None = None
        self.displays_before = remembered_displays()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def sample(self) -> dict:
        listed = subprocess.run(["/bin/ps", "-Ao", "pcpu=,pid=,command="], capture_output=True,
                                text=True).stdout
        now = {"hush_cpu": 0.0, "hush_mem_mb": 0.0, "colorsync_cpu": 0.0, "windowserver_cpu": 0.0}
        for line in listed.splitlines():
            parts = line.split(None, 2)
            if len(parts) < 3:
                continue
            cpu, pid, command = float(parts[0]), int(parts[1]), parts[2]
            if command.startswith(self.hush):
                now["hush_cpu"] += cpu
                now["hush_mem_mb"] += footprint_mb(pid)
            elif "colorsync" in command:
                now["colorsync_cpu"] += cpu
            elif "/WindowServer" in command.split(" ", 1)[0]:
                now["windowserver_cpu"] += cpu
        now["load"] = os.getloadavg()[0]
        return now

    def _run(self) -> None:
        while not self._stop.wait(self.EVERY):
            now = self.sample()
            for name, value in now.items():
                self.peaks[name] = max(self.peaks[name], round(value, 1))
            for name, limit in self.LIMITS.items():
                self.over[name] = self.over[name] + 1 if now[name] > limit else 0
                if self.over[name] >= self.SUSTAINED and not self.tripped:
                    self.tripped = f"{name} stayed above {limit:g} ({now[name]:.0f}) for {self.SUSTAINED} samples"
                    if self.proc and self.proc.poll() is None:
                        self.proc.kill()

    def stop(self) -> dict:
        self._stop.set()
        self._thread.join(timeout=self.EVERY + 2)
        after = remembered_displays()
        added = (after - self.displays_before) if None not in (after, self.displays_before) else None
        if added and not self.tripped:
            self.tripped = f"macOS now remembers {added} more display(s)"
        return {**self.peaks, "displays_added": added, "tripped": self.tripped}


def trial(args, task: str, run_index: int, bench: Path, out: Path) -> dict | None:
    seed = seed_for(task, run_index)
    d = out / f"{task}-{run_index}-{args.label}"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)

    # From before the apps open, so a launch that shows on the user's screen counts too.
    watch_log = d / "watch.jsonl"
    apps = watched_apps(task, bench)
    watcher = subprocess.Popen([str(args.watch), ",".join(apps), str(watch_log)])
    watchdog = Watchdog(args.hush)
    watchdog.start()
    try:
        start_host(args.hush)
        setup = multi_app_setup if task in MULTI_APP else benchlab_setup
        brief, meta, lanes, finish = setup(args, task, seed, bench, d)
    except BaseException:
        watcher.terminate()
        watchdog.stop()
        raise
    prompt = (
        brief.rstrip()
        + "\n\n"
        + BACKGROUND_BRIEF
        + f"\n\nYou have {meta['timeout_s']} seconds and {meta['max_turns']} turns.\n"
    )
    (d / "prompt.txt").write_text(prompt)
    if args.hold:
        # No agent: the apps stay open in the lane for driving by hand with the `hush` CLI,
        # until `done` appears in the trial folder. Then the bench's own evaluator scores it.
        print(f"holding {task}: brief in {d / 'prompt.txt'}; touch {d / 'done'} to score and close", flush=True)
        while not (d / "done").exists():
            time.sleep(1)
        watchdog.stop()
        watcher.terminate()
        watcher.wait()
        print(json.dumps(finish(0)), flush=True)
        return None
    system_prompt = SYSTEM_PROMPT
    if meta.get("browser"):  # claude_arms.system_prompt_for(browser=True)
        system_prompt = system_prompt.replace(
            "Do not use the network.", "Do not use the internet; the task's localhost site is allowed."
        )

    work = Path(tempfile.mkdtemp(prefix="cdb-hush-"))
    mcp = work / "mcp.json"
    mcp.write_text(json.dumps({"mcpServers": {"hush": {
        "command": str(args.hush), "args": ["mcp"], "env": {"TMPDIR": HUSH_ENV["TMPDIR"]}}}}))
    env = {k: os.environ[k] for k in ("HOME", "PATH", "USER", "LANG", "TMPDIR", "TERM") if k in os.environ}
    env.update(CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", CLAUDE_CODE_DISABLE_CLAUDE_MDS="1", DISABLE_AUTOUPDATER="1")
    if args.agent:
        command = [sys.executable, str(HERE / "external_arm.py"), args.model, system_prompt,
                   str(mcp), str(meta["max_turns"]), str(meta["timeout_s"]), str(args.agent)]
    elif args.model.startswith("gpt-"):
        command = [sys.executable, str(HERE / "codex_arm.py"), args.model, system_prompt,
                   str(mcp), str(meta["max_turns"]), str(meta["timeout_s"]), args.effort]
    else:
        command = [
            args.claude, "-p", "--model", args.model, "--system-prompt", system_prompt,
            "--strict-mcp-config", "--mcp-config", str(mcp),
            "--output-format", "stream-json", "--verbose", "--no-session-persistence",
            "--tools", "ToolSearch", "--setting-sources", "project", "--permission-mode", "dontAsk",
            "--max-turns", str(meta["max_turns"]), "--max-budget-usd", "6",
            "--allowedTools", "mcp__hush",
            # Hush's `script` runs AppleScript, and AppleScript's `do shell script` is a shell: the
            # bench offers no coding tools, so every pass here is through the GUI alone.
            "--disallowedTools", "mcp__hush__script",
        ]
    started = time.monotonic()
    agent_started = time.time()
    exit_code = 124
    with (d / "stream.jsonl").open("w") as stream, (d / "agent.stderr").open("w") as errors:
        # On stdin: `--allowedTools` takes a list and would swallow a prompt argument.
        agent = subprocess.Popen(command, stdin=subprocess.PIPE, text=True, stdout=stream,
                                 stderr=errors, env=env, cwd=work)
        watchdog.proc = agent
        try:
            agent.communicate(prompt, timeout=meta["timeout_s"] + 30)
            exit_code = agent.returncode
            timed_out = False
        except subprocess.TimeoutExpired:
            agent.kill()
            agent.communicate()
            timed_out = True
    wall = round(time.monotonic() - started, 1)
    resources = watchdog.stop()
    watcher.terminate()
    watcher.wait()
    shutil.rmtree(work, ignore_errors=True)

    provider = "external" if args.agent else "codex" if args.model.startswith("gpt-") else "claude"
    scored = finish(exit_code)
    seen = disturbances(watch_log, apps, agent_started)
    row = {
        "task": task,
        "run": run_index,
        "seed": seed,
        "model": args.model,
        "agent": provider,
        "reasoning_effort": args.effort if provider == "codex" else "agent default",
        "turn_unit": "Claude turns" if provider == "claude" else "tool calls",
        **scored,
        # While the agent works, as Bench v2 scores it (its apps open in sight, before the
        # simulated user's window comes forward). Launch flashes are in the `launch_` fields.
        "undisturbed": not (seen["task_app_activated"] or seen["task_app_in_sight"]),
        "wall_seconds": wall,
        # Peaks while the trial ran (see `Watchdog`).
        "resources": resources,
        "timed_out": timed_out,
        "lanes": [" | ".join(said.strip().splitlines()[:3]) for said in lanes],
        **summarize_stream(d / "stream.jsonl"),
        **seen,
    }
    enforce_limits(row, meta, exit_code)
    (d / "row.json").write_text(json.dumps(row, indent=2))
    if resources["tripped"]:
        raise SystemExit(f"{task} run {run_index}: stopped to spare the Mac: {resources['tripped']}")
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bench", type=Path, required=True, help="cua-driver-bench/automated-eval/macos_bench")
    parser.add_argument("--build", type=Path, required=True, help="directory with BenchLab.app (swift/build.sh)")
    parser.add_argument("--hush", type=Path, default=Path(os.environ.get("CARGO_TARGET_DIR", REPO / "target")) / "release/hush")
    parser.add_argument("--watch", type=Path, required=True, help="the built Watch.swift")
    parser.add_argument("--claude", default=shutil.which("claude") or "claude")
    parser.add_argument("--agent", type=Path, help="Trusted JSON lines agent executable (requires --model)")
    parser.add_argument("--effort", choices=("low", "medium", "high"), default="medium",
                        help="Codex reasoning effort for this trial only")
    parser.add_argument("--model",
                        help="Claude model ID, or gpt-* to use the signed-in Codex CLI")
    parser.add_argument("--tasks", nargs="+", default=TASKS)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--out", type=Path, default=HERE / "results")
    parser.add_argument("--hold", action="store_true", help="open the apps and wait, with no agent")
    args = parser.parse_args()
    if args.agent:
        args.agent = args.agent.resolve()
        if not args.model or not args.agent.is_file() or not os.access(args.agent, os.X_OK):
            parser.error("--agent requires an executable and an explicit --model")
    args.model = args.model or "claude-sonnet-5-6"
    if not args.agent and not (args.model.startswith(("gpt-", "claude-"))
                               or args.model in {"opus", "sonnet", "haiku"}):
        parser.error("For other models, specify a trusted --agent executable")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./:\[\]-]*", args.model):
        parser.error("Invalid model ID")
    args.label = ("external-" if args.agent else "") + args.model.replace("/", "%2F")
    # Absolute: BenchLab and the apps open through `open`, which starts them in /.
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    rows_file = args.out / f"rows-{args.label}.jsonl"
    for run_index in range(args.runs):
        for task in args.tasks:
            row = trial(args, task, run_index, args.bench, args.out)
            if row is None:
                continue
            if row.get("harness_error"):
                print(f"{task} run {run_index}: harness error {row['harness_error']}, not scored", flush=True)
            with rows_file.open("a") as rows:
                rows.write(json.dumps(row) + "\n")
            cost = "cost unavailable" if row["cost_usd"] is None else f"${row['cost_usd']:.2f}"
            print(
                f"{task} run {run_index}: {'PASS' if row['passed'] else 'fail'}"
                f"{'' if row['undisturbed'] else ' (DISTURBED)'} · {row['agent_seconds']} s · "
                f"{row['calls_used']} calls · {cost} · failed {row['failed_checks']}",
                flush=True,
            )


if __name__ == "__main__":
    main()
