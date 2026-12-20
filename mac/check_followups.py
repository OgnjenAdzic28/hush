"""Check the result after the final approved action, including trailing clicks."""

import json
import subprocess
import sys


def check(task, history, action):
    request = {
        "allowed_apps": ["Ledger"],
        "task": task,
        "recent": [
            {"app": "Ledger", "step": step, "outline": outline}
            for step, outline in history
        ],
    }
    result = subprocess.run(
        [sys.argv[1]],
        input=json.dumps(request),
        check=True,
        text=True,
        capture_output=True,
        timeout=30,
    )
    plan = json.loads(result.stdout)
    print(task, action, plan)
    return action in plan and (action != "done" or bool(plan.get("verified_fields")))


form = 't1 field "Name" = "Ada"\nt2 field "Title" = "Editor"\nb1 button Save'
before = form.replace("Ada", "Bob")
rename = ('set t1 "Ada"', form)
task = "Set Name to Ada and Title to Editor and then click Save"
edited = [rename, ('set t2 "Editor"', form)]
cases = [
    ("Change my name to Ada", [rename], "done"),
    ("Change Name to Ada", [(None, before), ("click t1", before), rename], "done"),
    (task, edited + [("click b1", form)], "done"),
    (task, edited + [("click b1", before)], "ask"),
    (task, edited + [("click b2", form)], "ask"),
]
hits = sum(check(*case) for case in cases)
print(hits, "of", len(cases))
if hits != len(cases):
    sys.exit(1)
