# Short plans

Use `plan` when you know the order of actions and what each one should change. An agent can
send up to eight steps in one call. Hush runs them locally, without calling a model.

For example, read a form, then update two fields only if the first still says “Draft”.

```sh
hush observe Editor --full
hush plan Editor --window 'New project' \
  'set field "Name" "Demo" from "Draft"' \
  'set field "Owner" "Ada"'
```

The MCP tool takes the same strings.

```json
{
  "app": "Editor",
  "window": "New project",
  "steps": [
    "select tab \"Details\"",
    "set checkbox \"Show preview\" on"
  ]
}
```

| Step | What Hush checks |
| --- | --- |
| `set field "Name" "Ada"` | The exact value. A search control uses `search` instead of `field`. |
| `set field right-of text "Project" "Demo" from ""` | An unnamed field beside that exact text. A `button` can also label a field. |
| `set checkbox "Wrap" off` | The requested on or off state. Also works with `switch`. |
| `select radio "List"` | The selected option. Also works with `tab`. |
| `select row "Overview"` | The named row reports that it is selected. A check mark alone is insufficient. |
| `click button "Next" expect field "Page" = "2"` | The expected value appears after the press. |
| `click button "Details" expect text "Summary"` | A newly visible named element. |
| `click button "Preview" expect window "Preview"` | The same window takes the predicted new title. |

Use one exact running app name, bundle ID or PID and the full title of its main window.
When the title changes briefly during an action, Hush waits for the expected title
on the original window. A plan made entirely of tab, radio or row selections may also
follow a title change when the same native control stays selected on that window.
A replacement with the same title requires a new observation
before continuing in that session. A plan never follows a newly opened window.

Use `select row` for a row with a unique native name. Check the final selection.
An app may open an item or change the view when selecting it. A row that only
has a label drawn inside it may need inspection after an ordinary `act` instead.

Names and values are literal. Escape double quotes and backslashes with a backslash.
A field edit may end in `from "Old value"` to protect against overwriting another edit.
If the field has no name, use `right-of` only when the field is directly beside
the named text or button in the same group. Hush checks the native bounds on each
read and refuses ambiguous or obstructed rows. The old value is required for these
edits. Hush never presses the label button.

A control already in the requested state needs no action. A button whose evidence is
already present stops the plan. The plan cannot grant confirmation for protected actions.

Hush checks the syntax of every step before starting. It resolves controls one at a time,
so the second step can name something the first reveals. It checks each effect from a
fresh native read, then checks all field and toggle assignments together in the final view.
Assign each such control once and keep it visible through the end of the plan.
The response includes the final outline and the number of steps already satisfied.

**If a step fails, earlier changes remain.** Check the reported step number. A dispatch
or verification failure means the action may have run. Read the window again and plan
only the remaining work. Never repeat a press on the strength of a missing receipt.

Use `act` for other commands, a window switch, or a batch whose effects you will
interpret yourself. Neither route can infer whether a visible change proves that a
larger task succeeded. For example, a new title alone cannot prove that a file was saved.
