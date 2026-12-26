"""Run a spoken binary operation on the native keypad, then read the display."""

import re

from .permissions import unique_button
from .wording import problem, title

OPERATORS = {
    "plus": ("Add", "+"), "minus": ("Subtract", "−"),
    "times": ("Multiply", "×"), "multiplied by": ("Multiply", "×"),
    "divided by": ("Divide", "÷"),
}


def calculation(goal, apps):
    if "Calculator" not in apps:
        return None
    match = re.fullmatch(
        r"(?:in ?calculator,? (?:type|calculate|enter|what is)|calculate) "
        r"(\d{1,8}) (plus|minus|times|multiplied by|divided by) (\d{1,8})"
        r"(?:,? and (?:hit|press|click) equals)?[.?!]?", goal, re.I)
    if not match:
        return None
    a, op, b = match.groups()
    key, symbol = OPERATORS[op.lower()]
    return [*a, key, *b, "Equals"], f"{a} {symbol} {b}"


async def calculate(runner, job, operation):
    digits, expression = operation
    revision, session = job.revision, runner.session(job)
    app = "Calculator"
    async with runner.hold(job, app):
        before = await session.call("observe", app=app, full=True)
        if revision != job.revision:
            return "paused", ""
        if title(before) != app or " also has window " in before:
            return "paused", "Open one standard Calculator window."
        clear = "All Clear" if unique_button(before, "All Clear") else "Clear"
        keys = [clear, *digits]
        if not all(unique_button(before, label) for label in keys):
            return "paused", "Switch Calculator to its basic keypad."
        steps = [f'click button "{label}"' for label in keys]
        for step in steps:
            if revision != job.revision:
                return "stopped", "Calculation interrupted."
            receipt, _ = await runner.send(job, {"app": app}, [step], runner.deadline(), native=True)
            if not receipt or not receipt.startswith("# 1/1 steps") or "# stopped" in receipt:
                return "paused", problem(receipt or "Calculator is busy. Try again.")
            job.acted = True
            job.steps.append({"app": app, "step": step})
        after = await runner.read(session, app)
    for line in after.splitlines():
        match = re.fullmatch(r' *e\d+ text "([^"]+)"', line)
        if match and (result := re.fullmatch(re.escape(expression) + r" ([−-]?\d+(?:\.\d+)?)",
                                             match[1].replace(",", ""))):
            answer = f"{expression} = {result[1]}"
            job.proof = {"app": app, "done": answer, "evidence": match[1]}
            return "done", answer
    return "paused", "Check Calculator. I couldn’t verify the result."
