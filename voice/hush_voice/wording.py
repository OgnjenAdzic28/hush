"""Say what a step does. The Mac shows these words beside its approval button."""

import re

VERBS = {"click": "Click", "double": "Double-click", "right": "Right-click"}
TARGET = r'(?P<target>[a-z]\d+|[a-z]+(?:\[\d+\])?(?: "(?:[^"\\]|\\.)*")?)'
TEXT = r'(?:"(?P<quoted>(?:[^"\\]|\\.)*)"|(?P<bare>[^"\\\s]+))'
# Typing and pasting go over whatever is selected, which Voice may not know.
OVER = ", over any selected text?"


def title(outline):
    """The window an outline came from."""
    match = re.search(r'^# .* · window "(.*)" \d+x\d+', outline, re.M)
    return match[1] if match else ""


def text_of(match):
    escapes = {"n": "\n", '"': '"', "\\": "\\"}
    return match["bare"] or re.sub(
        r"\\(.)", lambda m: escapes.get(m[1], m[0]), match["quoted"])


def named(target, outline):
    if re.fullmatch(r"[a-z]\d+", target):
        rows = re.findall(r'^\s*([a-z]\d+) (\w+)(?: "((?:[^"\\]|\\.)*)")?', outline, re.M)
        found = [row[1:] for row in rows if row[0] == target]
        if not found:
            return None
        role, name = found[0]
        # Another element reads the same, so add which one this is.
        which = target if sum(row[1:] == found[0] for row in rows) > 1 else ""
    else:
        role, which, name = re.fullmatch(r'([a-z]+)(?:\[(\d+)\])?(?: "(.*)")?', target).groups()
    words = f"“{name}”" if name else f"the {'text' if role == 'textarea' else role}"
    return f"{words} ({which})" if which else words


def replaced(step, previous):
    """The text this step replaces, when the step before it selected that text."""
    chosen = re.fullmatch(rf"select-text {TARGET} {TEXT}", previous or "")
    if not chosen:
        return None
    paste = re.fullmatch(rf"paste {TARGET} {TEXT}", step)
    here = paste and paste["target"] == chosen["target"]
    return text_of(chosen) if here or re.fullmatch(r'type "(?:[^"\\]|\\.)*"', step) else None


def explain(step, outline="", previous=None):
    """Plain words when the whole step is understood, otherwise the step as written."""
    if match := re.fullmatch(rf"(click|double|right) {TARGET}", step):
        name = named(match["target"], outline)
        return f"{VERBS[match[1]]} {name}?" if name else step
    old = replaced(step, previous)
    if match := re.fullmatch(r'type "(?P<quoted>(?:[^"\\]|\\.)*)"(?P<bare>)', step):
        return f"Replace “{old}” with “{text_of(match)}”?" if old else (
            f"Type “{text_of(match)}” at the cursor{OVER}")
    if match := re.fullmatch(rf"(select-text|set|type|paste|pick) {TARGET} {TEXT}", step):
        name, text = named(match["target"], outline), text_of(match)
        if not name:
            return step
        if old:
            return f"Replace “{old}” with “{text}” in {name}?"
        return {"select-text": f"Select “{text}” in {name}?", "set": f"Set {name} to “{text}”?",
                "type": f"Type “{text}” in {name}{OVER}", "paste": f"Insert “{text}” in {name}{OVER}",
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
