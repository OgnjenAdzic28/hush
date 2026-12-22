# Edit fields and spreadsheet cells with MCP

Call `observe` to read the window. In `act`, each item in `steps` can be a
command string or an object with two strings, `field` and `value`. Use the
exact field name from the outline or a spreadsheet cell address on the
active sheet. Check the sheet before editing.

```json
{
  "app": "LibreOffice",
  "steps": [
    {"field": "B3", "value": "Pencils"},
    {"field": "C3", "value": "12"}
  ]
}
```

On a form, you can mix direct edits with other actions in order.

```json
{
  "app": "Example",
  "steps": [
    {"field": "Title", "value": "Draft"},
    "click button \"Preview\""
  ]
}
```

Names are case sensitive. A field named `Email address` won't match `Email`.
If two fields share a name, use a current ref with a command such as
`set t2 Draft`. Existing command strings still work. Keep numbers in strings
and use `""` to clear a field. Braces in an object are literal. The target
app may interpret numbers, dates and formulas.

Hush checks the whole batch for syntax before it starts. It looks up each
field when the edit runs. A missing or ambiguous target stops the batch.
Earlier changes can persist. Read the completed step count and the returned
changes before continuing. Verify the resulting values before saving, and
avoid replaying completed actions.
