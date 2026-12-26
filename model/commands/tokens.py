"""Token types and instruction boundaries shared by both decoders."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

Role = Literal["field", "button", "toggle", "picker", "row", "area"]


@dataclass(frozen=True)
class Token:
    """Pass each matched control or quoted literal as one token."""

    text: str
    role: Role | None = None
    quoted: bool = False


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
