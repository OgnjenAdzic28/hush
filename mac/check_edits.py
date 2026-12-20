"""Replay approved actions on synthetic forms. No real clicks or writes."""

import json
import subprocess
import sys

NAME = 't1 field "Name" = "Ada"'
TITLE = 't2 field "Title" = "Editor"'
SAVE = "b1 button Save"
form = NAME + "\n" + TITLE + "\n" + SAVE
name = ('set t1 "Ada"', NAME + '\nt2 field "Title" = "Old"\n' + SAVE)
title = ('set t2 "Editor"', form)
both = "Set Name to Ada and Title to Editor"
cases = [
    ("Rename the Name field to Ada", [name], "done", NAME),
    ("Please change Name to Ada.", [name], "done", NAME),
    ("Enter Ada in the Name field", [name], "done", NAME),
    (
        "Open the Profile tab and change Name to Ada",
        [(None, "b9 button Profile"), ("click b9", 't1 field "Name" = "Old"'), name],
        "done",
        NAME,
    ),
    (both, [name], "step", 'set t2 "Editor"'),
    (both, [name, title], "done", TITLE),
    (both + " and then click Save", [name, title], "step", "click b1"),
    ("Set Name to Ada and Title to Ada", [name], "step", 'set t2 "Ada"'),
    (
        "Set Name to Smith, Jane and Title to Editor",
        [
            ('set t1 "Smith, Jane"', name[1].replace("Ada", "Smith, Jane")),
            title[:1] + (form.replace("Ada", "Smith, Jane"),),
        ],
        "done",
        TITLE,
    ),
    (
        "Set Name to Fruit and veg and then click Save",
        [('set t1 "Fruit and veg"', form.replace("Ada", "Fruit and veg"))],
        "step",
        "click b1",
    ),
    (both, [name, (title[0], form.replace("Ada", "Old"))], "ask", None),
    (both, [name, (title[0], form.replace("Editor", "Editor II"))], "ask", None),
    ("Set Name to Ada", [(name[0], 't1 field "Address" = "Ada"')], "ask", None),
    (
        "Set Name to Ada and click Save",
        [(name[0], form.replace("Ada", "Bob"))],
        "ask",
        None,
    ),
]


def check(task, history, action, expected):
    request = dict(
        task=task,
        allowed_apps=["Ledger"],
        recent=[dict(app="Ledger", step=s, outline=o) for s, o in history],
    )
    output = subprocess.run(
        [sys.argv[1]],
        input=json.dumps(request),
        text=True,
        capture_output=True,
        timeout=30,
        check=True,
    )
    plan = json.loads(output.stdout)
    ok = [k for k in ("done", "step", "ask", "read") if k in plan] == [action]
    if action == "done":
        ok &= plan.get("evidence") == expected
    elif action == "step":
        ok &= plan.get("step") == expected
    else:
        ok &= bool(plan.get("ask"))
    print(
        json.dumps({"task": task, "expected": action, "plan": plan, "ok": ok}),
        flush=True,
    )
    return ok


hits = sum(check(*case) for case in cases)
print(json.dumps({"passed": hits, "attempts": len(cases)}))
if hits != len(cases):
    sys.exit(1)
