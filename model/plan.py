"""Propose operations for explicitly named windows. No actions or app access."""

import json
import re
import sys
from dataclasses import asdict, dataclass

from outline import title, window
from suggest import Suggestion, suggest
from windows import Control


@dataclass(frozen=True)
class Section:
    index: int
    title: str
    actions: tuple[Suggestion, ...]


def section(
    controls: tuple[Control, ...], lines: list[str]
) -> tuple[Suggestion, ...] | None:
    """Use a ref at most once. A click may replace the view."""
    actions = []
    used = set()
    for line in lines:
        if actions and actions[-1].operation == "CLICK":
            return None
        step = suggest(line, controls)
        if (
            not step
            or step.ref in used
            or step.operation not in {"SET", "ON", "OFF", "CLICK"}
        ):
            return None
        if step.value is not None and not step.value.isprintable():
            return None
        used.add(step.ref)
        actions.append(step)
    return tuple(actions) or None


def plan(instruction: str, observations: list[str]) -> tuple[Section, ...] | None:
    """Each section starts with In "title". Resolve the entire request or abstain."""
    if not isinstance(instruction, str) or not isinstance(observations, list):
        return None
    if any(not isinstance(view, str) for view in observations):
        return None
    views = {}
    for index, view in enumerate(observations):
        name = title(view)
        controls = window(view)
        if name is None or name in views or not controls:
            return None
        views[name] = index, controls

    sections = []
    lines = instruction.removesuffix("\n").split("\n")
    if any(not line.isprintable() for line in lines):
        return None
    start = 0
    while start < len(lines):
        header = re.fullmatch(r'In ("(?:[^"\\]|\\.)*")', lines[start])
        if not header:
            return None
        try:
            name = json.loads(header[1])
        except ValueError:
            return None
        if name not in views:
            return None
        index, controls = views.pop(name)
        end = start + 1
        while end < len(lines) and not lines[end].startswith("In "):
            end += 1
        actions = section(controls, lines[start + 1 : end])
        if not actions:
            return None
        sections.append(Section(index, name, actions))
        start = end
    return tuple(sections) or None


def decode(line: str) -> list[dict] | None:
    try:
        request = json.loads(line)
    except (ValueError, RecursionError):
        return None
    if not isinstance(request, dict) or set(request) != {"instruction", "observations"}:
        return None
    result = plan(request["instruction"], request["observations"])
    return [asdict(part) for part in result] if result else None


if __name__ == "__main__":
    for line in sys.stdin:
        print(json.dumps(decode(line)), flush=True)
