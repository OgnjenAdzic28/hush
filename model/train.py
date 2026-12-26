"""Learn which endings preserve a control's meaning from synthetic pairs."""

import json
from collections import Counter

from selector import words
from windows import generate


def fit(windows, min_support=25):
    hits = Counter()
    misses = set()
    for window in windows:
        if window.kind in ("ambiguous", "disabled"):
            # Availability is a property of the window, not of its labels.
            continue
        target = words(window.query)
        for control in window.controls:
            if control.role != window.role:
                continue
            label = words(control.label)
            if label[: len(target)] != target:
                continue
            suffix = (control.role, *label[len(target) :])
            if control.ref == window.answer:
                hits[suffix] += 1
                if window.kind == "plain" and control.role == "button":
                    # Native buttons that open a further dialog often use an ellipsis.
                    for ending in ("…", "..."):
                        hits[(control.role, *words(ending))] += 1
            else:
                misses.add(suffix)
    return sorted(
        s for s, count in hits.items() if count >= min_support and s not in misses
    )


if __name__ == "__main__":
    print(json.dumps(fit(generate("train", 24000, seed=191)), ensure_ascii=False))
