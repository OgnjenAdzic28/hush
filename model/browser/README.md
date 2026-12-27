# Ranking controls for one browser step

A planner can give this offline model a short instruction and the visible
controls on the current page. It returns a ranked list of references. The
caller checks the suggestion against the current page and decides whether
to act. The model has no connection to Hush, Aside, the OS or a browser.

Run this example from the model directory with Python 3.11 or newer.
Inference uses the standard library.

```python
from browser import rank
from windows import Control

controls = (
    Control("e7", "link", "Destination"),
    Control("e8", "textbox", "Destination"),
)
print(rank("Enter destination", controls))
```

Use a complete snapshot from one page. Pass `used=frozenset({"e8"})` only
for controls already tried in that snapshot. Discard the set on navigation.
The scores are comparable only within one request. Identical evidence can
tie. The input order breaks ties for display. An absent or ambiguous target
can still produce a ranking. Never use a score as permission to act.

Disabled or unnamed controls stay in the input for context and are excluded
from the suggestions. Empty or duplicate references and unknown used
references invalidate the entire ranking.

## Reproduction

Training needs NumPy and SciPy. I used NumPy 2.5.5 and SciPy 1.18.1.
Use a local copy of the [public Aside recordings](https://github.com/at-inc/aside-benchmarks/tree/7cde728f6af4ba10065fc9e0557762d0e156d3dd)
at that revision. Leave the recordings outside the Hush checkout. The
importer reads published text as data and never runs the recorded commands.

```sh
cd model
../scripts/quiet python3 -m unittest browser.test_model
out="$(mktemp -d)"
../scripts/quiet python3 -m browser.train "$ASIDE_RECORDINGS" > "$out/weights.json"
cmp "$out/weights.json" browser/weights.json
../scripts/quiet python3 -m browser.train --evaluate "$ASIDE_RECORDINGS"
```

The examples pair a recorded step description with a locator on the
preceding page snapshot. They cover BU Bench v1, Online-Mind2Web and
Odysseys. They exclude sessions that failed, failed calls, unseen targets,
and some sensitive labels. A successful session can still contain wrong
turns. Screens from the same starting domain stay in one split. Shared
pages reached later can still occur in both splits.

The fit gives each demonstrated screen its own softmax. It learns how label
matches, control roles and previous choices affect the next selection.
The shipped weights use all 1,657 eligible decisions in the public recordings.
For evaluation, `--evaluate` trains a separate model on 1,067 decisions and
scores it on 590 decisions from held-out starting domains. It counts ties and
empty results as misses. That score applies only to the separate model. It
measures recovery of one recorded choice given a step. Planning and task
completion require separate tests.

[Source license](ASIDE-LICENSE)
