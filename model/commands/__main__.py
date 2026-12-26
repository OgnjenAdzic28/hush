"""Read one JSON array of grounded tokens per line and print a proposal or null."""

import json
import sys
from dataclasses import asdict

from .predict import Token, predict


def main():
    for line in sys.stdin:
        tokens = [
            Token(word) if isinstance(word, str) else Token(**word)
            for word in json.loads(line)
        ]
        proposal = predict(tokens)
        print(
            json.dumps(asdict(proposal) if proposal else None, ensure_ascii=False),
            flush=True,
        )


if __name__ == "__main__":
    main()
