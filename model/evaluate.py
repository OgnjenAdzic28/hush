"""Evaluate one named control per window, counting refusals separately."""

import argparse
import json
from statistics import median
from time import perf_counter_ns

from selector import choose
from windows import generate


def score(split, seed):
    elapsed = []
    actionable = correct = wrong = refused = 0
    for case in generate(split, 1000, seed):
        start = perf_counter_ns()
        prediction = choose(case.role, case.query, case.controls)
        elapsed.append(perf_counter_ns() - start)
        if case.answer is not None:
            actionable += 1
            correct += prediction == case.answer
        if prediction is None:
            refused += case.answer is not None
        else:
            wrong += prediction != case.answer
    return {
        "split": split,
        "seed": seed,
        "windows": len(elapsed),
        "correct": len(elapsed) - wrong - refused,
        "requested": actionable,
        "selected_correctly": correct,
        "missed": refused,
        "wrong_choices": wrong,
        "median_us": median(elapsed) / 1000,
        "p95_us": sorted(elapsed)[949] / 1000,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=["dev", "test"])
    split = parser.parse_args().split
    first = 14002 if split == "dev" else 829315
    for seed in range(first, first + 5):
        print(json.dumps(score(split, seed)))
