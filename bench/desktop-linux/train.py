"""Train a sparse multiclass margin perceptron on synthetic utterances only."""

import itertools
import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from language import features, INTENT

examples = {
    "draft": [
        "type quote then revise it to quote",
        "draft quote and replace the line with quote",
        "in an empty document put quote then edit the text to quote",
        "write quote then substitute quote",
        "fill the editor with quote then change the content to quote",
        "enter quote in the blank text area and replace it by quote",
        "make a new draft containing quote then revise to quote",
        "in a new file type quote then write quote",
    ],
    "visit": [
        "choose quote then choose quote",
        "switch to quote and then to quote",
        "inspect quote and quote",
        "show quote then show quote",
        "move to quote then quote",
        "select quote and then quote",
        "view the quote tab and next the quote tab",
        "visit quote followed by quote",
    ],
    "search": [
        "find quote then reset",
        "filter results for quote and clear the box",
        "search quote and reset the filter",
        "look for quote and restore all results",
        "search for quote and clear",
        "filter quote then clear",
    ],
    "math": [
        "find the sum of 7 and 4 then multiply by 8",
        "add 4 to 5 and double it",
        "calculate 10 plus 4 then multiply by 8",
        "compute 10 plus 7 then times 10",
        "add 1 and 2 and multiply this by 5",
    ],
    "reject": [
        "describe quote and quote",
        "compare quote with quote",
        "what are quote and quote",
        "explain quote in quote",
        "is quote better than quote",
        "ask quote for quote",
        "quote quote",
        "display a message to quote about quote",
        "what is the answer to quote",
        "which is the original tab",
        "list the contents of the file",
        "please help with the document",
        "in the editor inspect the version",
        "read me the document",
    ],
}
examples["visit_restore"] = [
    s + " and " + end
    for s, end in itertools.product(
        examples["visit"],
        (
            "go back",
            "go back to the first view",
            "restore the original selection",
            "return to where you began",
            "reset to the starting tab",
            "return",
            "restore the first option",
            "switch back to the initial view",
        ),
    )
]


def fit():
    rng = random.Random(447)
    idxs = list(range(len(INTENT)))
    candidates = [(i, line) for i, label in enumerate(INTENT) for line in examples[label]]
    data = [
        (i, features(" ".join([p, line, q])))
        for p, (i, line), q in itertools.product(
            ("", "please", "in this window", "now", "could you", "in this app", "here"),
            candidates,
            ("", "for me", "without saving", "in the app"),
        )
    ]
    distinct = len({(i, frozenset(x)) for i, x in data})
    weights = defaultdict(Counter)
    for epoch in range(32):
        rng.shuffle(data)
        changes = 0
        for i, x in data:
            scores = [sum(weights[token][j] for token in x) for j in idxs]
            other = max((j for j in idxs if j != i), key=lambda j: scores[j])
            if scores[i] - scores[other] < 6 or scores[i] < 4:
                changes += 1
                for token in x:
                    weights[token][i] += 1
                    weights[token][other] -= 1
        if not changes:
            break
    model = {
        token: sorted((idx, val) for idx, val in counts.items() if val)
        for token, counts in sorted(weights.items())
        if any(counts.values())
    }
    target = Path(__file__).with_name("weights.json")
    target.write_text(json.dumps(model, separators=(",", ":")) + "\n")
    print(
        json.dumps(
            dict(
                classes=len(INTENT),
                synthetic_examples=len(data),
                unique_feature_sets=distinct,
                epochs=epoch + 1,
                features=len(model),
                nonzero=sum(map(len, model.values())),
                weight_bytes=target.stat().st_size,
            )
        )
    )


if __name__ == "__main__":
    fit()
