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


def ready(call, item):
    deadline = time.monotonic() + 10
    errors = item["waiting"] = []
    while True:
        try:
            screen = call("observe", "--full")
            if re.search(r'^# .+ · window "', screen, re.M):
                return screen
            raise Blocked("no window")
        except Blocked as error:
            if not errors or errors[-1] != str(error):
                errors.append(str(error))
            if time.monotonic() > deadline or "needs Accessibility" in str(error):
                raise


def switch_and_restore(call, item, screen, options):
    popup = re.compile(r'^ *([a-z]\d+) popup(?: "[^"]*")? = "([^"]+)"$', re.M)
    def selected(text):
        controls = [(ref, value) for ref, value in popup.findall(text) if value in options]
        if len(controls) != 1:
            raise Blocked("no unique popup with expected choices")
        return controls[0]
    ref, original = selected(screen)
    alternate = next(value for value in options if value != original)
    for value in [alternate, original]:
        reply = call("act", f'pick {ref} "{value}"')
        screen = call("observe", "--full")
        item.setdefault("steps", []).append({"pick": value, "reply": reply[:2400], "read": screen[:2400]})
        ref, actual = selected(screen)
        if actual != value or "# 1/1 steps" not in reply:
            raise Blocked("selection not verified")
    item["completed"] = True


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
                item["new_window"] = desktop.started
                item["process"] = desktop.process_state
                item["at_launch"] = [name for name in ("SecurityAgent", "CoreServicesUIAgent",
                    "System Settings", "UserNotificationCenter", "Installer", "Xcode", "ReportCrash")
                    if name + " · running" in desktop._run("apps")]
                initial = ready(call, item)
                item["ready_ms"] = round((time.monotonic() - start) * 1000)
                item["initial"] = safe_read(bundle.stem, initial)
                if bundle.stem != "System Information":
                    item["menus"] = safe_read(bundle.stem, call("observe", "--menus"))
                if bundle.stem == "Keka":
                    switch_and_restore(call, item, initial, ["7Z", "ZIP", "TAR"])
        except Blocked as exc:
            item["blocked"] = str(exc)
        print(item["app"], item.get("blocked", "inspected"))
        (desktop.root.parent / "desktop.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
