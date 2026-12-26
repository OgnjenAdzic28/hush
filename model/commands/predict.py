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


def predict(tokens: Sequence[Token]) -> Proposal | None:
    """Return a proposed operation, or abstain if it needs an unbound argument."""
    if not 1 <= len(tokens) <= 64:
        return None
    if (
        not tokens[0].role
        and not tokens[0].quoted
        and tokens[0].text.casefold()
        in ("what", "how", "when", "who", "why", "where", "should", "whether")
    ):
        return None
    controls = []
    for i, token in enumerate(tokens):
        if not token.text.strip() or len(token.text) > 1024:
            return None
        if token.role is not None:
            if token.quoted or token.role not in get_args(Role):
                return None
            controls.append(i)
        elif not token.quoted and token.text.casefold() in {
            "avoid",
            "never",
            "not",
            "without",
            "unless",
            "except",
            "don't",
            "don’t",
            "or",
            "instead",
        }:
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
    if controls != [index]:
        return None
    span = [i for i, tag in enumerate(tags) if tag == "V"]
    if any(t.quoted and i not in span for i, t in enumerate(tokens)):
        return None
    if op in ("SET", "PICK"):
        if not span or span[-1] - span[0] + 1 != len(span):
            return None
        if len(span) > 1 and any(tokens[i].quoted for i in span):
            return None
        value = " ".join(tokens[i].text for i in span)
        return Proposal(op, index, value)
    if op == "CLICK" and ("double" in forms or "double-click" in forms):
        return None
    if span or "@word" in forms:
        return None
    return Proposal(op, index, None)
