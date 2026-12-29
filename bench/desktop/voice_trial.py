"""Compare intermediate reads on the Voice board. Only these guest-owned row transitions."""

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from time import monotonic
from unittest.mock import patch

from control import Control
from guest import Blocked, Desktop
from reading import parse, title
from run import ready

VISITS = {
    "VoiceOver Utility": ("General", "Verbosity", "Navigation", "General"),
    "System Information": ("Hardware", "Memory", "Graphics/Displays", "Hardware"),
}


def checked_row(screen, name, current):
    rows = [r for r in parse(screen) if r.role == "row"]
    found = [r for r in rows if r.name == name]
    if len(found) != 1 or not found[0].enabled or sum(r.name == current for r in rows) != 1:
        raise Blocked("expected one enabled row")
    selected = [r for r in rows if r.indent == found[0].indent and r.selected]
    if len(selected) != 1 or selected[0].name != current or not selected[0].enabled:
        raise Blocked("wrong selection")
    return found[0].ref


class Visit:
    """The planner and simulated reviews cannot authorize any other command."""

    def __init__(self, call, app, window, result):
        self.app, self.window = app, window
        self.path = VISITS[app]
        self.result = result
        self.control = Control(call, lambda _: "", result["calls"])
        self.sent = 0
        self.reviewed = None

    def next_step(self, screen):
        current, target = self.path[self.sent : self.sent + 2]
        return "select " + checked_row(screen, target, current)

    def read(self):
        self.control.look("--window", self.window)
        if title(self.control.screen) != self.window:
            raise Blocked("window changed")
        return self.control.screen

    async def call(self, name, **args):
        if (
            args.get("app") != self.app
            or args.get("window", self.window) != self.window
            or args.get("native")
            or "focus" in args
        ):
            raise ValueError("unexpected target")
        if name == "observe" and args.get("full"):
            return await asyncio.to_thread(self.read)
        if (
            name != "act"
            or self.sent >= len(self.path) - 1
            or not self.reviewed
            or args.get("steps") != [self.reviewed]
            or self.next_step(self.control.screen) != self.reviewed
        ):
            raise ValueError("unreviewed step")
        full = self.result["mode"] == "reuse" and args.get("full")
        step, self.reviewed = self.reviewed, None
        self.sent += 1
        return await asyncio.to_thread(
            self.control.do, "act", "--window", self.window, *(["--full"] if full else []), step
        )

    async def close(self):
        pass

    async def plan(self, job, apps):
        if not job.history:
            return {"app": self.app, "read": True}
        screen = job.history[-1]["outline"]
        if title(screen) != self.window:
            raise Blocked("wrong planner window")
        current = self.path[self.sent]
        ref = checked_row(screen, current, current)
        self.result["selections"].append(current)
        if self.sent == len(self.path) - 1:
            proof = next(
                line.strip() for line in screen.splitlines() if line.strip().startswith(ref + " row ")
            )
            return {"app": self.app, "done": "Back to the starting category.", "evidence": proof}
        return {"app": self.app, "step": self.next_step(screen)}


async def exercise(visit):
    # A large change can include a full view even without --full. Restore the
    # earlier read policy in the control arm without altering Hush's response.
    if visit.result["mode"] == "ordinary":
        with patch("hush_voice.driver.intermediate_view", new=lambda *_: None):
            await run_board(visit)
    else:
        await run_board(visit)


async def run_board(visit):
    from hush_voice.board import Board
    from hush_voice.driver import Runner

    runner = Runner([visit.app], visit.plan, factory=lambda _: visit)
    board = Board(runner, lambda _: None)
    try:
        board.finish_speech("Visit " + " then ".join(visit.path[1:]) + ".")
        job = board.jobs[board.serial]
        await job.task
        for _ in visit.path[1:]:
            if job.state != "review" or job.describe().get("step") != visit.next_step(job.seen[1]):
                raise Blocked("missing expected review")
            visit.reviewed = job.describe()["step"]
            board.submit("approve task " + str(job.id))
            await job.task
        if (
            job.state != "done"
            or not job.proof
            or visit.result["selections"] != list(visit.path)
            or visit.result["calls"][-1]["verb"] != "observe"
        ):
            raise Blocked("voice task incomplete")
        checked_row(visit.control.screen, visit.path[-1], visit.path[-1])
        # Initial and final read, plus pre-read, action and post-read per step.
        if visit.result["mode"] == "ordinary" and len(visit.result["calls"]) != 2 + 3 * visit.sent:
            raise Blocked("unexpected number of ordinary calls")
    finally:
        await board.close()


def compare(call, app, window, trials):
    for index in range(6):
        for mode in ("reuse", "ordinary") if index % 2 else ("ordinary", "reuse"):
            result = {"mode": mode, "pair": index + 1, "verified": False, "selections": [], "calls": []}
            trials.append(result)
            started = monotonic()
            try:
                asyncio.run(exercise(Visit(call, app, window, result)))
                result["verified"] = True
            finally:
                result["wall_ms"] = round(1000 * (monotonic() - started), 2)
                # Actions can include the VM's name in their window title.
                for event in result["calls"]:
                    event.pop("steps", None)


def main():
    desktop = Desktop()
    output = desktop.root.parent / "desktop.json"
    records = [{"app": app, "completed": False, "trials": []} for app in VISITS]
    output.write_text(json.dumps(records))
    for record in records:
        app = record["app"]
        bundle = Path("/System/Applications/Utilities") / (app + ".app")
        try:
            with desktop.launch(bundle) as call:
                ready(call)
                window = title(call("observe", "--full"))
                if not window:
                    raise Blocked("unnamed window")
                compare(call, app, window, record["trials"])
                record["completed"] = True
        except (OSError, ValueError, Blocked, subprocess.SubprocessError) as exc:
            record["blocked"] = str(exc) if isinstance(exc, Blocked) else type(exc).__name__
        output.write_text(json.dumps(records, indent=2))
        print(app, record.get("blocked", "verified"))
    if not all(r["completed"] for r in records):
        raise SystemExit("Incomplete pairs. See desktop.json.")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "voice"))
    # Pay the import cost before either timed path.
    from importlib import import_module

    import_module("hush_voice.driver")
    main()
