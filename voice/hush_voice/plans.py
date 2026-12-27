"""A plan saves planner turns. Voice keeps control of each individual dispatch."""

from dataclasses import dataclass, field
import re

from .direct import named_field
from .edits import WITHDRAWN, clipped, edit_request, find, fits, key
from .liveplan import actionable
from .permissions import scoped
from .wording import title

INSTRUCTIONS = r"""
After a read, group up to eight predictable named actions in one window.
Example: {"app":"Editor","window":"Draft","plan":["select tab \"Details\"","set field \"Name\" \"Ada\""]}
Use exact labels with select tab|radio|row, set field, set checkbox|switch "Label" on|off,
or click button "Label" expect window "New title". No refs or confirmation in a plan.
Voice verifies each step and may ask for review. Check the latest outline for the
whole goal before returning done. Use a single step when the next choice needs judgment.
"""
LABEL = r'[\w][\w .&()/+-]{0,79}'
STEP = re.compile(
    rf'(?:select (?:tab|radio|row) "{LABEL}"|set (?:checkbox|switch) "{LABEL}" (?:on|off)|'
    rf'set field "{LABEL}" "[^"\\]{{1,120}}"|click button "{LABEL}" expect window "{LABEL}")'
)
VIEW = re.compile(
    rf'(?:please )?(?:select|show|switch to|go to) (?:the )?({LABEL}?)(?: tab| view)?', re.I)
ROW = re.compile(rf'^( *)([a-z]\d+) (tab|radio) "({LABEL})"(.*)$')


@dataclass
class Plan:
    app: str
    window: str
    steps: list[str]
    spoken: bool = False
    completed: list[str] = field(default_factory=list)
    assignments: list[str] = field(default_factory=list)


def matches(screen, app, window):
    return (app.isprintable() and 0 < len(window) <= 60 and window.isprintable()
            and '"' not in window and '\\' not in window and title(screen) == window
            and screen.startswith(f'# {app} · window "{window}" ')
            and " also has window " not in screen)


def proposal(job, apps, data):
    """Never accept an approval flag, a new window or a second command from a planner."""
    if set(data) != {"app", "window", "plan"}:
        raise ValueError("Expected only app, window and plan")
    app, window, steps = data["app"], data["window"], data["plan"]
    target, screen = job.seen
    if (job.previous_question or job.provisional or job.workflow or job.live
            or job.revision or job.pending or job.approved
            or app not in apps or not isinstance(window, str) or not target
            or target.get("app") != app or not matches(screen, app, window)
            or not isinstance(steps, list) or not 1 <= len(steps) <= 8
            or not all(isinstance(s, str) and s.isprintable() and STEP.fullmatch(s) for s in steps)):
        raise ValueError("Expected a short plan for the window just read")
    return Plan(app, window, list(steps))


def views(screen):
    """Tabs and toolbar view selectors only. A radio in a form may change a setting."""
    toolbar, groups = None, {}
    for i, line in enumerate(screen.splitlines()):
        depth = len(line) - len(line.lstrip())
        if toolbar is not None and depth <= toolbar[0]:
            toolbar = None
        if re.fullmatch(r' *[a-z]\d+ toolbar(?: "[^"]*")?', line):
            toolbar = depth, i
        if not (row := ROW.fullmatch(line)):
            continue
        _, _, role, name, state = row.groups()
        if role == "radio":
            if toolbar and state in (" = on", " = off"):
                groups.setdefault((toolbar, depth), []).append((name, state == " = on"))
        elif re.fullmatch(r'(?: = "[01]")?(?: \[selected\])?', state):
            yield role, name
    for options in groups.values():
        if len(options) >= 2 and sum(selected for _, selected in options) == 1:
            for name, _ in options:
                yield "radio", name


def view_step(match, screen):
    # Speech can split a compound label into two words. Ignore word spacing
    # only while matching a complete view name. Competing spellings must abstain.
    label = match[1].casefold().replace(" ", "")
    names = [(r, n) for r, n in views(screen) if n.casefold().replace(" ", "") == label]
    if len(names) == 1:
        role, name = names[0]
        if actionable(name):
            return f'select {role} "{name}"'


def field_step(edit, screen, window):
    found = find(edit, screen)
    if len(found) == 1 and fits(edit, found[0]) and named_field(found[0], edit, window):
        target = found[0]
        if (not clipped(screen) and target.value.isprintable() and len(target.value) <= 120
                and '"' not in target.value and '\\' not in target.value):
            return f'{target.steps[0]} from "{target.value}"'


BOUNDARY = re.compile(r"[,.]? (?:and )?then ", re.I)
CANCEL = re.compile(r"\b(?:actually|no|sorry)[, ]+(?:stop|cancel|wait|hold on)[.!?]*$", re.I)


def withdrawn(goal, apps):
    """An explicit withdrawal applies before the planner gets a chance to act."""
    _, words = scoped(goal, apps)
    first, *rest = BOUNDARY.split(words, maxsplit=1)
    return bool(rest and (VIEW.fullmatch(first) or edit_request(first))
                and (WITHDRAWN.search(words) or CANCEL.search(words)))


async def spoken_plan(runner, job):
    """A literal list in a finished utterance. Either bind every clause or do nothing."""
    app, words = scoped(job.goal, runner.apps)
    if not app or not words.isprintable():
        return None
    parts = BOUNDARY.split(words.rstrip(" .!?"))
    # Require an explicit view noun for a single command. An unqualified
    # "show ... " can be a request for information or a different operation.
    if len(parts) == 1 and (not VIEW.fullmatch(parts[0])
                            or not parts[0].casefold().endswith((" tab", " view"))):
        return None
    if len(parts) > 8:
        return None
    nav = [VIEW.fullmatch(p) for p in parts]
    edits = [edit_request(p) for p in parts]
    if not (all(nav) or (all(edits) and actionable(words))):
        return None
    revision = job.revision
    async with runner.hold(job, app):
        screen = await runner.session(job).call("observe", app=app, native=True, full=True)
    window = title(screen)
    if revision != job.revision or not matches(screen, app, window):
        return None
    if all(nav):
        steps = [view_step(m, screen) for m in nav]
    else:
        if len({key(e.label) for e in edits}) != len(parts):
            return None
        steps = [field_step(e, screen, window) for e in edits]
    if not all(steps):
        return None
    job.seen = {"app": app, "window": window}, screen
    return Plan(app, window, steps, spoken=True)


def evidence(step, screen):
    if step.startswith("click "):
        window = step.split(' expect window "')[1][:-1]
        return f'window "{window}"' if title(screen) == window else None
    if step.startswith("select "):
        named = step.removeprefix("select ")
        if named.startswith("row "):
            tail = r' \[selected(?:, (?:expanded|collapsed))?\]'
        else:
            tail = r' = on' if named.startswith("radio ") else r'(?: = "1")? \[selected\]'
        lines = re.findall(rf'^ *[a-z]\d+ ({re.escape(named)}{tail}) *$', screen, re.M)
    else:
        named, value = step.removeprefix("set ").split('" ', 1)
        if value.startswith('"'):
            value = value.split('" from "', 1)[0].removesuffix('"') + '"'
        expected = f'{named}" = {value}'
        lines = re.findall(rf'^ *[a-z]\d+ ({re.escape(expected)}) *$', screen, re.M)
    return lines[0] if len(lines) == 1 else None


async def advance(runner, job):
    plan = job.checked
    revision = job.revision
    app, window, step = plan.app, plan.window, plan.steps[0]
    target = {"app": app, "window": window}
    async with runner.hold(job, app):
        session = runner.session(job)
        if plan.spoken and step.startswith("select "):
            if step not in {f'select {r} "{n}"' for r, n in views(job.seen[1])}:
                raise ValueError("The next view is no longer available.")
        if plan.spoken and step.startswith("set "):
            if not all(evidence(s, job.seen[1]) for s in plan.assignments):
                raise ValueError("An earlier edit changed. Check the window.")
        if not plan.spoken:
            # A planner can suggest several actions, never approve them. Only
            # the current action appears on the approval card.
            screen = await session.call("observe", **target, full=True, native=True)
            if not matches(screen, app, window) or not all(evidence(s, screen) for s in plan.assignments):
                raise ValueError("The plan window or an earlier setting changed. Check the target.")
            if revision != job.revision:
                return "stopped", ""
            if not job.approved or job.seen != (target, screen):
                job.seen = target, screen
                job.pending = {**target, "step": step}
                job.card = window, f"In {window}, {step}?"
                job.approved = False
                return "review", job.card[1]
        if revision != job.revision or job.checked is not plan:
            return "stopped", ""
        job.pending, job.approved = None, False
        job.dispatching = True
        try:
            receipt = await session.call("plan", **target, steps=[step])
        finally:
            job.dispatching = False
    header, _, screen = receipt.partition("\n")
    if (not re.fullmatch(r"# 1/1 steps verified · [01] already satisfied", header)
            or "# stopped at" in receipt):
        raise ValueError("Missing checked result. Read the window before trying again.")
    if step.startswith("click "):
        plan.window = step.split(' expect window "')[1][:-1]
    elif step.startswith("select ") and all(s.startswith("select ") for s in plan.steps):
        # A checked view selection can rename the same window. Hush pins the
        # actual window and verifies the selection before returning its title.
        plan.window = title(screen)
    proof = evidence(step, screen)
    if not matches(screen, app, plan.window) or not proof:
        raise ValueError("The action may have run, but Voice could not verify it.")
    if "0 already satisfied" in header:
        job.acted = True
        job.steps.append({**target, "step": step, "checked": True})
    job.seen = {"app": app, "window": plan.window}, screen
    job.history.append({**job.seen[0], "step": step, "outline": screen[:9000]})
    if revision != job.revision or job.checked is not plan:
        return "stopped", ""
    job.refresh = False
    if step.startswith("set "):
        plan.assignments.append(step)
    if not all(evidence(s, screen) for s in plan.assignments):
        raise ValueError("An earlier setting changed. Check the window.")
    plan.completed.append(proof)
    plan.steps.pop(0)
    if plan.steps:
        return "working", f"Verified {len(plan.completed)} steps in {app}."
    job.checked = None
    if not plan.spoken:
        # The requested outcome can mean more than the steps a planner chose.
        return "working", f"Checking the result in {app}."
    result = f"Verified {len(plan.completed)} steps in {app}."
    job.proof = {**job.seen[0], "done": result, "evidence": proof}
    return "done", result
