"""Decode one instruction with the target already matched to a visible control."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Literal, get_args

from .tagger import decode

Role = Literal["field", "button", "toggle", "picker", "row", "area"]


@dataclass(frozen=True)
class Token:
    """Pass each matched control or quoted literal as one token."""

    text: str
    role: Role | None = None
    quoted: bool = False


@dataclass(frozen=True)
class Proposal:
    """Indices point into the caller's tokens. No operation is executed."""

    operation: str
    target: int | None
    value: str | None


@cache
def load():
    data = json.loads(Path(__file__).with_name("policy.json").read_text())
    if data["version"] != 1:
        raise ValueError("Unknown model version")
    return frozenset(data["vocab"]), {
        (key, tag): score for key, tag, score in data["weights"]
    }


def symbol(token, vocabulary):
    if token.role:
        return "@" + token.role
    if token.quoted:
        return "@quoted"
    word = token.text.casefold()
    return word if word in vocabulary else "@word"


DIRECTIONS = {"up", "down", "left", "right"}
ON = {
    "on",
    "enable",
    "check",
    "tick",
    "mark",
    "checked",
    "true",
    "select",
    "choose",
    "pick",
}
OFF = {
    "off",
    "disable",
    "uncheck",
    "untick",
    "clear",
    "unchecked",
    "unticked",
    "false",
    "deselect",
}
QUESTIONS = {
    "what",
    "how",
    "when",
    "who",
    "why",
    "where",
    "should",
    "whether",
    "do",
    "does",
    "did",
    "is",
    "are",
    "can",
    "could",
    "may",
    "would",
    "will",
    "am",
}
QUALIFIERS = {
    "avoid",
    "if",
    "maybe",
    "perhaps",
    "later",
    "else",
    "then",
    "and",
    "dont",
    "no",
    "never",
    "not",
    "without",
    "unless",
    "except",
    "don't",
    "don’t",
    "or",
    "instead",
}


def explicit_state(operation: str, forms: list[str]) -> bool:
    # A role constrains the possible answers, but does not specify one.
    words = set(forms)
    if "@area" in words:
        return words & DIRECTIONS == {operation.lower()}
    if "@toggle" in words:
        positive, negative = bool(words & ON), bool(words & OFF)
        return positive != negative and operation == ("ON" if positive else "OFF")
    return True


PREFIXES = (
    ("i", "would", "like", "you", "to"),
    ("i", "need", "you", "to"),
    ("i", "want", "you", "to"),
    ("go", "ahead", "and"),
    ("could", "you"),
    ("would", "you"),
    ("can", "you"),
    ("will", "you"),
)
POLITE = {"please", "kindly"}


def instruction(tokens: Sequence[Token]) -> tuple[int, int]:
    # Keep source indices intact. A role name or a quoted literal is never
    # a courtesy word, even when the text is identical.
    words = tuple(None if t.role or t.quoted else t.text.casefold() for t in tokens)
    start = int(words[0] in POLITE)
    for prefix in PREFIXES:
        if words[start : start + len(prefix)] == prefix:
            start += len(prefix)
            break
    if start < len(words) and words[start] in POLITE:
        start += 1
    end = len(words)
    if words[-1] in POLITE and (
        any(t.quoted for t in tokens)
        or not any(t.role in ("field", "picker") for t in tokens)
    ):
        end -= 1
    return start, end


def predict(tokens: Sequence[Token]) -> Proposal | None:
    """Return a proposed operation, or abstain if it needs an unbound argument."""
    if not 1 <= len(tokens) <= 64:
        return None
    if any(
        not isinstance(t.text, str)
        or len(t.text) > 1024
        or not t.text.strip()
        or not isinstance(t.quoted, bool)
        or (t.role is not None and not isinstance(t.role, str))
        for t in tokens
    ):
        return None
    start, end = instruction(tokens)
    if start >= end:
        return None
    tokens = tokens[start:end]
    first = tokens[0]
    if not first.role and not first.quoted and first.text.casefold() in QUESTIONS:
        return None
    controls = []
    for i, token in enumerate(tokens):
        if token.role is not None:
            if token.quoted or token.role not in get_args(Role):
                return None
            controls.append(i)
        elif not token.quoted and (
            token.text.endswith("?") or token.text.casefold() in QUALIFIERS
        ):
            return None
    if len(controls) > 1:
        return None
    vocabulary, weights = load()
    forms = [symbol(t, vocabulary) for t in tokens]
    tags = decode(weights, forms)
    heads = [(i, tag) for i, tag in enumerate(tags) if tag not in ("O", "V")]
    if len(heads) != 1:
        return None
    index, op = heads[0]
    if op == "REFUSE":
        if controls or any(t.quoted for t in tokens):
            return None
        return Proposal(op, None, None)
    if controls != [index] or not explicit_state(op, forms):
        return None
    span = [i for i, tag in enumerate(tags) if tag == "V"]
    if any(t.quoted and i not in span for i, t in enumerate(tokens)):
        return None
    if op in ("SET", "PICK"):
        if not span or span[-1] - span[0] + 1 != len(span):
            return None
        if len(span) > 1 and any(tokens[i].quoted for i in span):
            return None
        # A word outside our vocabulary might negate or qualify a request.
        # It is only safe to copy it as a literal, never to silently drop it.
        if any(t == "@word" and tags[i] != "V" for i, t in enumerate(forms)):
            return None
        value = " ".join(tokens[i].text for i in span)
        return Proposal(op, start + index, value)
    if op == "CLICK" and ("double" in forms or "double-click" in forms):
        return None
    if span or "@word" in forms:
        return None
    return Proposal(op, start + index, None)
