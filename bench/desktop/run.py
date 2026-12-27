"""Inspect the opening state of six apps without touching a personal desktop."""

import json
import re
import subprocess
import time
from pathlib import Path

from guest import Blocked, Desktop


def targets():
    developer = subprocess.check_output(["xcode-select", "-p"], text=True).strip()
    apps = Path(developer).parent / "Applications"
    return [
        apps / "Create ML.app",
        apps / "Icon Composer.app",
        apps / "Instruments.app",
        Path("/System/Applications/Automator.app"),
        Path("/System/Applications/Utilities/System Information.app"),
        Path("/Applications/Keka.app"),
    ]


def safe_read(name, text):
    # System Information can contain serial numbers and hardware identifiers.
    if name == "System Information":
        text = "\n".join(line for line in text.splitlines() if re.fullmatch(
            r' *[a-z]\d+ \w+ "(?:Hardware|Memory|Graphics/Displays|Network|Software)"( \[selected\])?', line))
    return text[:6200]


def main():
    desktop = Desktop()
    report = []
    for bundle in targets():
        item = {"app": bundle.stem}
        report.append(item)
        start = time.monotonic()
        try:
            with desktop.launch(bundle) as call:
                item["launch_ms"] = round((time.monotonic() - start) * 1000)
                initial = call("observe", "--full")
                item["initial"] = safe_read(bundle.stem, initial)
                if bundle.stem != "System Information":
                    item["menus"] = safe_read(bundle.stem, call("observe", "--menus"))
        except Blocked as exc:
            item["blocked"] = str(exc)
        print(item["app"], item.get("blocked", "inspected"))
        (desktop.root.parent / "desktop.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
