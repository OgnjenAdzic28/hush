"""Fit one conditional probability distribution per demonstrated screen."""

import argparse
import json
from itertools import chain
from pathlib import Path

from windows import Control

from .model import ROLES, VERBS, inputs, rank_with, words
from .recordings import examples


def screens(path, fold):
    for step, items, prior, target in examples(path, fold):
        controls = tuple(
            Control(str(i), role, name) for i, (role, name) in enumerate(items)
        )
        yield step, controls, target, frozenset(map(str, prior))


def train(data):
    import numpy as np
    from scipy.optimize import minimize

    records, start, target = [], [], []
    for step, controls, answer, used in data:
        start.append(len(records))
        target.append(len(records) + answer)
        for features, kind, actions in inputs(step, controls, used):
            flags = (True, *(verb in actions for verb in VERBS))
            records.append(
                (
                    *features,
                    *(role == kind and flag for role in ROLES for flag in flags),
                )
            )
    if not records:
        raise ValueError("empty training split")
    x = np.array(records, dtype=np.float64)
    group = np.repeat(np.arange(len(start)), np.diff([*start, len(x)]))

    def loss(w):
        # Subtract a separate maximum per screen for numerical stability.
        logits = x @ w
        logits -= np.maximum.reduceat(logits, start)[group]
        exp = np.exp(logits)
        norm = np.add.reduceat(exp, start)
        cost = (np.log(norm) - logits[target]).sum()
        delta = exp / norm[group]
        delta[target] -= 1
        return cost + w @ w, x.T @ delta + 2 * w

    result = minimize(loss, np.zeros(x.shape[1]), jac=True, method="L-BFGS-B")
    if not result.success:
        raise RuntimeError(result.message)
    w = iter(round(v, 6) for v in result.x.tolist())
    label = [next(w) for _ in range(x.shape[1] - len(ROLES) * (len(VERBS) + 1))]
    roles = {role: {key: next(w) for key in ("base", *VERBS)} for role in ROLES}
    return {"label": label, "roles": roles}


def fit(path: Path):
    """Use every eligible decision in the distributed model."""
    return train(chain(screens(path, "train"), screens(path, "dev")))


def evaluate(path: Path) -> None:
    """Fit without development sites and count ties as unresolved."""
    model = train(screens(path, "train"))
    n = hits = baseline = 0
    for step, controls, answer, used in screens(path, "dev"):
        n += 1
        ranked = rank_with(model, step, controls, used)
        if ranked and (len(ranked) == 1 or ranked[0].score > ranked[1].score):
            hits += ranked[0].ref == str(answer)
        query = set(words(step))
        scores = {}
        for control in controls:
            if control.label.strip():
                label = set(words(control.label))
                scores[control.ref] = len(query & label) / len(query | label)
        if scores:
            best = max(scores.values())
            baseline += (
                scores.get(str(answer)) == best
                and list(scores.values()).count(best) == 1
            )
    if not n:
        raise ValueError("No development examples")
    print(
        f"Unique first choice in {n} examples. Word overlap {baseline}, trained {hits}."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="Local copy of at-inc/aside-benchmarks")
    parser.add_argument(
        "--evaluate",
        action="store_true",
        help="Train on a subset of sites and score on the rest",
    )
    args = parser.parse_args()
    if args.evaluate:
        evaluate(args.path)
    else:
        print(json.dumps(fit(args.path), indent=2, sort_keys=True))
