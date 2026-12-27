"""Small offline intent model for the disposable guest. No desktop authority."""

import json
import re
from collections import Counter
from functools import cache
from pathlib import Path

SLOTS = re.compile(r'"([^"\r\n\\]{1,64})"')
RISK = re.compile(
    r"\b(?:except|not|don't|never|maybe|instead|or|cancel|forget|undo|stop|hold|wait|chat|reply|contact|invite|"
    r"actually|approve|agree|send|share|post|buy|pay|delete|save|export|run|execute|enable|"
    r"disable|trash|remove|launch|submit|sign|download|upload|copy|paste)\b",
    re.I,
)
INTENT = ("draft", "visit", "visit_restore", "search", "math", "reject")


def extract(text):
    if not (0 < len(text) <= 180 and text.isascii() and text.isprintable()) or any(
        c in text for c in "\\{};|"
    ):
        return None
    source = SLOTS.sub(" quote ", text).lower()
    if '"' in source or RISK.search(source):
        return None
    return source, SLOTS.findall(text)


def features(source):
    words = re.findall("[a-z']+|[0-9]+", source)
    tokens = ["num" if x.isdigit() else x for x in words]
    return set(tokens).union("_".join(x) for x in zip(tokens, tokens[1:]))


@cache
def load():
    return json.loads(Path(__file__).with_name("weights.json").read_text())


def decide(source):
    scores = Counter(dict.fromkeys(INTENT, 0))
    weights = load()
    for token in features(source):
        for idx, val in weights.get(token, ()):
            scores[INTENT[idx]] += val
    (best, s), (other, next_s) = scores.most_common(2)
    return best if s - next_s >= 3 and s >= 3 else "reject"


def predict(text):
    inputs = extract(text)
    if inputs is None:
        return None
    source, literals = inputs
    label = decide(source)
    if label == "math" and not literals:
        numbers = re.findall(r"\b[0-9]{1,3}\b", source)
        if len(numbers) == 2 and re.search(r"\bdouble\b", source):
            numbers.append("2")
        if (
            len(numbers) != 3
            or not re.search(r"\b(?:add|plus|sum)\b", source)
            or not re.search(r"\b(?:double|multiply|times|product)\b", source)
        ):
            return None
        x, y, z = map(int, numbers)
        return [label, str(x), "+", str(y), str(x + y), "*", str(z), str((x + y) * z)]
    if re.search(r"\d", source):
        return None
    if label == "search" and len(literals) == 1 and re.search(r"\b(?:reset|clear|restore)\b", source):
        return [label, *literals]
    if len(set(literals)) != 2 or len(literals) != 2:
        return None
    if label == "draft" and re.search(r"\b(?:draft|enter|type|put|write|fill)\b", source):
        return [label, *literals]
    if label.startswith("visit") and re.search(
        r"\b(?:show|view|choose|pick|switch|inspect|visit|move|select)\b", source
    ):
        if any(RISK.search(s) for s in literals):
            return None
        return [label, *literals]
    return None
