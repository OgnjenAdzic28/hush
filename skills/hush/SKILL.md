---
name: hush
description: Use when the user asks you to open, go to, interact with or use a desktop app and do something in it (Calculator, Mail, Notes, Finder, settings, a spreadsheet, an editor, a chat app, an IDE, a game), to read an app's window, click, type, pick menus or fill in forms in it, to check a page in a real browser window, or to test or demo a desktop app. Also use it when the user says "computer use" or asks for something done on their computer. Load it before any other computer-use tool, and before deciding an app task would take over the screen.
---

# Hush: computer use for agents

Hush reads an app's window as text and acts on it in the background. The user keeps working in
front; nothing comes to the front, the pointer doesn't move, the clipboard isn't touched. Every
command answers as soon as the app has settled, so there is nothing to sleep for. Hush runs on
macOS and Linux, with Windows next.

## Start with the task

Group the authorized steps you already know. Use `hush plan` for up to eight predictable
changes in one running app when you can name the exact window, native controls and results.
For example, update a draft only if the title still has its earlier value.

```sh
hush plan Editor --window "Draft" 'set field "Title" "Q4" from "Q3"' 'set checkbox "Wrap" on'
```

A plan can also `select tab "Details"`, `select radio "List"`, `select row "Overview"` or
`click button "Next" expect field "Page" = "2"`. Hush resolves each name on the
current screen, checks each result and returns the final outline. Keep field and toggle
assignments visible for the final check. A verified step may already have been satisfied.
Use a row's exact native name. Selecting a row may open an item.
Check that the result proves the whole task.

If a plan stops, earlier changes remain and the last action may have run. Observe again
with `--full`. Send only what remains after checking the new state. Never repeat an
uncertain press or grant confirmation through a plan.

Use `hush act` for refs, keys, other gestures, transitions to another window or a batch
whose effects you will check yourself. Use `act --full` for the final outline.
Read an unfamiliar app with `hush observe APP`. Use `hush apps QUERY` for discovery or
permission troubleshooting. Check the target before any consequential action.

When the app is already running, `hush observe APP --native --full` reads just its
accessibility tree. It skips pixel labels and never starts the app. Use a PID to
identify the process and `--window` with the exact title to identify a window.
For one exact native action, use `hush act APP --native --window "Draft" --full`
with a step like `'click button "Preview"'`, `'click checkbox "Wrap"'` or
`'set-exact field "Title" "Quarterly results"'`. Check the outcome before continuing.
If controls are missing, inspect the running app again with an ordinary full read.
Check `hush --help` first. Older CLIs ignore unknown flags.

For repeated work, `hush workflows DIR` lists saved tasks and parameters.
Review the file, then use `hush run DIR/rename.hush 'title=Q4'`. To make one,
use `hush save` and replace a changing final quoted value with `"@{title}"`.
Add an `expect` line for the result. On failure, check which steps already ran.

If `hush` isn't on PATH, ask the user to install it:

```sh
curl -fsSL https://raw.githubusercontent.com/OgnjenAdzic28/hush/main/install.sh | sh
```

If a command says it lacks Accessibility or Screen Recording, ask the user to grant it to the app
running you, in System Settings > Privacy & Security. On Linux, if it says Xvfb, ffmpeg or the
accessibility bus is missing, ask the user to run `hush setup`, which says what to install. If it says it is inside a sandbox, ask the
user to run `hush setup` or let `hush` run outside your sandbox. Don't try to work around either.

## Exploring an unfamiliar app

1. **Find the app.** `hush apps notes`. Use the name it prints.
2. **Read it.** `hush observe Notes`. One line per element, each with a ref (`b3` button, `t1`
   text field, `r4` row...). If the app isn't running, this starts it in the background first;
   don't use `open`, which can bring it to the front.

   ```text
   # Notes · window "Notes" 1100x700 · focus t2
   b1 button "New Note"
   t1 search field "Search"
   r4 row "Groceries"
   t2 textarea = "milk, eggs" (10 chars)
   ```

3. **Act in a batch.** Use a checked plan as above when each outcome is predictable.
   For other actions, `act` runs the steps in order and stops at the first failure.

   ```sh
   hush act Notes 'click b1' 'type t2 "Call the dentist"' 'key cmd+s'
   ```

   Put each step in single quotes and text inside it in double quotes, as above. Escaped quotes
   (`"type t2 \"Hi\""`) make some harnesses, Codex among them, run the command in their sandbox,
   where Hush can't work.

   The reply is only what changed (`+` added, `-` removed, `~` changed), so read it instead of
   observing again. It also shows what each step showed that a later step replaced, so one call
   can open and read several items in turn: `'click row "Mon"' 'click row "Tue"' 'click row "Wed"'`. When a step opens a new window (`key cmd+n`, a dialog), the steps after it
   run there and the reply says so, unless you named a window with `--window`.
4. **Repeat** from the reply. `hush observe Notes` again returns only changes since your last
   read; `--full` gives the whole outline.

Refs stay valid across calls while the element exists. Shell commands normally share a session per app.
For a private clipboard across apps, export a unique `HUSH_SESSION` (for example,
`export HUSH_SESSION="invoice-$$"`) before observing. Use `keep total t3` then
`set t1 "{total}"` in another app. Check the source again after a host restart or
ten idle minutes, since missing names stay literal. Use `hush end-session` and
`unset HUSH_SESSION` when finished. Use separate names for parallel agents.
A name separates jobs, it does not protect against other processes run by the same user.

Anywhere a step takes a ref, it also takes the element as its outline line shows it:
`click button "Save"`, `type field "Name" "Ada"`, `wait sheet "Saved"`. Hush finds it in the
window when the step runs, so a batch can act on a window you haven't observed, or on what an
earlier step opened. The name matches exactly, then ignoring case, then as part of the name.
When several match, add which one: `button[2] "OK"`, or `field[1]` for an unnamed field.

The outline lists fields a web page has scrolled out of view, so set them directly instead of
scrolling to find them. In a spreadsheet, name a cell by its address, even one out of view:
`set field "A8" "42"`.

## Steps

| Step | Use |
|---|---|
| `click REF` / `click X,Y` | press a button, row, link; X,Y are window points |
| `double REF`, `right REF` | double click, right click |
| `type [REF] TEXT` | type into a field (or the focused one); quote text with spaces |
| `set REF VALUE` | set a field, slider or checkbox directly; faster than typing |
| `key COMBO [xN]` | `enter`, `cmd+s`, `shift+tab`, `down x3` |
| `menu A > B` | a menu bar command: `menu File > Export…` |
| `pick REF OPTION` | choose from a popup or combo box |
| `select REF`, `focus REF`, `show REF` | select a row, focus a field, scroll it into view |
| `scroll REF up\|down\|left\|right [N]` | scroll a list or page |
| `hover REF` or `hover X,Y` | post a move without pressing. Use wait to check for delayed menus. Some apps only react to the real pointer |
| `select-text REF TEXT`, `paste REF TEXT` | on Mac, select a unique passage or insert text at the selection without touching the clipboard |
| `drag A to B` | refs or X,Y; dragging onto a ref takes its place in a list |
| `wait REF`, `wait gone REF`, `wait text "T"` | wait for something to appear or go (default 5 s; add `within 30s` for longer) |
| `ask [until COND] [within 5m]` | hand the window to the user (sign-in, captcha, 2FA, payment) and wait till they're done. First tell them in chat what you need and to switch to the app; Hush won't bring it forward |
| `keep NAME REF`, then `{NAME}` | carry a value to a later step in any app (`type t1 "{total}"`) without reading it yourself or touching the clipboard |
| `wait change [REF] within 10m` | sleep until the window (or that element) changes: a reply arrives, a build ends, a dialog opens. Returns what changed |
| `choose-file "/absolute/file"`, `save-file "/absolute/new-file"` | macOS native column view. Put after the opener in the same batch. Waits for the panel, checks the path and presses its action. Refuses overwrites. Verify the app result |
| `wait-dialog` | after opening a prompt, wait for its attached sheet or unique new dialog, even if it never becomes main |
| `if-present button "Dismiss" then click button "Dismiss"` | check the exact name now and skip if absent. Use only for known optional controls |
| `lane`, `unlane` | move the window off screen, where it still renders and takes input; put it back. In an app the user is using, `lane` opens your own window of it there instead, and the steps after it run in that window. You rarely need it: a window the user can't see (covered by others, minimized, or in a hidden app) goes there by itself when a step needs it, and comes back when the user switches to its app |

## The other commands

- **Scriptable apps** (Finder, Mail, Music, Safari, most Apple apps): write the whole script,
  `tell` included: `hush script Finder 'tell application "Finder" to get name of startup disk'`.
  One AppleScript line often replaces many clicks. `--js` for JXA.
- **Linux**: open apps with `hush observe APP`, which starts them on Hush's hidden display. Keys,
  pointer clicks, `see`, `timeline` and `record` only work on apps started that way. Apps the user
  already had open take `click`, `set`, `type`, `select` and `menu` on refs. `script` is macOS only.
- **Menus**: `hush observe Xcode --menus` lists every command with its shortcut.
- **Big windows**: long parts are folded. Open one with `hush observe Mail --focus e7`.
- **Pixels**: `hush see Preview --out shot.jpg` (or `--ref v2` for one element). Only for what the
  outline can't show: canvases, images, video, charts. Apps that draw their own interface (games,
  some Electron apps) also show labels read from pixels as `v` refs; click or drag them like any
  ref.
- **Timing**: `hush timeline APP` plays keys and pointer events on a millisecond schedule (music,
  games, holds). Plan the whole sequence, then send it once, one event per line, `-` to read
  stdin:

  ```sh
  printf '0 tap a\n120 tap s\n240 down 400,300\n300 move 420,300\n360 up 420,300\n' \
    | hush timeline Piano -
  ```

- **Recording a demo**: `hush record APP`, act, then `hush record APP --stop --out demo.mp4`.

## Tests

To test a desktop app, write a `.hush` file: an `app NAME` line, steps as in `act`, and
`expect` lines that check the window. Name elements as the outline shows them, never by ref
(refs only work in your session):

```text
app Notes
click button "New Note"
type textarea[1] "Groceries"
expect text "Groceries"
expect field "Title" = "Groceries"
expect gone sheet "Untitled"
```

Run it with `hush test notes.hush` (or a folder of them). Each file runs in a fresh session and
stops at its first failure with what the window shows instead; the outline and a picture of the
failure are in `hush-results/`, plus a movie with `--record`. `window "Title"` switches to another
window of the app. `expect` takes what `wait` takes, plus `ELEMENT = VALUE`.

To write a test from a run, do the task once with `hush act`, then `hush save APP FILE`: it writes
every step since the last save with refs turned into locators. Read the file, add `expect` lines
for what should be true, and run it.

## Good habits

- Use the result of `act` directly. Look again only if you need new information.
- Batch. Five steps in one `act` is one round trip; five calls is five.
- Prefer `set` over `type` for fields, `menu` over hunting for buttons, `script` for apps that
  have a dictionary.
- When the user asks to see what you see in an app, call `see` with `view: true` (or
  `hush view APP`) and give them the page it writes.
- Use `wait` for slow things (a sheet, a download, a page load) instead of sleeping.
- Some commands only work on the app in front, so in the background they say "disabled right now"
  (TextEdit's Format > Bold, say). Use the app's AppleScript for those when it has one:
  `set font of paragraph 1 of text of front document to "Helvetica-Bold"`.
- Never activate or raise an app to make something work. If Hush can't do it in the background, it
  says so; report that.
- If Hush says an app is off limits or read-only, the user set that in Hush's limits. Tell them
  what you needed; don't reach the app another way (`osascript`, `open`, keystrokes). While the
  user has limits, `script` is off; use `observe` and `act`.
- If Hush says the user wants to be asked before a press (Send, Delete, Buy), ask them in the chat
  and wait for a yes. Only then send the same step with `confirm ` in front (`confirm click b3`).
  Never add `confirm` on your own.
- If Hush says another agent is acting on a window, don't wait in a loop: open your own window of
  the app (menu File > New Window) and act there, or do other work first. It frees 20 s after
  their last step.
- If a reply says an element only goes back and forth between values, repeating the step won't
  give it another one: try a different control or step.
- If an app "isn't responding", it is stuck, not slow: tell the user rather than retrying in a
  loop.

## From MCP instead

`hush mcp` serves the same commands as MCP tools (`apps`, `observe`, `act`, `timeline`, `script`,
`see`, `record`) for harnesses that prefer it. The habits above apply unchanged.
