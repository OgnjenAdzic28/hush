"""Compare the same verified navigation on the same warm guest."""

import re
import json
from time import monotonic
from goals import Blocked, items, one


def start(screen, task):
    header = re.search(r'^# .* · window "([^"]*)" \d+x\d+', screen, re.M)
    if not header:
        raise Blocked("no window title")
    tabs = [n for n in items(screen) if n.role == "tab"]
    named = [one([n for n in tabs if n.name == s]) for s in task[1:]]
    if len({n.parent for n in named}) != 1:
        raise Blocked("different tab groups")
    selected = one([n for n in tabs if n.parent == named[0].parent and n.selected])
    if not selected.name:
        raise Blocked("unnamed view")
    path = [selected.name]
    for n in named:
        if n.name != path[-1]:
            path.append(n.name)
    if task[0] == "visit_restore" and path[-1] != path[0]:
        path.append(path[0])
    if path[-1] != path[0] or len(path) < 3:
        raise Blocked("not a reversible sequence")
    return header[1], path


def qualify(task, screen):
    if task[0] not in {"visit", "visit_restore"}:
        return None
    try:
        return start(screen, task)
    except Blocked:
        return None


def measure(call, task, request, qualified, mode):
    if request:
        from language import predict

        if predict(request) != task:
            raise Blocked("intent drift")
    current = call("observe", "--full")
    title, path = start(current, task)
    if (title, path) != qualified:
        raise Blocked("starting state changed")
    args = ("--window", title)
    if mode == "plan":
        commands = ["select tab " + json.dumps(s, ensure_ascii=False) for s in path[1:]]
        receipt = call("plan", *args, *commands)
        n = len(commands)
        if not receipt.startswith(f"# {n}/{n} steps verified · 0 already satisfied\n"):
            raise Blocked("plan incomplete")
    else:
        for label in path[1:]:
            target = one([n for n in items(current) if n.role == "tab" and n.name == label])
            if target.selected:
                raise Blocked("no transition")
            current = call("act", *args, "--full", "click " + target.ref)
            current = current.split("# Previous views")[0]
            expected = one([n for n in items(current) if n.role == "tab" and n.name == label])
            if (
                not expected.selected
                or len(
                    [
                        n
                        for n in items(current)
                        if n.role == "tab" and n.parent == expected.parent and n.selected
                    ]
                )
                != 1
            ):
                raise Blocked("wrong intermediate state")
    if start(call("observe", "--full"), task) != qualified:
        raise Blocked("restoration failed")


def pairs(invoke, task, request, qualified, output):
    for index in range(6):
        for mode in ("plan", "ordinary") if index % 2 else ("ordinary", "plan"):
            events = []
            record = dict(pair=index + 1, variant=mode, completed=False, events=events)
            output.append(record)
            t = monotonic()
            try:
                measure(lambda *args: invoke(events, *args), task, request, qualified, mode)
                record["completed"] = True
            except Blocked as exc:
                record["blocked"] = str(exc)
                return
            finally:
                record["wall_ms"] = round(1000 * (monotonic() - t), 2)
