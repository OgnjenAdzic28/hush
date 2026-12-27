"""Save only reviewed desktop actions and one visible postcondition."""

import json
import os
import re
from pathlib import Path


def unstable(step):
    # Quoted labels and values can contain refs or commas. A drag has
    # two targets, so continue checking after each quoted string.
    targets = re.sub(r'"(?:[^"\\]|\\.)*"', '""', step)
    return bool(re.search(r"(?<!\w)[a-z]\d+(?!\w)|,|\[\d+\]", targets, re.I))


class Workflows:
    def __init__(self, root=None):
        self.root = root or Path.home() / ".config" / "hush" / "workflows"

    def path(self, name):
        if not re.fullmatch("[a-z][a-z0-9 -]{0,47}", name):
            raise ValueError(
                "Use a short workflow name of letters, digits, spaces or hyphens"
            )
        return self.root / (name + ".json")

    def save(self, job, name):
        if job.state != "done" or not job.steps or not job.proof:
            raise ValueError("Choose a completed task with verified changes")
        for item in job.steps:
            if item.get("checked"):
                raise ValueError("A checked plan requires a fresh request and cannot be saved as ordinary steps")
            if unstable(item["step"]):
                raise ValueError(
                    "Use named controls instead of temporary refs or coordinates"
                )
        steps = job.steps + [job.proof]
        path = self.path(name)
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        with open(path, "x", opener=lambda p, f: os.open(p, f, 0o600)) as f:
            json.dump(steps, f, indent=2)
        return path

    def load(self, name):
        path = self.path(name)
        plan = json.loads(path.read_text())
        if (
            not isinstance(plan, list)
            or not 2 <= len(plan) <= 40
            or not all(
                isinstance(s, dict)
                and "app" in s
                and ("step" if i < len(plan) - 1 else "done") in s
                for i, s in enumerate(plan)
            )
        ):
            raise ValueError("Invalid saved workflow")
        if any(
            not isinstance(s["step"], str) or unstable(s["step"]) for s in plan[:-1]
        ):
            raise ValueError("Use named controls in saved workflows")
        return plan
