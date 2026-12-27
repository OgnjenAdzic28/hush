"""One change per pair. Only warm, reversible tasks with confirmed restoration qualify."""

from time import monotonic
from control import Control
from guest import Blocked
from reading import title, quoted, parse


def signature(state, task):
    kind = task["kind"]
    heading = title(state.screen)
    if heading is None:
        raise Blocked("missing window")
    if kind == "visit":
        anchor = state.one({"row", "cell", "item", "tab", "button", "radio"}, task["choices"][0])
        return heading, anchor.role, state.current(anchor)
    if kind == "choice":
        selected = [
            n.value
            for n in state.nodes
            if n.role == "popup" and n.enabled and n.value in task["options"]
        ]
        if len(selected) != 1:
            raise Blocked("ambiguous choice")
        return heading, selected[0]
    if kind != "filter":
        raise Blocked("not reversible")
    if any(n.role == "search" for n in state.nodes):
        if state.one({"search"}).value != "":
            raise Blocked("active query")
        category = None
    else:
        roots = [
            n.name
            for n in state.nodes
            if n.role in {"button", "tab", "radio"} and n.selected and n.name.startswith("All ")
        ]
        if len(roots) != 1:
            raise Blocked("invalid filter root")
        category = task["target"] + " " + roots[0][4:]
    return heading, category, tuple(state.results(task["target"], category))


def pairs(call, task, scrub, result, runs=6):
    task = {k: v for k, v in task.items() if k != "entry"}
    starting = None
    for i in range(runs):
        for mode in ("fused", "ordinary") if i % 2 else ("ordinary", "fused"):
            events = []
            record = dict(pair=i + 1, variant=mode, completed=False, events=events)
            result.append(record)
            timer = monotonic()
            try:
                state = Control(call, scrub, events)
                state.look()
                before = signature(state, task)
                if starting is None:
                    starting = before
                if starting != before:
                    raise Blocked("start changed")
                state.reuse = mode == "fused"
                state.perform(task)
                if state.reuse:
                    state.look()
                if signature(state, task) != starting:
                    raise Blocked("restoration changed")
                record["completed"] = True
            except Blocked as exc:
                record["blocked"] = str(exc)
                return
            finally:
                record["wall_ms"] = round(1000 * (monotonic() - timer), 2)
                record["call_ms"] = round(sum(ev["elapsed_ms"] for ev in events), 2)


def route(state, task):
    labels = task["choices"]
    source = state.one({"row"}, labels[0])
    start = state.current(source)
    steps = [n for n in labels if n != start][: task["count"]]
    if len(set(steps)) != task["count"]:
        raise Blocked("distinct visit unavailable")
    for name in [*steps, start]:
        state.one({"row"}, name)
    return [*steps, start]


def walk(call, task, scrub, mode, events, prior):
    state = Control(call, scrub, events)
    state.look()
    goals = route(state, task)
    window = title(state.screen)
    if window is None or prior != goals:
        raise Blocked("new starting state")
    if mode == "plan":
        commands = ["select row " + quoted(name) for name in goals]
        report = state.do("plan", "--window", window, *commands)
        n = len(commands)
        if report.splitlines()[0] != f"# {n}/{n} steps verified · 0 already satisfied":
            raise Blocked("one or more rows not visited")
    else:
        for name in goals:
            target = state.one({"row"}, name)
            if target.selected:
                raise Blocked("no transition")
            report = state.do("act", "--window", window, "--full", "select " + target.ref)
            if not report.startswith("# 1/1 steps") or "# stopped at" in report:
                raise Blocked("ordinary action stopped")
            state.nodes = list(parse(report.split("# Previous views")[0]))
            if state.current(state.one({"row"}, name)) != name:
                raise Blocked("row not selected in ordinary receipt")
    state.look()
    if title(state.screen) != window or route(state, task) != goals:
        raise Blocked("initial category not restored")


def compare(call, task, scrub, results, goals):
    for i in range(6):
        for mode in ("plan", "ordinary") if i % 2 else ("ordinary", "plan"):
            events = []
            record = dict(pair=i + 1, variant=mode, completed=False, events=events)
            results.append(record)
            started = monotonic()
            try:
                walk(call, task, scrub, mode, events, goals)
                record["completed"] = True
            except Blocked as exc:
                record["blocked"] = str(exc)
                return
            finally:
                record["wall_ms"] = round(1000 * (monotonic() - started), 2)
