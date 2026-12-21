"""Resolve spoken follow-ups locally, before considering a planner call."""

import re


def follow_up(text, jobs):
    clean = re.sub(r"^(?:hey[, ]+)?(?:(?:can|could|would) you |please )", "", text.strip(), flags=re.I)
    clean = clean.rstrip(".!? ")
    clean = re.sub(r"[, ]+please$", "", clean, flags=re.I)
    clean = re.sub(r"^(?:actually|no)[, .]+(?=(?:pause|stop|cancel|resume|wait)\b)", "", clean, flags=re.I)
    ordinal = re.fullmatch(
        r"(stop|cancel|pause|resume|change) (?:the )?(first|second|third|fourth) (?:task|one)(.*)",
        clean, re.I,
    )
    if ordinal:
        number = ["first", "second", "third", "fourth"].index(ordinal[2].lower()) + 1
        return f"{ordinal[1]} task {number}{ordinal[3]}"
    control = re.fullmatch(
        r"(hold on|wait|pause|stop|cancel|never mind|nevermind|resume|continue|go on|keep going)"
        r"(?: (?:it|that|this|that one|this one|for a (?:sec|second)))?", clean, re.I,
    )
    correction = re.fullmatch(r"(?:actually|instead|no[, ]+I meant|I meant)[, .]+(.+)", clean, re.I)
    if not control and not correction:
        if re.match(r"^(pause|stop|cancel|resume|change|approve) (task |all$|everything$|[0-9])", clean, re.I):
            return clean
        return text

    if control:
        verb = control[1].lower()
        if verb in ("hold on", "wait", "pause"):
            action = "pause"
        elif verb in ("resume", "continue", "go on", "keep going"):
            action = "resume"
        else:
            action = "stop"
    else:
        action = "change"
    states = {"working", "queued", "review", "paused"}
    if action == "resume":
        states = {"paused"}
    elif action == "pause":
        states.remove("paused")
    candidates = [j for j in jobs if j.state in states]
    if len(candidates) != 1:
        raise ValueError("Which task? Say a task number.")
    target = candidates[0].id
    if correction:
        return f"change task {target}, {correction[1]}"
    return f"{action} task {target}"
