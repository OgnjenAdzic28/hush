"""Review by default. Only the user's own words can authorize a sensitive click."""

import re

from .edits import elements
from .launch import launch
from .wording import title


def scoped(goal, apps):
    """An app the speaker named, or the only allowed app."""
    for app in apps:
        name = re.escape(app)
        if app == "TextEdit":
            name = "text ?edit"
        if match := re.fullmatch(rf"(?:in |using ){name},? (.+)", goal, re.I):
            return app, match[1]
    return (apps[0], goal) if len(apps) == 1 else (None, goal)


def explicit(goal, apps):
    app, words = scoped(goal, apps)
    if not app:
        return None
    match = re.fullmatch(
        r"(?:please )?(send|publish|post|delete) (?:this|the selected) "
        r"(draft|message|email|file|note|post)(?: named ([\w -]+(?:\.[\w-]+)*))?[.!]?", words, re.I)
    if not match:
        return None
    verb, kind, name = match.groups()
    return app, verb.capitalize(), kind.lower(), name, "the selected" in words.lower()


def unique_button(outline, label):
    refs = re.findall(rf'^ *(b\d+) button "{re.escape(label)}" *$', outline, re.M)
    return refs[0] if len(refs) == 1 else None


def authorized_click(request, outline):
    """Require one visible object and its exact native button. Never trust a planner ref."""
    app, verb, kind, name, selection = request
    window = title(outline)
    if (not window or not outline.startswith(f'# {app} · window "') or
            " also has window " in outline or " dialog " in outline):
        return None
    selected = re.findall(r'^ *[a-z]\d+ (?:row|item|cell) "([^"\\]+)" \[selected\] *$',
                          outline, re.M)
    if outline.count("[selected") != len(selected):
        return None
    if selection:
        if verb != "Delete" or len(selected) != 1 or not name or selected != [name]:
            return None
    elif selected or kind in ("file", "note"):
        return None
    elif name:
        if name != window:
            return None
    elif not re.fullmatch(r"(?:New )?(?:Draft|Message|Email|Post)(?: [–-] .+)?", window, re.I):
        return None
    if unique_button(outline, verb):
        return f'click button "{verb}"'
    return None


def routine(goal, apps, app, step, outline):
    """Recognize a small grammar of low-impact steps, not a list of risky words."""
    if re.fullmatch(r"scroll (?:[a-z]\d+ )?(?:up|down|left|right)(?: [1-9]\d?)?", step):
        return True
    if not title(outline) or " also has window " in outline or " sheet " in outline:
        return False
    if step.startswith("click "):
        for label in ("Back", "Next Page", "Previous Page",
                      "Zoom In", "Zoom Out", "Show Sidebar", "Hide Sidebar", "New Note",
                      "New Message", "Compose", "Search"):
            ref = unique_button(outline, label)
            if ref and step in (f"click {ref}", f'click button "{label}"'):
                return True
    opening = launch(goal, apps)
    target, words = (opening.app, opening.rest) if opening else scoped(goal, apps)
    if target != app or not re.match(r"(?:please )?(?:type|draft|write|compose|create|add|insert|paste)\b",
                                     words, re.I):
        return False
    if app not in {"TextEdit", "Notes", "Mail", "Pages"}:
        return False
    if step in ("menu File > New", "menu File > New Note", "menu File > New Message"):
        return True
    areas = [m for m in elements(outline) if m["role"] == "textarea"]
    if len(areas) != 1 or areas[0]["value"] or areas[0]["clipped"]:
        return False
    area = areas[0]
    if area["name"] and area["name"].lower() not in {"body", "message", "message body", "text"}:
        return False
    dest = rf'(?:{area["ref"]}|textarea(?:\[1\])?)'
    if re.fullmatch(rf"(?:focus|click) {dest}", step):
        return True
    if app == "TextEdit" and f'focus {area["ref"]}\n' in outline and re.fullmatch(r'type "[^"\\]+"', step):
        return True
    return bool(re.fullmatch(rf'(?:type|paste|set) {dest} "[^"\\]+"', step))
