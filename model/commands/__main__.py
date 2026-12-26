"""Read one JSON array of grounded tokens per line and print a proposal or null."""

import json
import sys
from dataclasses import asdict

from .predict import Token, predict


def decode_line(line: str):
    try:
        words = json.loads(line)
        if not isinstance(words, list) or not 1 <= len(words) <= 64:
            return None
        tokens = [
            Token(word) if isinstance(word, str) else Token(**word) for word in words
        ]
    except (ValueError, TypeError, RecursionError):
        return None
    return predict(tokens)


def main():
    for line in sys.stdin:
        proposal = decode_line(line)
        print(json.dumps(asdict(proposal) if proposal else None), flush=True)


if __name__ == "__main__":
    main()
