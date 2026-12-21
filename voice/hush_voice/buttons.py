"""Single named button requests. Never infer a second step or a result."""

import re

PRESS = re.compile(
    r"(?:(?:can|could|would) you )?(?:please )?(?:click|press|select) "
    r"(?P<label>[\w -]+?)(?:,? please)?[.?!]?", re.I,
)


def button_request(goal):
    parts = re.split(r"[, .!?:;]+actually[, .!?:;]+", goal.strip(), flags=re.I)
    if len(parts) > 2 or not PRESS.fullmatch(parts[0]):
        return None
    command = parts[-1]
    if len(parts) == 2:
        command = re.sub(r",? instead(?=[.!?]?$)", "", command, flags=re.I)
    match = PRESS.fullmatch(command)
    if not match or re.search(r"\b(and|or|then|instead|except|but|not)\b", match["label"], re.I):
        return None
    return match["label"].strip().casefold()


def resolve_button(request, outline):
    labels = re.findall(r'^\s*b\d+ button "([\w -]+)"\s*$', outline, re.M)
    matches = []
    for label in labels:
        name = label.casefold()
        if request in {name, f"the {name}", f"{name} button", f"the {name} button"}:
            matches.append(label)
    if len(matches) != 1:
        return None
    return f'click button "{matches[0]}"'
