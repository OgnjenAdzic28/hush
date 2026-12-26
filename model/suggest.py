"""Propose one operation from an instruction and a single window. No I/O with Hush."""

import json
import re
import sys
from dataclasses import asdict, dataclass
from functools import cache

from commands.grammar import FRAMES
from commands.predict import QUALIFIERS, QUESTIONS, Role, Token, instruction, predict
from selector import matches, words
from windows import Control

ROLES: dict[str, Role] = {
    "field": "field",
    "button": "button",
    "row": "row",
    "link": "button",
    "popup": "picker",
    "checkbox": "toggle",
    "area": "area",
}


@dataclass(frozen=True)
class Suggestion:
    operation: str
    ref: str
    value: str | None


def split(text: str) -> list[Token]:
    """A quote delimits a whole label or literal, including its whitespace."""
    result = []
    for m in re.finditer(r'"(?:[^"\\]|\\.)*"|[^"\s]+|"', text):
        raw = m[0]
        if m.start() and not text[m.start() - 1].isspace():
            raise ValueError("Missing space between tokens")
        if raw.startswith('"'):
            result.append(Token(json.loads(raw), quoted=True))
        else:
            result.append(Token(raw))
    return result


@cache
def frames():
    # The training grammar supplies the possible boundaries of the name.
    # Leave the action and value to the decoder. None marks a quoted literal.
    index = {}
    lengths = set()
    for (role, _), phrases in FRAMES.items():
        for phrase in phrases:
            if phrase == "$A" or "@word" in phrase:
                continue
            parts = tuple(None if w == "$V" else w for w in phrase.split())
            i = parts.index("$A")
            for left in (parts[:i], parts[:i] + ("the",)):
                right = parts[i + 1 :]
                index.setdefault((left, right), set()).add(role)
                lengths.add((len(left), len(right)))
    return index, lengths


def spans(tokens: list[Token]):
    index, lengths = frames()
    shape = tuple(None if t.quoted else t.text.casefold() for t in tokens)
    for start, tail in lengths:
        end = len(tokens) - tail
        if start >= end:
            continue
        roles = index.get((shape[:start], shape[end:]))
        if not roles:
            continue
        name = tokens[start:end]
        label = words(" ".join(t.text for t in name))
        if any(t.quoted for t in name):
            if len(name) != 1:
                continue
        elif any(t.text.casefold() in QUALIFIERS for t in name) or any(
            w in QUALIFIERS or w in QUESTIONS or w == "?" for w in label
        ):
            continue
        if label:
            yield start, end, label, roles


def valid(c: Control) -> bool:
    return (
        isinstance(c.ref, str)
        and bool(re.fullmatch(r"\S+", c.ref))
        and isinstance(c.role, str)
        and c.role in ROLES
        and isinstance(c.label, str)
        and len(c.label) <= 1024
        and bool(c.label.strip())
        and isinstance(c.enabled, bool)
    )


def suggest(text: str, controls: tuple[Control, ...]) -> Suggestion | None:
    if not isinstance(text, str) or len(text) > 4096 or not all(map(valid, controls)):
        return None
    if len({c.ref for c in controls}) != len(controls):
        return None
    try:
        tokens = split(text)
    except ValueError:
        return None
    if not 1 <= len(tokens) <= 64:
        return None
    a, b = instruction(tokens)
    tokens = tokens[a:b]
    bound = None
    for start, end, label, roles in spans(tokens):
        for c in controls:
            # Areas have no learned suffixes. Only exact names are eligible.
            if c.role == "area":
                if words(c.label) != label:
                    continue
            elif not matches(c, label):
                continue
            if bound is not None or not c.enabled or ROLES[c.role] not in roles:
                return None
            bound = start, end, c
    if bound is None:
        return None
    start, end, c = bound
    target = Token(c.label, ROLES[c.role])
    proposal = predict([*tokens[:start], target, *tokens[end:]])
    if not proposal or proposal.target != start:
        return None
    return Suggestion(proposal.operation, c.ref, proposal.value)


def decode_line(line: str) -> Suggestion | None:
    try:
        request = json.loads(line)
        if not isinstance(request, dict) or set(request) != {"instruction", "controls"}:
            return None
        rows = request["controls"]
        if not isinstance(rows, list):
            return None
        controls = tuple(Control(**row) for row in rows)
    except (TypeError, ValueError, RecursionError):
        return None
    return suggest(request["instruction"], controls)


if __name__ == "__main__":
    for line in sys.stdin:
        suggestion = decode_line(line)
        print(json.dumps(asdict(suggestion) if suggestion else None), flush=True)
