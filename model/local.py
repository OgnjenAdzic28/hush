"""Propose actions offline. Pass one UTF-8 JSON object per line.

Use "instruction" with "controls" for a complete list of named controls,
"observation" for one full Hush outline, or "observations" for a list of
full outlines and an instruction with named window sections. A null response
means no proposal. This program never opens a window or performs a step.
"""

import argparse
import json
import sys
from dataclasses import asdict

from outline import propose
from plan import plan
from suggest import suggest
from windows import Control

EXAMPLE = {
    "instruction": 'In "Clip"\nTurn on Guides\nClick Preview\nIn "Notes"\nSet Title to "Lake Mead"',
    "observations": [
        '# Draft · window "Notes" 640x400\ne1 window "Notes"\n  t3 field "Title" = ""\n',
        '# Studio · window "Clip" 760x420\ne1 window "Clip"\n  c5 checkbox "Guides" = off\n  b2 button "Preview"\n',
    ],
}


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate key")
    return obj


def resolve(line: bytes) -> dict | list[dict] | None:
    try:
        row = json.loads(line.decode("utf-8"), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        return None
    if not isinstance(row, dict) or not isinstance(row.get("instruction"), str):
        return None
    text = row["instruction"]
    keys = set(row)
    if keys == {"instruction", "observations"}:
        parts = plan(text, row["observations"])
        return [asdict(section) for section in parts] if parts else None
    if keys == {"instruction", "observation"} and isinstance(row["observation"], str):
        action = propose(text, row["observation"])
    elif keys == {"instruction", "controls"} and isinstance(row["controls"], list):
        try:
            controls = tuple(Control(**item) for item in row["controls"])
        except TypeError:
            return None
        action = suggest(text, controls)
    else:
        return None
    return asdict(action) if action else None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--example", action="store_true", help="print a sample input")
    options.add_argument("--demo", action="store_true", help="plan a sample request")
    args = parser.parse_args()
    if args.example:
        print(json.dumps(EXAMPLE))
    elif args.demo:
        result = resolve(json.dumps(EXAMPLE).encode())
        print(json.dumps({"request": EXAMPLE, "proposal": result}, indent=2))
    else:
        for line in sys.stdin.buffer:
            print(json.dumps(resolve(line), separators=(",", ":")), flush=True)
