#!/usr/bin/env python3
"""Only the planner is a test double. Both observations go through Hush."""

import json
import sys

turn = json.loads(sys.stdin.read().splitlines()[-1])
words = turn["task"].lower().split()
index = 0 if "first" in words else 1 if "second" in words else None
if index is None:
    raise ValueError("Expected first or second")
app = turn["allowed_apps"][index]
answer = {"app": app, "read": True}
if turn["recent"]:
    proof = "Second target" if index else "First target"
    if proof not in turn["recent"][-1]["outline"]:
        raise ValueError("Incorrect target or value")
    answer = {"app": app, "done": "Read window", "evidence": proof}
print(json.dumps(answer))
