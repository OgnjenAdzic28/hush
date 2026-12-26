"""Read the offline planner's precomputed decisions inside the archive."""

import json
from functools import cache
from pkgutil import get_data
from typing import NamedTuple


class Decision(NamedTuple):
    operation: str | None


@cache
def frames():
    raw = get_data(__name__, "decisions.json")
    if raw is None:
        raise FileNotFoundError("decisions.json")
    index = {}
    lengths = set()
    for left, right, roles in json.loads(raw):
        key = (tuple(left), tuple(right))
        index[key] = {role: Decision(op) for role, op in roles.items()}
        lengths.add((len(left), len(right)))
    return index, lengths
