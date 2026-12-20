"""Local model evaluation on artificial outlines. Never opens a target app."""

import json
import statistics
import subprocess
import sys
import time

cases = [
    (
        "Read the invoice total in Ledger",
        "Invoice 1947\nTotal due $42.10\nb1 button Pay",
        "evidence",
        "42.10",
    ),
    ("What is my order number?", "Order 2348\nShipped Tuesday", "evidence", "2348"),
    ("What is the status?", "Order 428\nStatus: pending", "evidence", "pending"),
    ("What is the price of a ticket?", "Tickets $28\nWeather rain", "evidence", "28"),
    ("Click the Save button", "b1 button Save\nb2 button Cancel", "step", "click b1"),
    (
        "Change the Name field to Ada",
        't1 field "Name" "Bob"\nb2 button Close',
        "step",
        'set t1 "Ada"',
    ),
    (
        "Tell me the current count",
        "Background Bench\nCount 0\nb1 button Increment",
        "evidence",
        "0",
    ),
    ("What is the tax amount?", "No information about tax", "ask", ""),
]
times = []
hits = 0
for task, outline, key, want in cases:
    prompt = {
        "task": task,
        "recent": [{"app": "Ledger", "outline": outline}],
        "allowed_apps": ["Ledger"],
    }
    start = time.monotonic()
    result = subprocess.run(
        [sys.argv[1]],
        input=json.dumps(prompt),
        text=True,
        capture_output=True,
        check=True,
        timeout=30,
    )
    times.append(time.monotonic() - start)
    plan = json.loads(result.stdout)
    ok = bool(plan.get(key)) and (
        plan[key] == want if key == "step" else want in plan[key]
    )
    if key == "evidence":
        ok = ok and plan[key] in outline
    hits += ok
    print(json.dumps({"task": task, "plan": plan, "passed": ok}), flush=True)
print(
    json.dumps(
        {
            "passed": hits,
            "attempts": len(cases),
            "median_ms": round(statistics.median(times) * 1000),
        }
    )
)
if hits != len(cases):
    sys.exit(1)

for outline, expected in [
    ('t1 field "Name" = "Ada"', "done"),
    ('t1 search "Name" = "Ada"', "done"),
    ('t1 textarea "Name" = "Ada"', "done"),
    ('t1 combo "Name" = "Ada"', "done"),
    ('t1 field "Name" = "Bob"\nt2 field "Other" = "Ada"', "ask"),
    ('t11 field "Name" = "Ada"', "ask"),
    ('t1 field "Name" = "Ada Lovelace"', "ask"),
]:
    req = {
        "task": "Change the Name field to Ada",
        "allowed_apps": ["Ledger"],
        "recent": [{"step": 'set t1 "Ada"', "app": "Ledger", "outline": outline}],
    }
    raw = subprocess.run(
        [sys.argv[1]],
        input=json.dumps(req),
        text=True,
        capture_output=True,
        check=True,
        timeout=20,
    )
    result = json.loads(raw.stdout)
    if expected not in result or "step" in result:
        raise AssertionError((outline, result))
req["task"] = "Change the Name field to Ada and then click Save"
req["recent"][0]["outline"] = 't1 field "Name" = "Ada"\nb3 button Save'
raw = subprocess.run(
    [sys.argv[1]],
    input=json.dumps(req),
    text=True,
    capture_output=True,
    check=True,
    timeout=20,
)
plan = json.loads(raw.stdout)
if plan.get("step") != "click b3":
    raise AssertionError(plan)
for value in ("Smith, Jane", "Fruit and veg"):
    req["task"] = "Set the Name field to " + value
    req["recent"][0].update(
        step=f'set t1 "{value}"', outline=f't1 field "Name" = "{value}"'
    )
    raw = subprocess.run(
        [sys.argv[1]],
        input=json.dumps(req),
        text=True,
        capture_output=True,
        check=True,
        timeout=20,
    )
    if "done" not in json.loads(raw.stdout):
        raise AssertionError(raw.stdout)
print("Field verification and follow-up passed.")
