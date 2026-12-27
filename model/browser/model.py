"""Scores compare controls within one screen. They are not probabilities."""

import json
import re
from collections import Counter
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from unicodedata import normalize

from windows import Control


@dataclass(frozen=True)
class Match:
    ref: str
    score: float


# Retain punctuation in labels such as C++ or -5. Quotes delimit the target.
TOKEN = re.compile(r"[^\W_]+|[^\s\w]|_")
GRAMMAR = (
    "a an the and to of from for on with in as by into at this that please "
    "using current page site website section tab field button link option item "
    "box menu list click open select choose press enter fill type go"
)
IGNORED = frozenset(GRAMMAR.split())
VERBS = (
    "open",
    "click",
    "select",
    "enter",
    "search",
    "filter",
    "sort",
    "check",
    "close",
    "apply",
    "edit",
    "add",
)
ROLES = ("button", "link", "textbox", "combobox", "checkbox", "option", "tab")
ROLE = {
    "field": "textbox",
    "searchbox": "textbox",
    "spinbutton": "textbox",
    "area": "textbox",
    "popup": "combobox",
    "radio": "checkbox",
    "label": "checkbox",
    "switch": "checkbox",
    "menuitem": "option",
    "menuitemradio": "option",
}
SYNONYMS = {
    "find": "search",
    "lookup": "search",
    "query": "search",
    "pick": "select",
    "choose": "select",
    "switch": "select",
    "visit": "open",
    "view": "open",
    "expand": "open",
    "write": "enter",
    "fill": "enter",
    "type": "enter",
    "typing": "enter",
    "paste": "enter",
    "dismiss": "close",
    "closing": "close",
    "submit": "apply",
    "update": "edit",
    "change": "edit",
    "create": "add",
    "adding": "add",
    "applying": "apply",
    "checking": "check",
    "clicking": "click",
    "editing": "edit",
    "entering": "enter",
    "expanding": "open",
    "filling": "enter",
    "filtering": "filter",
    "opening": "open",
    "searching": "search",
    "selecting": "select",
    "setting": "enter",
    "sorting": "sort",
    "submitting": "apply",
    "viewing": "open",
}


def words(text: str) -> list[str]:
    return TOKEN.findall(normalize("NFC", text).casefold())


def concepts(terms: list[str]) -> set[str]:
    return {SYNONYMS.get(t, t) for t in terms if t not in IGNORED}


def inputs(step, controls, used):
    """Compute the shared part once, regardless of the number of labels."""
    raw = words(step)
    tokens = set(raw)
    content = concepts(raw)
    phrase = " " + " ".join(raw) + " "
    actions = {SYNONYMS.get(t, t) for t in raw[:3]}
    names = [words(c.label) for c in controls]
    labels = [" ".join(parts) for parts in names]
    kinds = [ROLE.get(c.role, c.role) for c in controls]
    copies = Counter(labels)
    counts = Counter(kinds)
    for control, label, parts, kind in zip(controls, labels, names, kinds):
        terms = concepts(parts)
        overlap = len(content & terms)
        literal = len(tokens.intersection(parts))
        n = max(1, len(terms))
        features = (
            overlap,
            overlap / n,
            overlap / max(1, len(content)),
            overlap / max(1, len(content | terms)),
            literal,
            literal / max(1, len(parts)),
            bool(label and " " + label + " " in phrase),
            bool(terms and terms <= content),
            bool(content and content <= terms),
            bool(parts and parts[0] in tokens),
            bool(label),
            min(12, n) / 12,
            1 / copies[label],
            1 / counts[kind],
            "search" in terms,
            "search" in actions and "search" in terms,
            kind in tokens,
            control.ref in used,
        )
        yield features, kind, actions


@cache
def weights():
    return json.loads(
        Path(__file__).with_name("weights.json").read_text(encoding="utf-8")
    )


def scores(step, controls, model, used):
    bias = {}
    for features, kind, actions in inputs(step, controls, used):
        if kind not in bias:
            terms = model["roles"].get(kind)
            bias[kind] = (
                0
                if not terms
                else terms["base"]
                + sum(terms[action] for action in VERBS if action in actions)
            )
        yield bias[kind] + sum(
            w * f for w, f in zip(model["label"], features, strict=True) if f
        )


def rank(
    step: str, controls: tuple[Control, ...], *, used: frozenset[str] = frozenset()
) -> tuple[Match, ...]:
    """Rank enabled named controls. Equal evidence gets equal scores."""
    return rank_with(weights(), step, controls, used)


def rank_with(model, step, controls, used) -> tuple[Match, ...]:
    """Evaluate a specific fit without changing the weights used by callers."""
    refs = {c.ref for c in controls}
    if (
        len(refs) != len(controls)
        or not all(ref.strip() for ref in refs)
        or not step.strip()
        or not used <= refs
    ):
        return ()
    if not any(c.enabled and c.label.strip() for c in controls):
        return ()
    return tuple(
        sorted(
            (
                Match(c.ref, s)
                for c, s in zip(
                    controls, scores(step, controls, model, used), strict=True
                )
                if c.enabled and c.label.strip()
            ),
            key=lambda m: -m.score,
        )
    )
