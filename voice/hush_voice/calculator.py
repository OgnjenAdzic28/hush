"""Run a spoken binary operation on the native keypad, then read the display."""

import re

from .permissions import unique_button
from .wording import problem, title

OPERATORS = {
    "plus": ("Add", "+"), "minus": ("Subtract", "−"),
    "times": ("Multiply", "×"), "multiplied by": ("Multiply", "×"),
    "divided by": ("Divide", "÷"),
}


def calculation(goal, apps, opening=None):
    if "Calculator" not in apps:
        return None
    if opening:
        if opening.app != "Calculator":
            return None
        goal = "calculate " + opening.rest
    words = re.sub(r"^(?:in ?calculator,? |calculate )", "", goal, flags=re.I)
    if words == goal:
        return None
    words = re.sub(r"^(?:type(?: in)?|calculate|enter|what is|work out) ", "", words, flags=re.I)
    words = re.sub(r"(?:,? and (?:hit|press|click) equals| for me)?[.?!]?$", "", words, flags=re.I)
    words = re.sub(r"(?<![\d,])\d{1,3}(?:,\d{3})+(?![\d,])", lambda m: m[0].replace(",", ""), words)
    match = re.fullmatch(
        r"(\d{1,8}) (plus|minus|times|multiplied by|divided by) (\d{1,8})", words, re.I)
    if match:
        a, op, b = match.groups()
    elif division := re.fullmatch(
        r"(?:divide (\d{1,8}) by |(\d{1,8}),? (?:and )?(?:then )?divide (?:it |that )?by )(\d{1,8})",
        words, re.I,
    ):
        a, op, b = division[1] or division[2], "divided by", division[3]
    elif split := re.fullmatch(
        r"split (?:the )?\$?(\d{1,8})(?: dollars)? "
        r"(?:(?:(?:for|from) (?:the )?[a-z -]{1,32} )?(?:between|among) (?:the )?)?"
        r"(\d{1,4}|two|three|four|five|six|seven|eight|nine|ten) (?:ways|of us|people)",
        words, re.I,
    ):
        count = split[2].lower()
        names = "zero one two three four five six seven eight nine ten".split()
        a, op, b = split[1], "divided by", count if count.isdecimal() else str(names.index(count))
    else:
        return None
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
