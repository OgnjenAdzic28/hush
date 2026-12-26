"""Select named controls from a single, current, in-scope window."""

import json
import re
from functools import cache
from pathlib import Path
from unicodedata import normalize

from windows import Control

# Retain symbols in identifiers and numeric expressions. A space can replace a
# separator between words, but it must not turn -5 into 5, or C++ into C.
SEPARATOR = re.compile(r"(?<=[^\W\d_])\s*[-/:_]\s*(?=[^\W\d_])")
TOKEN = re.compile(r"[^\W_]+| \*|[^\w\s]|_")


def words(text: str) -> tuple[str, ...]:
    text = normalize("NFC", text).strip().casefold()
    text = re.sub(r"(?<=\s)#(?=\d)", "", text)
    return tuple(TOKEN.findall(SEPARATOR.sub(" ", text)))


@cache
def suffixes() -> frozenset[tuple[str, ...]]:
    data = json.loads(Path(__file__).with_name("weights.json").read_text())
    return frozenset(tuple(suffix) for suffix in data)


def matches(control: Control, target: tuple[str, ...]) -> bool:
    label = words(control.label)
    n = len(target)
    return (
        bool(target)
        and label[:n] == target
        and (control.role, *label[n:]) in suffixes()
    )


def choose(role: str, query: str, controls: tuple[Control, ...]) -> str | None:
    target = words(query)
    if not target:
        return None
    best = None
    refs = set()
    for c in controls:
        if not c.ref or c.ref in refs:
            return None
        refs.add(c.ref)
        if c.role != role or not matches(c, target):
            continue
        # A disabled duplicate is still evidence of ambiguity.
        if best is not None or not c.enabled:
            return None
        best = c.ref
    return best
