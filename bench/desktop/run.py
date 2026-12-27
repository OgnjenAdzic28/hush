"""Bounded trial on the checked-in goals in one disposable Mac VM."""

import asyncio
import json
import re
import subprocess
import time
from pathlib import Path

from guest import Blocked, Desktop
from transfer import Transfer
from packages import prepare
from reading import parse, title
from paired import route, compare, pairs
from spoken import exercise

HERE = Path(__file__).parent


def targets(desktop):
    more = ["CotEditor", "HandBrake", "Audacity 4", "Inkscape", "krita"]
    packages = prepare(desktop.root, ["Keka", *more])
    developer = subprocess.check_output(["xcode-select", "-p"], text=True).strip()
    xcode = Path(developer).parent / "Applications"
    apps = Path("/System/Applications")
    return [
        xcode / "Create ML.app",
        xcode / "Icon Composer.app",
        xcode / "Instruments.app",
        apps / "Automator.app",
        apps / "Utilities/System Information.app",
        packages.get("Keka", desktop.root / "missing/Keka.app"),
        apps / "Utilities/Script Editor.app",
        apps / "Utilities/VoiceOver Utility.app",
        apps / "Stickies.app",
        *(packages.get(name, desktop.root / "missing" / f"{name}.app") for name in more),
        apps / "Utilities/Audio MIDI Setup.app",
    ]


def safe_read(name, text):
    # Keep the visible category names without retaining device values.
    if name == "Audio MIDI Setup":
        label = title(text)
        return label if label in {"Audio Devices", "MIDI Studio"} else ""
    if name == "System Information":
        labels = {"Hardware", "Memory", "Graphics/Displays", "Network", "Software"}
        text = "\n".join(
            " " * n.indent + f'{n.ref} {n.role} "{n.name}"' + (" [selected]" if n.selected else "")
            for n in parse(text)
            if n.role in {"row", "item", "cell", "tab", "button", "text"}
            and n.name in labels
            and n.value is None
        )
    return text[:9600]


def ready(call, item):
    until = time.monotonic() + 25
    busy_deadline = until + 60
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
            state = item.get("process", {}).get("last", [])
            busy = len(state) > 1 and state[0].startswith(("S", "R")) and float(state[1]) >= 5
            if time.monotonic() > (busy_deadline if busy else until) or "needs Accessibility" in str(
                exc
            ):
                raise


def attempt(desktop, bundle, task, result):
    start = time.monotonic()
    with desktop.launch(bundle) as call:
        result["launch_ms"] = round((time.monotonic() - start) * 1000)
        result["new_window"] = desktop.started
        result["process"] = desktop.process_state
        try:
            result["initial"] = safe_read(bundle.stem, ready(call, result))
        except Blocked:
            if bundle.stem not in ("System Information", "Audio MIDI Setup"):
                try:
                    result["menus"] = safe_read(bundle.stem, call("observe", "--menus"))
                except Blocked:
                    pass
            raise
        result["ready_ms"] = round((time.monotonic() - start) * 1000)
        actor = Transfer(call, lambda txt: safe_read(bundle.stem, txt), result["events"])
        desktop.times.clear()
        hot = time.monotonic()
        try:
            actor.execute(task)
            result["completed"] = True
        finally:
            result["wall_ms"] = round((time.monotonic() - hot) * 1000, 2)
            result["calls"] = desktop.times.copy()
            if not result["completed"] and bundle.stem not in (
                "System Information",
                "Audio MIDI Setup",
            ):
                if "a newer window in front, a window with no title" in result["initial"]:
                    try:
                        modal = call("observe", "--window", "", "--full")
                        result["modal_buttons"] = [
                            n.name
                            for n in parse(modal)
                            if n.role == "button"
                            and n.name
                            in {
                                "Cancel",
                                "Open",
                                "Allow",
                                "OK",
                                "Don't Allow",
                                "Check Automatically",
                                "Don’t Check",
                                "Continue",
                            }
                        ]
                    except Blocked:
                        pass
                try:
                    result["menus"] = safe_read(bundle.stem, call("observe", "--menus"))
                except Blocked:
                    pass

        if result["completed"] and task["kind"] in ("choice", "visit", "filter"):

            def scrub(text):
                return safe_read(bundle.stem, text)

            try:
                pairs(call, task, scrub, result.setdefault("fused", []))
                if not result["fused"][-1]["completed"]:
                    return
                if task["kind"] == "visit" and any(
                    n.role == "row" and n.name == task["choices"][0] for n in actor.nodes
                ):
                    goals = route(actor, task)
                    compare(call, task, scrub, result.setdefault("navigation", []), goals)
                    if result["navigation"][-1]["completed"]:
                        asyncio.run(
                            exercise(
                                bundle.stem,
                                title(actor.screen),
                                goals,
                                call,
                                result.setdefault("voice", {}),
                            )
                        )
            except (Blocked, ValueError, ImportError) as exc:
                result["timing_error"] = type(exc).__name__


def main():
    desktop = Desktop()
    bundles = targets(desktop)
    cases = json.loads((HERE / "cases.json").read_text()) + json.loads(
        (HERE / "newtasks.json").read_text()
    )
    cases.extend(json.loads((HERE / "transfer.json").read_text()))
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
