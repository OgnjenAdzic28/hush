"""Synthetic windows with labeled controls and a known target, or no safe choice."""

from dataclasses import dataclass
from random import Random


@dataclass(frozen=True)
class Control:
    ref: str
    role: str
    label: str
    enabled: bool = True


@dataclass(frozen=True)
class Example:
    role: str
    query: str
    controls: tuple[Control, ...]
    answer: str | None
    kind: str


# No shared nouns between fitting, development and the last test.
VOCAB = {
    "train": "branch period supplier booking article coupon category phone channel "
    "discount minutes attendees rating store partner policy location invoice "
    "credit hours points file bank user project case region folder",
    "dev": "channelled feed warehouse customer lens festival event version recipient "
    "division rental vendor total album request campaign asset interval",
    "test": "playlist parcel destination journal product ticket profile enrollment "
    "shipment recipient_id seat contract schedule series topic transport",
}
TYPES = ("field", "button", "row", "checkbox", "link", "popup")
KINDS = (
    "plain",
    "punctuation",
    "modifier",
    "required",
    "number",
    "missing",
    "ambiguous",
    "disabled",
    "opposite",
    "out_of_role",
)
QUALIFIERS = ("primary", "backup", "regional", "local", "current", "new", "old")
ATTRIBUTES = ("name", "identifier", "description", "code", "status", "date", "number")


def generate(split: str, size: int, seed: int):
    rng = Random(seed)
    words = VOCAB[split].split()
    for i in range(size):
        role, other = rng.sample(TYPES, 2)
        kind = KINDS[i % len(KINDS)]
        noun, decoy = rng.sample(words, 2)
        attr, wrong = rng.sample(ATTRIBUTES, 2)
        qualifier, alt = rng.sample(QUALIFIERS, 2)
        query = f"{noun} {attr}"
        label = query.title()
        nearby = [f"{noun} {wrong}", f"{decoy} {attr}", f"{qualifier} {query}"]
        copies = 1
        if kind == "punctuation":
            label = rng.choice(
                [f"{noun}-{attr}", f"{noun.upper()} / {attr}", f"{noun}_{attr}"]
            )
        elif kind == "modifier":
            query = f"{qualifier} {query}"
            nearby = [label, f"{alt} {label}", f"{qualifier} {noun} {wrong}"]
            label = f"{qualifier}: {label}"
        elif kind == "required":
            label += rng.choice([" (required)", " *", ":", " (optional)"])
        elif kind == "number":
            number = rng.randrange(1, 900)
            query += f" {number}"
            nearby += [f"{label} {number}0", f"{label} {number + 1}"]
            label += f" #{number}"
        elif kind in ("missing", "out_of_role"):
            copies = 0
        elif kind == "opposite":
            label = "Do not " + label
        elif kind == "ambiguous":
            copies = 2

        # Draw all identities after shuffling. No favorite ref, slot or role
        # identifies the answer. Keep negative examples with a very close match.
        rows = [(role, text, True, False) for text in nearby]
        rows += [(other, label, True, False)]
        for _ in range(rng.randrange(1, 10)):
            rows.append(
                (rng.choice(TYPES), rng.choice(words) + " " + wrong, True, False)
            )
        positive = copies == 1 and kind not in ("opposite", "disabled")
        rows += [(role, label, kind != "disabled", positive)] * copies
        rng.shuffle(rows)
        controls = []
        answer = None
        for pos, (actual_role, text, enabled, correct) in enumerate(rows, 1):
            ref = f"e{pos}"
            controls.append(Control(ref, actual_role, text, enabled))
            if correct:
                answer = ref
        yield Example(role, query, tuple(controls), answer, kind)
