"""Decode only the fixed words and typed placeholders in the training grammar."""

from dataclasses import dataclass
from functools import cache, cached_property

from .grammar import FRAMES
from .predict import Role, Token, predict

Words = tuple[str | None, ...]


@dataclass(frozen=True)
class Phrase:
    left: Words
    right: Words
    role: Role

    @cached_property
    def operation(self) -> str | None:
        # Only a role and the presence of a quoted value reach the tagger.
        # Never keep a window label or the user's literal in this cache.
        def tokens(words: Words):
            return [
                Token(w) if w is not None else Token("literal", quoted=True)
                for w in words
            ]

        parts = [*tokens(self.left), Token("control", self.role), *tokens(self.right)]
        answer = predict(parts)
        if answer is None or answer.target != len(self.left):
            return None
        expected = "literal" if None in self.left or None in self.right else None
        if answer.value != expected:
            return None
        return answer.operation


@cache
def frames():
    # Keep every interpretation, even those the model will decline. A second
    # matching control still makes the instruction ambiguous.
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
                index.setdefault((left, right), {})[role] = Phrase(left, right, role)
                lengths.add((len(left), len(right)))
    return index, lengths
