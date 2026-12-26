"""Spoken edits Hush resolves itself: "set the capacity to 30".

The words must name one visible value and give the new one in full. No model
chooses the target or the value, so app text cannot change what gets written.
Anything less exact returns nothing, and a planner's proposal needs review.
"""

import re
from dataclasses import dataclass

REQUEST = re.compile(
    r"(?:(?:can|could|would) you )?(?:please )?(?:set|change|update) (?:(?:the|my|our) )?"
    r"(?P<label>[^\W_][\w '/&-]{0,60}?)(?: from (?P<old>.{1,60}?))? to (?P<value>.{1,120}?)"
    r"(?:,? (?:instead|please|now))*[.!?]?", re.I,
)
# A single word like "stop" can be part of "Bus stop". Only treat it
# as a cancellation after a spoken break or a standalone number.
WITHDRAWN = re.compile(
    r"(?<=\S)(?:[,.] +(?:stop|wait|cancel|hold on|don['’]?t|do not)|"
    r"[,. ]+(?:never ?mind|scratch that|undo that|no[,. ]+wait|"
    r"(?:cancel|stop|don['’]?t|do not) (?:do )?(?:it|that|this)))[.!?]*$", re.I,
)
REVISION = re.compile(
    r"^[+-]?[0-9][0-9.,]*%?[.,]? +(?:sorry|actually|no|wait|not|cancel|stop|hold on|"
    r"don['’]?t|do not|I mean|I meant|make that)\b|(?<=\S), +sorry, ", re.I,
)
DECIMAL = r"(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,8})?"
REPLACEMENT = re.compile(
    rf"{DECIMAL}[.,]? +(?:(?:no|sorry|actually)(?:[.,]? +(?:I mean|I meant|make that))?"
    rf"|I mean|I meant|make that)[.,]? +({DECIMAL})", re.I,
)
# A second clause, a condition or a character Hush's step syntax would interpret.
COMPOUND = re.compile(r'\b(?:and|then|or|but|if|unless|except|actually|to|from)\b|[;,=\\"“”{}]', re.I)
# "The same as last week" describes a value instead of giving it.
INDIRECT = re.compile(
    r"(?:the|an? .+|my|our|your|his|her|their|its?|that|this|these|those|same|one|some\w*|any\w*|what\w*|"
    r"which\w*|who\w*|no(?:ne|thing)|empty|blank|be|double|half|twice|more|less)\b", re.I,
)
SENSITIVE = re.compile(
    r"\b(?:pass(?:word|code|phrase|key)|pin|secret|token|key|card|cvv|cvc|iban|account|routing|"
    r"payment|payee|recipient|ssn|social security)\b", re.I,
)
ELEMENT = re.compile(
    r'\s*(?P<ref>[a-z]\d+) (?P<role>field|textarea)(?: "(?P<name>(?:[^"\\]|\\.)*)")?'
    r'(?: = "(?P<value>(?:[^"\\]|\\.)*)")?(?P<clipped> \(\d+ chars\))?(?P<states> \[.*\])?\s*'
)
CELL = re.compile(r"([A-Z]{1,3})([1-9]\d*)")


@dataclass(frozen=True)
class Edit:
    label: str
    value: str
    old: str | None = None


@dataclass(frozen=True)
class Target:
    """One visible value, the label beside it, and the steps that replace it."""

    label: str
    value: str
    steps: tuple[str, ...] = ()


def number(text):
    clean = re.sub(r"[\s,$€£%]", "", text)
    return float(clean) if re.fullmatch(r"-?\d+(?:\.\d+)?", clean) else None


def same(a, b):
    x, y = number(a), number(b)
    return x == y if x is not None and y is not None else a.strip() == b.strip()


def key(label):
    return " ".join(label.casefold().split()).rstrip(" :")


def edit_request(goal):
    # A correction replaces the request only when it is complete by itself.
    text = goal.rsplit("\nCorrection: ", 1)[-1].strip(" .,")
    match = REQUEST.fullmatch(text)
    if not match:
        return None
    label = re.sub(r" (?:field|cell|box|line|value)$", "", match["label"].strip(), flags=re.I)
    value, old = match["value"].strip(" ."), match["old"]
    if (not value or not value.isprintable() or COMPOUND.search(value) or INDIRECT.match(value)
            or WITHDRAWN.search(value) or REVISION.search(value)
            or re.search(r"(?<=\S) +(?:sorry|I mean|I meant|make that)\b", value, re.I)
            or COMPOUND.search(label) or SENSITIVE.search(label)):
        return None
    return Edit(label, value, old)


def spoken_edit(text):
    """Only a finished utterance can replace one literal number with another."""
    words = text.strip(" .,")
    request = REQUEST.fullmatch(words)
    if not request:
        return text
    value = request["value"].strip()
    if not (WITHDRAWN.search(value) or REVISION.search(value)):
        return text
    if replacement := REPLACEMENT.fullmatch(value):
        # Preserve the label and the original 'from' precondition.
        corrected = words[:request.start("value")] + replacement[1]
        if edit_request(corrected):
            return corrected
    raise ValueError("Repeat the full edit with just the final value.")


def next_column(column):
    index = 0
    for letter in column:
        index = index * 26 + ord(letter) - 64
    index, name = index + 1, ""
    while index:
        index, rest = divmod(index - 1, 26)
        name = chr(65 + rest) + name
    return name


def elements(outline):
    for line in outline.splitlines():
        if (match := ELEMENT.fullmatch(line)) and "disabled" not in (match["states"] or ""):
            yield match


def cells(outline):
    return {m["name"]: m["value"] or "" for m in elements(outline)
            if m["role"] == "field" and m["name"] and CELL.fullmatch(m["name"])}


def grid_values(outline):
    """Numbers with a text label directly to the left, as in a small worksheet."""
    grid = cells(outline)
    for address, label in grid.items():
        column, row = CELL.fullmatch(address).groups()
        beside = f"{next_column(column)}{row}"
        # A number below the label makes it a column heading, so the cell
        # beside it belongs to something else.
        if (label and number(label) is None and number(grid.get(beside, "")) is not None
                and number(grid.get(f"{column}{int(row) + 1}", "")) is None):
            yield label, beside, grid[beside]


def clipped(outline):
    """Text areas whose outline line shows only the beginning."""
    return [m["ref"] for m in elements(outline) if m["role"] == "textarea" and m["clipped"]]


def find(edit, outline):
    """Every value the label could mean. The caller must insist on exactly one."""
    label, found = key(edit.label), []
    for name, address, value in grid_values(outline):
        if key(name) == label:
            found.append(Target(name.rstrip(" :"), value, (f'set field "{address}" "{edit.value}"',)))
    for m in elements(outline):
        name, value = m["name"] or "", m["value"] or ""
        if name and key(name) == label:
            # One that can't be changed safely still makes the label ambiguous.
            clear = not m["clipped"] and "\\" not in name
            found.append(Target(name.rstrip(" :"), value,
                                (f'set {m["role"]} "{name}" "{edit.value}"',) if clear else ()))
        if m["role"] != "textarea" or m["clipped"]:
            continue
        for line in value.split("\\n"):
            shown, colon, old = line.partition(":")
            old = old.strip()
            if not colon or key(shown) != label or not old or re.search(r'[\\"]', line):
                continue
            # Select the shortest passage that occurs once.
            if value.count(old) == 1:
                passage, text = old, edit.value
            else:
                passage, text = line, line[:line.rindex(old)] + edit.value
            steps = ()
            if value.count(passage) == 1:
                steps = (f'select-text {m["ref"]} "{passage}"', f'paste {m["ref"]} "{text}"')
            found.append(Target(shown.strip(), old, steps))
    return found


def fits(edit, target):
    """The new value has the same kind as the old one, and the old one was as described."""
    if edit.old and not same(edit.old, target.value):
        return False
    if not target.steps:
        return False
    # An empty form field has no kind yet.
    return target.value == "" or (number(target.value) is None) == (number(edit.value) is None)


def result(edit, target, before, after):
    """What a person would want to hear: the new value, and what it changed."""
    lines = [f"{target.label} is now {target.value}."]
    old = {name: value for name, _, value in grid_values(before)}
    for name, _, value in grid_values(after):
        if name.rstrip(" :") != target.label and name in old and not same(old[name], value):
            lines.append(f"{name}: {value}")
    return "\n".join(lines[:3])
