"""Fit a logistic control matcher on synthetic windows. Never read desktop data."""

import json
from math import sqrt

from selector import features, probability, words
from windows import generate


def fit(n=12000):
    weights = None
    for i, window in enumerate(generate("train", n, seed=191)):
        if window.kind in ("ambiguous", "disabled"):
            # A label alone cannot determine whether the control is available.
            continue
        target = words(window.query)
        for control in window.controls:
            if control.role != window.role:
                continue
            x = features(target, words(control.label))
            if weights is None:
                weights = [0.0] * len(x)
            correct = control.ref == window.answer
            error = correct - probability(weights, x)
            step = 0.4 * error / sqrt(1 + i / 5000)
            for j, val in enumerate(x):
                weights[j] += step * val
    return [round(w, 4) for w in weights]


if __name__ == "__main__":
    print(json.dumps(fit()))
