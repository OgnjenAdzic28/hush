"""One change per pair. Only warm, reversible tasks with confirmed restoration qualify."""

from time import monotonic
from control import Control
from guest import Blocked
from reading import title, quoted, parse


def pairs(call, task, scrub, result, runs=6):
    task = {k: v for k, v in task.items() if k != "entry"}
    if task["kind"] not in {"filter", "visit", "choice"}:
        raise ValueError("can only repeat reversible operations")
    for i in range(runs):
        for mode in ("native", "ordinary") if i % 2 else ("ordinary", "native"):
            events = []
            record = dict(pair=i + 1, variant=mode, completed=False, events=events)
            result.append(record)

            def invoke(verb, *args, mode=mode):
                if mode == "native" and verb == "observe":
                    return call(verb, *args, "--native")
                return call(verb, *args)

            timer = monotonic()
            try:
                Control(invoke, scrub, events).execute(task)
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
