# Local control selection

This experiment runs separately from Hush. It takes a role, a requested label
and the controls from a single window. It returns one reference or abstains.
It has no desktop access. The caller owns window selection, user authorization,
prompt interpretation and checking the effect of each action.

## Standalone planner

Build a single offline Python archive in a fresh location. It needs Python
3.11 or later with the standard library. The build leaves existing files
alone. It never connects to Hush.

```sh
out="$(mktemp -d)/hush-local.pyz"
scripts/quiet python3 model/bundle.py "$out"
scripts/quiet python3 "$out" --demo
scripts/quiet python3 model/test_bundle.py
```

Keep `python3 "$out"` running for repeated requests. Write one UTF-8 JSON
object per line on standard input. Each reply is one line, in order.
Combine `instruction` with exactly one of the following fields.

| Field | Input | Reply |
|---|---|---|
| `controls` | A complete list of current named controls | One suggested action |
| `observation` | One full Hush outline | One suggested action |
| `observations` | Full outlines with distinct titles | A list of sections in request order |

Pass `--example` to see a request spanning two windows. The planner replies
`null` on an invalid or unresolved request. A proposal grants no permission
to act. Verify app, window, label and current state before each step and
check the result afterwards.

The builder runs the trained tagger on every supported instruction pattern
and role. It stores the resulting decisions, including refusals. Rebuild
after training. Labels, references and quoted values are bound separately
for each request. The archive omits the training code and does not expose
the lower level token model.

## Training and evaluating the selector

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

## Interpreting one instruction

The command model takes a short English instruction after the caller has
matched the control to a unique target. Mark that control with its role,
and pass a quoted value as one token. The following example runs offline.

```sh
echo '["set", {"text":"Destination","role":"field"}, "to", {"text":"Lake Mead","quoted":true}]' | scripts/quiet python3 -m model.commands
```

The result is a proposed operation, a zero-based index into the input tokens
and an optional value. The example returns SET, 1 and Lake Mead. A null result
means the model abstained. REFUSE expresses the user's intent to decline a
request. It has no target. Neither result confirms an action succeeded.

| Input role | Possible operations |
| --- | --- |
| field | SET |
| picker | PICK |
| button | CLICK |
| toggle | ON, OFF |
| row | CLICK, OPEN |
| area | UP, DOWN, LEFT, RIGHT |

An averaged structured perceptron learns from generated sentences. Viterbi
decoding restricts the operation at each token to its role. Values come
from one contiguous span of the request. Quoted strings retain their exact
contents. Unquoted words in a value are joined with a single space.

Specify a direction when scrolling and a desired state for a toggle. A
bare toggle name or `click` alone cannot specify its final state. The
model also abstains on unknown words outside a value in a field or picker
instruction. Quote literal text that could be read as a negation. The CLI
returns one JSON answer per input line, including null for a malformed request.

The caller owns parsing multi-step requests, scoping controls, checking
permissions and verifying results. Treat every prediction as untrusted.
This experiment cannot authorize a click or a text edit. It does not launch
apps or invoke Hush.

The following commands reproduce the checked-in parameters and run the
tests. Training uses only the synthetic grammar in this directory.

```sh
scripts/quiet python3 -m model.commands.train
scripts/quiet python3 -m unittest model.commands.test_commands
```

## Connecting an instruction to a window

Pass a short English instruction and all the labeled controls in scope. The
caller no longer needs to mark a target. This example proposes setting
`e8` to `Lake Mead`.

```sh
echo '{"instruction":"Set Region to \"Lake Mead\"","controls":[{"ref":"e3","role":"field","label":"Region code"},{"ref":"e8","role":"field","label":"Region (required)"}]}' | scripts/quiet python3 model/suggest.py
scripts/quiet python3 model/test_suggest.py
```

Use double quotes around a value. Quote the whole label too if it contains
a question or words like `or` or `not`. Each quoted string follows JSON
escaping. The supported roles are `field`, `popup`, `button`, `link`, `row`,
`checkbox` and `area`. Areas require an exact normalized name. Set
`"enabled":false` on disabled controls and keep them in the window so they
can rule out ambiguous matches.

The training phrases constrain where the label can begin and end. The
selector checks the label against the current window on every request.
The command model predicts the operation once per phrase and role. The
cache contains only grammar words, placeholders and decisions. Each
response uses the current reference and copies the current quoted value.
Unknown instructions, bare names, duplicate references and competing
interpretations can produce `null`. This entry point only proposes operations
with a reference. It cannot tell whether an action is authorized or safe to
execute.

## Reading a Hush observation

Give the model one fresh, full window on standard input. This example
uses a recorded observation and proposes a click on `b1`.

```sh
scripts/quiet python3 model/outline.py 'Click Increment' <<'WINDOW'
# Example · window "First target" 420x322
e1 window "First target"
  b1 button "Increment"
  e2 text "Count 0"
  t1 field "Name" = ""
  c1 checkbox "Agree" = off
WINDOW
scripts/quiet python3 model/test_outline.py
```

In a long running client, call `propose(instruction, observation)` from
`outline.py` with the text of `hush observe APP --full`. The command line
example is for non-sensitive instructions. Keep private inputs out of
process arguments.

Only labeled controls can supply a target. Menu hints, OCR text and
field values cannot supply instructions. A sheet or dialog limits the
scope to its contents. A disabled or busy group blocks its descendants.
The reader accepts the launch, current window and other open window
notes that precede an observation. It declines a warning about a newer
window blocking the current one. An elision, a delta or an ambiguous
modal can also produce `null`.

The observation format cannot prove that a window is current, that a
control is unique outside the visible tree or that the action is allowed.
Treat both inputs as untrusted. The caller must check the app, window,
target, requested effect and actual result. Never turn a proposal into a
shell command.

## Planning across windows

A caller can resolve a short request against several full observations in
one pass. Supply a JSON object on each line of standard input. Here the
editor and the preview both have a Title field.

```sh
scripts/quiet python3 model/plan.py <<'REQUEST'
{"instruction":"In \"Preview\"\nCheck Guides\nIn \"Editor\"\nSet Title to \"Lake Mead\"","observations":["# Draft · window \"Editor\" 420x322\ne1 window \"Editor\"\n  t1 field \"Title\" = \"\"","# View · window \"Preview\" 420x322\ne1 window \"Preview\"\n  t1 field \"Title\" = \"\"\n  c1 checkbox \"Guides\" = off"]}
REQUEST
scripts/quiet python3 model/test_plan.py
```

Start each section with `In "window title"` on a line of its own. The title
must match exactly and occur once among the supplied windows. Use each
window once, then one line per distinct control. The planner accepts text
assignments, explicit on or off requests and a final click in each section.
It returns `null` for the entire request if it cannot resolve a step.

The example proposes `ON` for `c1` at index 1, followed by `SET` for `t1`
at index 0. Each index belongs to the original observations array. Keep the
app and window identities alongside that array. A title alone cannot
establish ownership. Hush can clip a title or replace a tab with a space.

These are proposals. Refresh and validate the target before each action.
Check the current state of a toggle before clicking it. Stop and replan if
the view changes. Verify the intended effect independently. Planning all
sections at once provides no rollback for actions the caller performs.

## Hush Voice

For a viewer with a named Zoom or Page field and the corresponding buttons,
try a local view change. Enable Voice's existing context read for a single app
and pass the absolute path to the planner from the repository root.

```sh
PYTHONPATH=voice python3 -m hush_voice --allow Viewer --context --planner "$PWD/model/voice_planner.py"
```

Replace Viewer with the allowed app name. This example accepts typed requests
such as "Zoom in" and retains manual review. The executable handles Zoom In,
Zoom Out, Next Page and Previous Page. It asks for help if it cannot verify
the change in the same window. It has no app access of its own.

An embedding that already runs Voice can keep the selector in memory. With
`model` and `voice` on the Python import path, pass
`planner=local_first(agent.plan)` to `hush_voice.driver.Runner` after importing
`local_first` from `voice_planner`. Other requests go to the existing agent.
A host that supplies speech drafts can request a tentative view change after
the speaker starts a separate edit. Voice still decides whether to act.
