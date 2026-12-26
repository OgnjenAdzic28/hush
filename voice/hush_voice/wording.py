"""Say what a step does. The Mac shows these words beside its approval button."""

import re

LOOKING = ("wait", "show", "select-text")
VERBS = {"click": "Click", "double": "Double-click", "right": "Right-click"}
TARGET = r'(?P<target>[a-z]\d+|[a-z]+(?:\[\d+\])?(?: "(?:[^"\\]|\\.)*")?)'
TEXT = r'(?:"(?P<quoted>[^"\\]*)"|(?P<bare>[^"\\\s]+))'


def named(target, outline):
    if re.fullmatch(r"[a-z]\d+", target):
        match = re.search(rf'^\s*{target} (\w+)(?: "((?:[^"\\]|\\.)*)")?', outline, re.M)
        if not match:
            return None
        role, name = match.groups()
    else:
        role, name = re.fullmatch(r'([a-z]+)(?:\[\d+\])?(?: "(.*)")?', target).groups()
    return f"“{name}”" if name else f"the {'text' if role == 'textarea' else role}"


def explain(step, outline="", previous=None):
    """Plain words when the whole step is understood, otherwise the step as written."""
    if match := re.fullmatch(rf"(click|double|right) {TARGET}", step):
        name = named(match["target"], outline)
        return f"{VERBS[match[1]]} {name}?" if name else step
    selected = re.fullmatch(rf"select-text {TARGET} {TEXT}", previous or "")
    selection = selected and (selected["quoted"] or selected["bare"])
    if match := re.fullmatch(r'type "([^"\\]*)"', step):
        # Typing goes to the current selection or insertion point.
        return f"Replace “{selection}” with “{match[1]}”?" if selection else f"Type “{match[1]}”?"
    if match := re.fullmatch(rf"(set|type|paste|pick) {TARGET} {TEXT}", step):
        name = named(match["target"], outline)
        text = match["quoted"] if match["quoted"] is not None else match["bare"]
        if not name:
            return step
        if match[1] == "paste":
            if selection and selected["target"] == match["target"]:
                return f"Replace “{selection}” with “{text}”?"
            return f"Insert “{text}” in {name}?"
        return {"set": f"Set {name} to “{text}”?", "type": f"Type “{text}” in {name}?",
                "pick": f"Choose “{text}” in {name}?"}[match[1]]
    if match := re.fullmatch(r"menu ([^\"]+)", step):
        return f"Choose {match[1]}?"
    return step


def problem(text):
    """The reason inside a Hush receipt, without step numbers or outline lines."""
    match = re.search(r"# stopped at step \d+ \(.*?\): (.+)", text)
    line = match[1] if match else next(
        (row for row in text.splitlines() if row.strip() and not row.startswith("#")), "")
    line = re.sub(r"^(?:not found|permission needed|unsupported|stale|failed): ", "", line.strip())
    return line[:1].upper() + line[1:200] if line else "The app didn’t accept that."
