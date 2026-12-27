"""Bounded trial on the checked-in goals in one disposable Mac VM."""

import json
import re
import time
from pathlib import Path

from guest import Blocked, Desktop
from doccontrol import Agent
from packages import prepare

HERE = Path(__file__).parent


def targets(desktop):
    packages = prepare(desktop.root, ["CotEditor", "HandBrake", "Audacity 4"])
    apps = Path("/System/Applications")
    return [
        apps / "Utilities/Script Editor.app",
        apps / "Utilities/VoiceOver Utility.app",
        apps / "Stickies.app",
        *(
            packages.get(name, desktop.root / "missing" / f"{name}.app")
            for name in ("CotEditor", "HandBrake", "Audacity 4")
        ),
    ]


def safe_read(name, text):
    # Keep the visible category names without retaining device values.
    if name == "System Information":
        text = "\n".join(
            line
            for line in text.splitlines()
            if re.fullmatch(
                r' *[a-z]\d+ \w+ "(?:Hardware|Memory|Graphics/Displays|Network|Software)"'
                r"(?: \[(?:selected|expanded|collapsed)(?:, (?:selected|expanded|collapsed))*\])?",
                line,
            )
        )
    return text[:9600]


def ready(call, item):
    until = time.monotonic() + 9
    errors = item["waiting"] = []
    while True:
        try:
            screen = call("observe", "--full")
            if re.search(r'^# .+ · window "', screen, re.M):
                return screen
            raise Blocked("no window")
        except Blocked as exc:
            if not errors or errors[-1] != str(exc):
                errors.append(str(exc))
            if time.monotonic() > until or "needs Accessibility" in str(exc):
                raise


def attempt(desktop, bundle, task, result):
    start = time.monotonic()
    with desktop.launch(bundle) as call:
        result["launch_ms"] = round((time.monotonic() - start) * 1000)
        result["new_window"] = desktop.started
        result["process"] = desktop.process_state
        result["initial"] = safe_read(bundle.stem, ready(call, result))
        result["ready_ms"] = round((time.monotonic() - start) * 1000)
        actor = Agent(call, lambda txt: safe_read(bundle.stem, txt), result["events"])
        desktop.times.clear()
        hot = time.monotonic()
        try:
            actor.execute(task)
            result["completed"] = True
        finally:
            result["wall_ms"] = round((time.monotonic() - hot) * 1000, 2)
            result["calls"] = desktop.times.copy()
            if not result["completed"] and bundle.stem != "System Information":
                try:
                    result["menus"] = safe_read(bundle.stem, call("observe", "--menus"))
                except Blocked:
                    pass


def main():
    desktop = Desktop()
    bundles = targets(desktop)
    cases = json.loads((HERE / "newtasks.json").read_text())
    trials = [
        {"app": p.stem, "completed": False, "events": [], "blocked": "not attempted"} for p in bundles
    ]
    out = desktop.root.parent / "desktop.json"
    out.write_text(json.dumps(trials, indent=2))
    for bundle, case, result in zip(bundles, cases, trials, strict=True):
        try:
            attempt(desktop, bundle, case, result)
            del result["blocked"]
        except Blocked as exc:
            result["blocked"] = str(exc)
        print(result["app"], result.get("blocked", "completed"))
        out.write_text(json.dumps(trials, indent=2))
    done = sum(t["completed"] for t in trials)
    print(f"{done}/{len(trials)} completed")


if __name__ == "__main__":
    main()
