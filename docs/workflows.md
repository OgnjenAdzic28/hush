# Repeat a desktop task

Use `hush save Editor rename.hush` after a successful run. Read the saved
steps, replace changing values with quoted parameters and add a final check.
For example, a form with a Title field might use this file.

```text
app Editor
set field "Title" "@{title}"
expect field "Title" = "@{title}"
```

`hush workflows .` lists files and required names in the current folder.
Review a file before running it. It can open apps and make real changes.
Use `hush run rename.hush 'title=December notes'` to replay it in a fresh
session. The usual app limits apply. A failure reports its line and stops.
Earlier actions may already have taken effect. Check the app before retrying.

Parameters occupy a whole final quoted value. Names use letters, numbers
and underscores. Each name needs one argument, even when used several
times. Values may include spaces, quotes and equals signs. Braces are
reserved for kept values and control characters are rejected. Keep secrets
out of command arguments. Use `keep` for values copied from another field.

## File panels on macOS

Use the app's actual opener and the absolute path in one batch. If a
panel is already open on the target document, omit the first step.

```sh
hush act Editor 'click button "Attach"' 'choose-file "/Users/me/Documents/report.pdf"'
hush act Editor 'click button "Export"' 'save-file "/Users/me/Documents/report.pdf"'
```

These steps wait for a native panel and use the file URLs in its column
view. They stop if the panel, directory, exact selection or confirmation
button cannot be verified. A collapsed Save sheet can expand. An existing
destination, symlink at the file name, custom picker, other view mode or
inaccessible folder can stop the batch. Check the reported step before
retrying. The panel closing confirms the UI action. Check the resulting
attachment or file separately when completion matters. An app may still
be exporting or may ask for a format.
