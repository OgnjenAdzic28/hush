"""Generate synthetic instructions with slot labels and learn the sequence policy.

No recordings, benchmark prompts, or model API calls. The generated sequences
use placeholders for controls and values, just like the decoder.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

from .grammar import context_examples, examples, sample
from .tagger import Trainer

ROOT = Path(__file__).resolve().parent


def fit(seed, rounds):
    rng = random.Random(seed)
    trainer = Trainer()
    frames = list(examples())
    vocab = set()
    for _ in range(rounds):
        rng.shuffle(frames)
        for p in frames:
            x, y = sample(rng, p)
            vocab.update(w for w in x if not w.startswith("@"))
            trainer.feed(x, y)
        for _ in range(10):
            for x, y in context_examples(rng):
                trainer.feed(x, y)
    weights = trainer.averaged()
    return {
        "version": 1,
        "seed": seed,
        "rounds": rounds,
        "vocab": sorted(vocab),
        "weights": [[key, tag, value] for (key, tag), value in sorted(weights.items())],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=131441)
    parser.add_argument("--rounds", type=int, default=32)
    parser.add_argument("--out", type=Path, default=ROOT / "policy.json")
    args = parser.parse_args()
    if not 1 <= args.rounds <= 512:
        parser.error("rounds must be between 1 and 512")
    artifact = fit(args.seed, args.rounds)
    b = json.dumps(artifact, ensure_ascii=False, separators=(",", ":")).encode()
    args.out.write_bytes(b)
    print(f"bytes={len(b)} sha256={hashlib.sha256(b).hexdigest()}")
