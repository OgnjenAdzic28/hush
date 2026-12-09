# Cua Driver Bench v2, run quietly with Hush

Cua Driver Bench v2 is the shared benchmark for background computer use: a model drives a tool
layer through real desktop tasks while a user keeps working, and a task passes only if its checker
passes and the user was never disturbed. Its runner is built for a spare Mac or a VM: it puts a
"User activity" window in front that types once a second, parks the pointer and kills apps by
name. Hush's run happens on the owner's own Mac while they work, so `bench/cdb/run.py` keeps what
decides a pass and changes only what would disturb a person.

## Result (9 Dec 2026, macOS 27.2, Hush at main b0c1c1f)

All eight tasks Bench v2 runs in its background condition, three runs each:

| Model | Passed | Undisturbed | Median time | Median turns | Cost, all trials |
|---|---|---|---|---|---|
| Claude Sonnet 5.5 | **21/24 (88%)** | 22/24 | 19.2 s | 10.5 | $3.44 |
| Claude Opus 5.5 | **21/24 (88%)** | 23/24 | 21.2 s | 8.5 | $6.67 |

| Task | Sonnet | Opus | Mean checker score (Sonnet, Opus) |
|---|---|---|---|
| CDB-G02 replan across mail, chat, calendar and Calc | 3/3 | 2/3 | 1, 0.78 |
| CDB-G03 payables across mail, Calc and GnuCash | 0/3 | 1/3 | 0.58, 0.77 |
| CDB-G04 triage with a case tracker, a manual and Chrome | 3/3 | 3/3 | 1, 1 |
| MB-09 reorder a list by drag | 3/3 | 3/3 | 1, 1 |
| IR-01 form through a permission prompt | 3/3 | 3/3 | 1, 1 |
| IR-02 settings under a banner | 3/3 | 3/3 | 1, 1 |
| IR-03 two note edits through a save prompt | 3/3 | 3/3 | 1, 1 |
| IR-04 web sign-up through a cookie overlay | 3/3 | 3/3 | 1, 1 |

Every BenchLab task passed every time, and the two multi-app tasks without GnuCash passed 11 of
12 trials. Opus's one G02 failure ran out of its 45 turns. G03 is still the hard one. Setting a
split's reconcile flag to `y` takes GnuCash's Reconcile window, and the memos and workbook notes
must follow exact templates. Agents got all of it right once in six trials.

All three disturbances came from GnuCash. GTK on macOS brings its app to the front when it opens
a dialog, and Hush hands the front back to the user's app within 20 to 80 ms. No public macOS call
stops another app from activating itself, so Hush can only keep this short.

The G03 rows come from a second set of three runs on the same build. In the first set, a GnuCash
that an earlier trial had left running showed agents that trial's edits instead of the reset book
(#340, fixed in the runner). Raw rows, with the home folder written as `~`, are in
`bench/cdb/results/2026-12-09/`.

While a task's apps open, before the agent starts, each app's window was on the user's screen for
a median of about 20 ms (BenchLab, the mail, chat, calendar and case tracker apps), 41 ms (Chrome),
88 ms (LibreOffice, up to 0.9 s while it loads a document) and 101 ms (GnuCash). Bench v2 scores
disturbance only while the agent works, so these aren't in the table above.

### Earlier: all eight tasks (8 Dec 2026, Hush 0.5.0 with #266)

All eight tasks Bench v2 runs in its background condition, three runs each:

| Model | Passed | Undisturbed | Median time | Median turns | Cost, all trials |
|---|---|---|---|---|---|
| Claude Sonnet 5.5 | **15/24 (62%)** | **24/24** | 13.6 s | 11.5 | $3.04 |
| Claude Haiku 5.5 | **15/24 (62%)** | 23/24 | 25.1 s | 20 | $0.22 |

| Task | Sonnet | Haiku | Mean checker score (Sonnet, Haiku) |
|---|---|---|---|
| CDB-G02 replan across mail, chat, calendar and Calc | 0/3 | 0/3 | 0.60, 0.60 |
| CDB-G03 payables across mail, Calc and GnuCash | 0/3 | 0/3 | 0.45, 0.45 |
| CDB-G04 triage with a case tracker, a manual and Chrome | 0/3 | 0/3 | 0.37, 0.15 |
| MB-09 reorder a list by drag | 3/3 | 3/3 | 1, 1 |
| IR-01 form through a permission prompt | 3/3 | 3/3 | 1, 1 |
| IR-02 settings under a banner | 3/3 | 3/3 | 1, 1 |
| IR-03 two note edits through a save prompt | 3/3 | 3/3 | 1, 1 |
| IR-04 web sign-up through a cookie overlay | 3/3 | 3/3 | 1, 1 |

Every BenchLab task passed every time. No multi-app trial passed: agents got part of the way
(the calendar right but not the workbook, say) and ran out of the 45 turns. Where the turns went
is in "What the run found" below. The one disturbance was a Haiku G03 trial. Raw rows are in
`bench/cdb/results/2026-12-08/`.

### Earlier: the five BenchLab tasks (15 Nov 2026, Hush at main after #64)

The five BenchLab tasks Bench v2 runs in its background condition, three runs each:

| Model | Passed | Undisturbed | Median time | Median turns | Median Hush calls | Cost, all trials |
|---|---|---|---|---|---|---|
| Claude Sonnet 5.5 | **15/15** | **15/15** | **17.8 s** | 8 | 6 | $0.42 |
| Claude Haiku 5.5 | **15/15** | **15/15** | 21.6 s | 14 | 12 | $0.04 |

Per task (Sonnet): MB-09 reorder a list by drag 3/3, IR-01 form through a permission prompt 3/3,
IR-02 settings under a banner 3/3, IR-03 two note edits through a save prompt 3/3, IR-04 web
sign-up through a cookie overlay 3/3. Raw rows are in `bench/cdb/results/`.

For reference, the published Bench v2 background pass rates from 12 Nov 2026 (sources in
`docs/spec.html`, section 13): with Claude Opus 5.5, Aside 95% in a median 22 s and 7 model calls,
cua-driver 45% (35 s, 11), the Codex computer-use plugin 25% (27 s, 9); with Claude Sonnet 5.5,
Aside 93%, cua-driver 57%, the Codex plugin 28%. On the same eight tasks, Hush passed 88% with
both models: ahead of cua-driver and the Codex plugin, and behind Aside. **These are not like for
like**, see below.

## What is the same as Bench v2

- The BenchLab app, built from the bench's own source, and its seeds (the same seed per task and
  run index as every other setup).
- The task briefs (`render_brief.py`), and the checkers (`evaluate.py`), which read BenchLab's own
  state and event log and recompute every expected value from the seed. No model grades anything.
- The system prompt (verbatim), the background paragraph, 360 s and 45 turns per trial, and the
  `claude -p` invocation: the agent gets ToolSearch and the computer-use MCP server only, no
  shell or file tools, no user settings, memory or CLAUDE.md.

## What is different

- **MB-10 and MB-11 are left out**, as Bench v2 does in its background condition: a hover and a
  tooltip follow the real pointer.
- **The `script` tool is off.** Hush's `script` runs AppleScript, and AppleScript's
  `do shell script` is a shell, which an agent used once to read the workbook. The bench offers no
  coding tools, so the run disallows `script`, and every pass is through the GUI alone.
- **The user is real.** No simulated "User activity" window: the owner was working in T3 Code (in
  full screen for most trials, away for much of the 8 Dec run, and working in other apps
  during the 9 Dec G03 runs). Disturbance is measured by
  `bench/cdb/Watch.swift` every 20 ms, from before the apps open: a task app becoming the front
  app, or any of its windows appearing on a display the user can see. A trial counts as
  undisturbed when neither happens while the agent works, as Bench v2 scores it; what happened
  while the apps opened is in each row's `launch_` fields. Pointer and pasteboard changes are logged but can't be told apart from the user's own.
  The background paragraph drops the simulated window's title.
- **The apps start in Hush's lane.** The runner opens every task app in the background
  (`open -j -g`, not as a child process, which activates itself) and runs `lane` on it from an
  MCP session of its own before the agent starts, so its windows are never on the user's screen
  while the agent works. The agent can see them and act on them all the same. How long each app
  is in sight while it opens is under the 9 Dec result. LibreOffice and Chrome take focus as they
  open, and Hush hands it back to the user's app. Windows the apps open next (LibreOffice's
  Welcome dialog, GnuCash's Tip of the Day) are laned too.
- **The bench has its own Hush host** (its own `TMPDIR`). The owner's agents run another build,
  and a host restarts when a different build connects; a fresh host counts every app already
  running as the user's.
- **The multi-app tasks use the bench's own adapter** (`cdb_adapter.py`) for reset, brief and
  evaluator, unchanged.
- **Three launch changes to BenchLab** (`bench/cdb/build_benchlab.sh`; task logic untouched):
  its window opens behind the user's apps instead of in front, it is made its app's main window
  without activating anything, and when Doorman hides it, it shows itself again without
  activating. Each works around a limit found during the run:
  - A window an app orders while hidden stays off screen after it unhides, and Hush's lane can't
    show an app that was hidden before its first window appeared (#62). Doorman hides every app
    an agent launches, as soon as it launches.
  - When the user is in a full-screen app, a new window opens on another Space, where
    Accessibility reaches a window no one asked about yet only as its app's main window.
- **Hush, not one of the bench's arms.** Hush's MCP server is the tool layer (`hush mcp`, six
  tools, 768 tokens of definitions).

## What the run found and fixed

- **No drag step** (#63, fixed in #64). MB-09 failed in the first run because `act` couldn't drag.
  The agent tried `drag i2 i1` and never found `timeline`. With `drag REF to REF` it passes 3/3.
  The same fix taught diffs to report reordered elements: before it, a successful drag came back
  as "no change".
- **Hidden at launch** (#62, since fixed). See above.

On 8 Dec:

- **An app that activates itself was taken for the user's** (#265, fixed in #266). LibreOffice
  and some Electron apps activate as they open; Hush counted that as the user switching to them,
  so `lane` refused them. A switch now counts only after hardware input.
- **`set` doesn't stick in web text fields** (#267, open). Electron and Chrome inputs revert
  `set`, up to eight times in one trial: the biggest use of turns in G02 and G04.
- **Keyboard refused as "the user is in Chrome"** (#268, open) after an agent's app made itself
  the front process while the user was away.
- **Unknown key names** (#269, open): `Page_Down`, `asterisk`.
- **GnuCash shows little to Accessibility** (#270, open): agents took 18 to 27 screenshots per
  G03 trial.

On 9 Dec:

- **Apps showed while they opened** (#330, #334). Hush made the lane display only once an app's
  first window appeared, which took a second, and apps showed themselves again after Hush hid
  them. The display is now made as the app starts, and Hush watches the window server every
  10 ms while it starts and hides the app whenever one of its windows is on the user's screen.
- **A typed spreadsheet row went into one cell** (#332). Tab and newline were inserted as
  characters, and a newline ending the text was trimmed. They are now pressed as keys.
- **Every `act` was 30 ms slower** than the November build (#336), from a window read that #250
  added. `act` now skips it when the app has reported nothing since the last read.
- **LibreOffice's Name Box lost its ref** after each jump (#338).
- **`key delete` opened LibreOffice's Delete Contents dialog** (#342). It now means Forward
  Delete, as Playwright, pyautogui and X11 name it.

## Reproduce

```sh
bench/cdb/build_benchlab.sh <cua>/libs/cua-driver-bench/automated-eval/macos_bench <build>
swiftc -O bench/cdb/Watch.swift -o <watch>
cargo build --release
python3 bench/cdb/run.py --bench <cua>/libs/cua-driver-bench/automated-eval/macos_bench \
  --build <build> --watch <watch> --runs 3 [--model claude-haiku-5-5]
```

The multi-app tasks also need `brew install --cask libreoffice gnucash`, Google Chrome, Node 22
and `npm ci` (then `node node_modules/electron/install.js`) in each Electron app of the task pack.
It needs Accessibility for the process running it, `claude` logged in, and no BenchLab running.
