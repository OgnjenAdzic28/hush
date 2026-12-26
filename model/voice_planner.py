#!/usr/bin/env python3
"""Offer a narrow, local proposal to Hush Voice. Voice owns access and consent."""

import json
import re
import sys

from outline import HEADER, title, window
from suggest import suggest

# A click receipt cannot tell us whether the view changed. Require a
# matching, directional reading in the same window before reporting success.
NAVIGATION = {
    "zoom in": ("Zoom In", "Zoom", 1),
    "zoom out": ("Zoom Out", "Zoom", -1),
    "next page": ("Next Page", "Page", 1),
    "previous page": ("Previous Page", "Page", -1),
}
REQUEST = re.compile(
    r"(?:please )?(?:(?:click|press) (?:the )?)?"
    r"(zoom in|zoom out|next page|previous page)(?: button)?[.!]?", re.I | re.ASCII
)
READING = re.compile(r' *t[0-9]+ (field "(Zoom|Page)" = "([0-9]{1,6})(%?)")')


def resolve(screen, app, button, field):
    lines = screen.splitlines()
    if not lines or len(screen) >= 9000:
        return None
    header = HEADER.fullmatch(lines[0])
    if (not header or header[1] != app or not title(screen)
            or re.search(r"^ *\w+ (?:sheet|dialog|popover) ", screen, re.M)):
        return None
    action = suggest(f'Click "{button}"', window(screen))
    if not action or action.operation != "CLICK":
        return None
    if not any(line.strip() == f'{action.ref} button "{button}"' for line in lines):
        return None
    readings = [m for line in lines if (m := READING.fullmatch(line)) and m[2] == field]
    if len(readings) != 1 or screen.count(f'field "{field}"') != 1:
        return None
    value = readings[0]
    return action.ref, title(screen), int(value[3]), value[4], value[1]


def proposal(goal, apps, recent, *, listening=False):
    """Only an independent view change can be proposed during speech."""
    if len(apps) != 1 or not goal.isprintable():
        return None
    if listening:
        # A qualifier can still change the first clause. Wait for the
        # speaker to have moved on to another task.
        parts = re.split(r",? and also(?: |$)", goal, maxsplit=1, flags=re.I)
        if (len(parts) != 2 or (parts[1] and not re.match(r"(?:set|change|update)\b", parts[1], re.I))
                or re.search(r"\b(?:no|not|sorry|cancel|wait|stop|actually|if|unless|never)\b", goal, re.I)):
            return None
        goal = parts[0]
    match = REQUEST.fullmatch(goal.strip())
    if not match:
        return None
    button, field, direction = NAVIGATION[match[1].lower()]
    app = apps[0]
    if not recent:
        return {"app": app, "read": True}
    if any(item.get("app") != app for item in recent) or len(recent) > 2:
        return None
    current = resolve(recent[-1].get("outline", ""), app, button, field)
    if not current:
        return None
    if len(recent) == 1 and recent[0].get("step") is None:
        return {"app": app, "step": f'click button "{button}"'}
    if listening or len(recent) != 2 or recent[0].get("step") is not None:
        return None
    previous = resolve(recent[0].get("outline", ""), app, button, field)
    if (not previous or previous[1] != current[1] or previous[3] != current[3]
            or recent[1].get("step") not in (f"click {previous[0]}", f'click button "{button}"')):
        return None
    distance = direction * (current[2] - previous[2])
    if distance <= 0 or (field == "Page" and (distance != 1 or current[3])):
        return None
    return {"app": app, "window": current[1], "done": f"{field} is now {current[2]}{current[3]}.",
            "evidence": current[4]}


def local_first(fallback=None):
    """Wrap an async Voice planner. Never execute or retry an action here."""
    async def plan(job, apps):
        recent = job.history
        draft = getattr(job, "draft", None)
        listening = getattr(job, "listening", False)
        eligible = (not job.previous_question and not getattr(job, "revision", 0)
                    and (listening or REQUEST.fullmatch(job.goal.strip())))
        if eligible and draft and draft.dispatched:
            if (len(draft.performed) != 1 or len(recent) != 1 or len(draft.history) != 1
                    or draft.performed[0].get("app") != recent[0].get("app")
                    or draft.performed[0].get("window") != title(recent[0].get("outline", ""))):
                return {"ask": "Check the view. A change may already have run."}
            recent = [*draft.history, {**recent[-1], "step": draft.performed[-1]["step"]}]
        answer = None
        if eligible:
            answer = proposal(job.goal, apps, recent, listening=listening)
        if answer is not None:
            return answer
        if eligible and any(r.get("step") for r in recent):
            # The first observation determines who proposed the action. An
            # agent that took over an unsupported view still owns its next turn.
            first = proposal(job.goal, apps, recent[:1], listening=listening)
            if (draft and draft.dispatched) or (first and "step" in first):
                return {"ask": "Check the view. The change could not be verified."}
        if fallback:
            return await fallback(job, apps)
        return {"ask": "Check the view or use a general planner for this request."}

    return plan


def main():
    # Voice's executable planner interface appends the request as one JSON line.
    try:
        data = json.loads(sys.stdin.read().strip().splitlines()[-1])
        result = proposal(data["task"], data["allowed_apps"], data["recent"])
    except (ValueError, IndexError, TypeError, AttributeError, KeyError):
        result = None
    print(json.dumps(result or {"ask": "Check the view or repeat the exact command."}))


if __name__ == "__main__":
    main()
