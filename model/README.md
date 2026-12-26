# Local control selection

This experiment runs separately from Hush. It takes a role, a requested label
and the controls from a single window. It returns one reference or abstains.
It has no desktop access. The caller owns window selection, user authorization,
prompt interpretation and checking the effect of each action.

Run from the repository root with Python 3.11 or newer. The standard library
is sufficient.

```sh
scripts/quiet python3 model/train.py > /tmp/hush-weights.json
cmp /tmp/hush-weights.json model/weights.json
scripts/quiet python3 model/test_selector.py
scripts/quiet python3 model/evaluate.py dev
scripts/quiet python3 model/evaluate.py test
```

Training generates 24,000 windows and learns which label endings preserve a
match for each role. An ending needs at least 25 examples and no conflicting
examples. Button examples include native dialog ellipses. The selector checks
the entire normalized label and refuses ambiguous or disabled matches, even
if one duplicate is enabled. For example, asking for Save can match Save…
but cannot select Save As.

Each evaluation prints five rows of 1,000 windows. Half require a choice and
half require abstention. A refusal on a requested choice counts as a miss.
The times cover selection in a warm process, excluding window generation and
any interaction with Hush.

The vocabulary splits hold out nouns. They share the generator, control
types and label conventions. This measures label matching under those
conventions. It cannot measure understanding a goal, navigating an app,
deciding whether a command is safe or finishing a desktop task.
