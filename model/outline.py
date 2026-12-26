"""Propose a single step using a full Hush outline supplied on standard input."""

import json
import re
import sys
from dataclasses import asdict

from suggest import Suggestion, suggest
from windows import Control

# The printed roles in hush-core/src/model.rs. Only named controls can be
# targets. A password field must never turn into an ordinary text input.
ROLES = {
    "field": "field",
    "textarea": "field",
    "search": "field",
    "button": "button",
    "menubutton": "button",
    "tab": "button",
    "menuitem": "button",
    "link": "link",
    "row": "row",
    "checkbox": "checkbox",
    "switch": "checkbox",
    "popup": "popup",
    "combo": "popup",
    "scroll": "area",
}
# Unsupported controls can still make a name ambiguous. Keep them as
# unavailable matches in the selector, even if the app reports them enabled.
UNAVAILABLE = {
    "password": "field",
    "radio": "checkbox",
    "disclosure": "button",
    "slider": "field",
    "stepper": "field",
    "cell": "row",
    "column": "row",
}
MODALS = {"dialog", "sheet", "popover"}
COMMANDS = "# Available commands (menu A > B)"

# The renderer escapes quotes and newlines, but leaves other backslashes
# alone. Never interpret a label as a JSON string or a shell command.
QUOTED = r'"(?:[^"\\]|\\["n])*"'
HEADER = re.compile(rf"# (.+) · window ({QUOTED}) \d+x\d+(?: · focus [a-z]\d+)?")
ROW = re.compile(
    rf"( *)([a-z][1-9][0-9]*) ([a-z]+)(?: ({QUOTED}))?"
    rf"(?: = (?:{QUOTED}|on|off|mixed|••••|-?\d+(?:\.\d+)?%?)(?: \(\d+ chars\))?)?"
    r"(?: \[([a-z, ]+)\])?(?: @-?\d+,-?\d+)?"
)
STATES = {"disabled", "selected", "expanded", "busy", "collapsed"}


def body(lines: list[str]) -> list[str]:
    """Accept only the informational prefixes emitted by observe_mode."""
    # At most a launch, window selection and sibling list, in that order.
    for i, line in enumerate(lines[:4]):
        header = HEADER.fullmatch(line)
        if not header:
            continue
        app, title = header.groups()
        notes = lines[:i]
        if notes and notes[0] == f"# started {app} in the background":
            notes.pop(0)
        if notes and notes[0].startswith("# staying in window "):
            prefix = f"# staying in window {title}; {app}'s front window is now "
            if not re.fullmatch(
                re.escape(prefix) + QUOTED + r" \(name it with window to work there\)",
                notes.pop(0),
            ):
                return []
        if notes:
            siblings = re.escape(f"# {app} also has window ")
            if len(notes) != 1 or not re.fullmatch(
                siblings + rf"{QUOTED}(?:, {QUOTED})* open \(name one with window\)",
                notes[0],
            ):
                return []
        return lines[i:]
    return []


def title(text: str) -> str | None:
    """A full title for matching across views, subject to Hush's 60 character limit."""
    lines = body(text.splitlines())
    if not lines or not (header := HEADER.fullmatch(lines[0])):
        return None
    name = header[2][1:-1].replace(r"\"", '"')
    if not name.strip() or len(name) > 60 or r"\n" in name:
        return None
    return name


def window(text: str) -> tuple[Control, ...]:
    """Read one complete outline. A delta or an elision can hide a duplicate."""
    lines = body(text.splitlines())
    if not lines:
        return ()
    start = 2 if len(lines) > 1 and lines[1].startswith("# menus: ") else 1
    if COMMANDS in lines:
        end = lines.index(COMMANDS)
        # The menu catalogue has no actionable refs. It must be the last
        # section so we never silently cut another window out of the input.
        tail = lines[end + 1 :]
        if not tail or not all(
            re.fullmatch(r"[^# +\-~][^:]*: .+", row) for row in tail
        ):
            return ()
        lines = lines[:end]

    refs = set()
    controls = []
    blocked = []
    modal = None
    outside = False
    previous = 0
    for i, line in enumerate(lines[start:]):
        match = ROW.fullmatch(line)
        if not match:
            return ()
        indent, ref, kind, quoted, flags = match.groups()
        depth = len(indent)
        if (
            ref in refs
            or depth % 2
            or depth > previous + 2
            or len(ref) > 11
            or int(ref[1:]) > 0xFFFF_FFFF
        ):
            return ()
        refs.add(ref)
        previous = depth
        if i == 0:
            if depth or kind not in MODALS | {"window"}:
                return ()
        elif not depth or kind == "window":
            return ()

        # Only the innermost modal can receive a request. Two sibling
        # dialogs don't tell us which one is current.
        if kind in MODALS:
            if outside or (modal is not None and depth <= modal):
                return ()
            modal = depth
            controls.clear()
        elif modal is not None and depth <= modal:
            outside = True

        states = set(flags.split(", ")) if flags else set()
        if not states <= STATES:
            return ()
        while blocked and blocked[-1] >= depth:
            blocked.pop()
        if states & {"disabled", "busy"}:
            blocked.append(depth)
        role = ROLES.get(kind) or UNAVAILABLE.get(kind)
        if outside or not quoted or not role:
            continue
        name = quoted[1:-1].replace(r"\"", '"')
        # A printed newline and the literal sequence backslash+n are
        # indistinguishable. The default label limit is 80 characters.
        if r"\n" in name or (len(name) > 80 and name.endswith("…")):
            return ()
        controls.append(Control(ref, role, name, not blocked and kind in ROLES))
    return tuple(controls)


def propose(request: str, text: str) -> Suggestion | None:
    return suggest(request, window(text))


if __name__ == "__main__":
    proposal = propose(sys.argv[1], sys.stdin.read()) if len(sys.argv) == 2 else None
    print(json.dumps(asdict(proposal) if proposal else None))
