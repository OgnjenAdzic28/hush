"""Run the reversible tasks in cases.json on one disposable Mac, in order."""

import json
import os
import subprocess
from pathlib import Path
from time import monotonic

from control import Control
from guest import Blocked, Desktop
from keka import prepare_keka
from reading import parse, title


def targets(root):
    system = Path("/System/Applications")
    developer = subprocess.check_output(["xcode-select", "-p"], text=True, timeout=10).strip()
    xcode = Path(developer).parent / "Applications"
    try:
        keka = prepare_keka(root)
    except (OSError, ValueError, subprocess.SubprocessError):
        keka = None
    return {
        "Create ML": xcode / "Create ML.app",
        "Icon Composer": xcode / "Icon Composer.app",
        "Instruments": xcode / "Instruments.app",
        "Automator": system / "Automator.app",
        "System Information": system / "Utilities/System Information.app",
        "Keka": keka,
    }


def safe_read(name, text):
    # Keep only the known category names from the system report.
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


def ready(call):
    deadline = monotonic() + 25
    while True:
        try:
            if title(call("observe", "--full")) is not None:
                return
            raise Blocked("no window")
        except Blocked as exc:
            if monotonic() >= deadline or str(exc) not in {
                "observe isn't responding",
                "observe no windows",
                "observe no window",
                "observe no open windows",
                "no window",
            }:
                raise


def attempt(desktop, bundle, task, result):
    if bundle is None:
        raise Blocked("bundle unavailable")
    start = monotonic()
    with desktop.launch(bundle) as call:
        result["launch_ms"] = round(1000 * (monotonic() - start), 2)
        ready(call)
        result["ready_ms"] = round(1000 * (monotonic() - start), 2)
        actor = Control(call, lambda s: safe_read(bundle.stem, s), result["events"])
        hot = monotonic()
        try:
            actor.execute(task)
        finally:
            result["wall_ms"] = round(1000 * (monotonic() - hot), 2)


def main():
    desktop = Desktop()
    cases = json.loads(Path(__file__).with_name("cases.json").read_text())
    trials = [
        {"app": name, "completed": False, "events": [], "blocked": "not attempted"} for name in cases
    ]
    out = desktop.root.parent / "desktop.json"
    out.write_text(json.dumps(trials, indent=2))
    bundles = targets(desktop.root)
    if cases.keys() != bundles.keys():
        raise SystemExit("Tasks and bundles disagree")
    for record in trials:
        name = record["app"]
        try:
            attempt(desktop, bundles[name], cases[name], record)
        except Blocked as exc:
            record["blocked"] = str(exc)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            record["blocked"] = type(exc).__name__
        else:
            record["completed"] = True
            del record["blocked"]
        print(name, record.get("blocked", "verified"))
        out.write_text(json.dumps(trials, indent=2))
    done = sum(t["completed"] for t in trials)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(f"### {done}/{len(trials)} verified\n", file=summary)
        for record in trials:
            print(f"- {record['app']} · {record.get('blocked', 'verified')}", file=summary)
    if done != len(trials):
        raise SystemExit("Incomplete tasks. See desktop.json for evidence.")


if __name__ == "__main__":
    main()
