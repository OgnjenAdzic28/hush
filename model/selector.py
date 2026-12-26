"""Pairwise control scoring. A suggestion is never permission to act."""

import json
import re
from math import exp, fsum
from pathlib import Path
from unicodedata import normalize

from windows import Control


def words(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[^\W_]+", normalize("NFC", text).casefold()))


def features(query, label):
    wanted, seen = set(query), set(label)
    overlap = len(wanted & seen)
    return (1, overlap / len(wanted), overlap / len(seen))


def probability(weights, vector):
    score = fsum(w * x for w, x in zip(weights, vector, strict=True))
    return 1 / (1 + exp(-score))


def choose(role, query, controls):
    target = words(query)
    if not target:
        return None
    rankings = []
    for c in controls:
        label = words(c.label)
        if c.role != role or not label:
            continue
        score = probability(WEIGHTS, features(target, label))
        rankings.append((score, c))
    rankings.sort(key=lambda pair: pair[0], reverse=True)
    if not rankings or rankings[0][0] < 0.8:
        return None
    score, best = rankings[0]
    if not best.enabled or (len(rankings) > 1 and score - rankings[1][0] < 0.2):
        return None
    return best.ref


path = Path(__file__).with_name("weights.json")
WEIGHTS = json.loads(path.read_text()) if path.exists() else None
