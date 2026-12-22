# Cua Driver Bench v2, run quietly with Hush

Cua Driver Bench v2 is the shared benchmark for background computer use: a model drives a tool
layer through real desktop tasks while a user keeps working, and a task passes only if its checker
passes and the user was never disturbed. Its runner is built for a spare Mac or a VM: it puts a
"User activity" window in front that types once a second, parks the pointer and kills apps by
name. Hush's run happens on the owner's own Mac while they work, so `bench/cdb/run.py` keeps what
decides a pass and changes only what would disturb a person.

## Result: 100% with Claude Opus 5.5 (10 Dec 2026, macOS 27.2, Hush at main that day)

These historical scores used the original Claude turn limit. The current
runner also caps tool calls and requires a successful agent exit. Some earlier
passes used more than 45 calls. Rerun both agents with the same version for a
direct comparison.

All eight tasks Bench v2 runs in its background condition, three runs each:

| Model | Passed | Undisturbed | Median time | Median turns | Cost, all trials |
|---|---|---|---|---|---|
| Claude Opus 5.5 | **24/24 (100%)** | **24/24** | 22.2 s | 8.5 | $6.00 |

| Task | Passed | Median time |
|---|---|---|
| CDB-G02 replan across mail, chat, calendar and Calc | 3/3 | 115 s |
| CDB-G03 payables across mail, Calc and GnuCash | 3/3 | 161 s |
| CDB-G04 triage with a case tracker, a manual and Chrome | 3/3 | 125 s |
| MB-09 reorder a list by drag | 3/3 | 20.7 s |
| IR-01 form through a permission prompt | 3/3 | 16.8 s |
| IR-02 settings under a banner | 3/3 | 10.6 s |
| IR-03 two note edits through a save prompt | 3/3 | 17.7 s |
| IR-04 web sign-up through a cookie overlay | 3/3 | 25.4 s |

Every trial passed its checker, and no trial disturbed the user: no task app came to the front
and no task window showed on their screen while the agent worked. Hush peaked at 36% of one core
and 163 MB.

With the smaller models, in the two full runs since (10 and 11 Dec, the same eight tasks, three
runs each), Claude Sonnet 5.5 passed 21 to 22 of 24 in a median 15 s per task, and Claude Haiku
5.5 passed 19 to 20 of 24 for $0.29 a run. All 96 of those trials were undisturbed.

Later on 11 Dec, with three fixes to how Hush reads and drives apps (a web page's fields
scrolled out of view are listed, `act` reports what each step showed, and a step can name a
spreadsheet cell out of view), Sonnet passed 22 of 24 in a median 12 s and Haiku 21 of 24 for
$0.27, all 48 undisturbed. Haiku now passes G02 every time; its G03 misses are wording the brief
doesn't allow (its own evidence text, words added to the memo template), with every value entered
as it meant. Rows: `bench/cdb/results/2026-12-11-climb/`.

Raw rows, with the home folder written as `~`, are in `bench/cdb/results/2026-12-10/` and
`bench/cdb/results/2026-12-11/`; earlier runs are next to them.

### Next to the published results

The published Bench v2 background pass rates from 12 Nov 2026 (sources in `docs/spec.html`,
section 13), with Claude Opus 5.5:

| Tool layer | Passed |
|---|---|
| **Hush** | **100%** |
| Aside | 95% |
| cua-driver | 45% |
| Codex computer-use plugin | 25% |

Hush's run is on the owner's own Mac rather than the bench's VM setup, so the setups differ in
the ways listed below.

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
- **The user is real.** No simulated "User activity" window: the runs happen on the owner's own
  Mac, with their apps open, and they were often working on it. Disturbance is measured by
  `bench/cdb/Watch.swift` every 20 ms, from before the apps open: a task app becoming the front
  app, or any of its windows appearing on a display the user can see. A trial counts as
  undisturbed when neither happens while the agent works, as Bench v2 scores it; what happened
  while the apps opened is in each row's `launch_` fields. Pointer and pasteboard changes are logged but can't be told apart from the user's own.
  The background paragraph drops the simulated window's title.
- **The apps start in Hush's lane.** The runner opens every task app in the background
  (`open -j -g`, not as a child process, which activates itself) and runs `lane` on it from an
  MCP session of its own before the agent starts, so its windows are never on the user's screen
  while the agent works. The agent can see them and act on them all the same. LibreOffice and Chrome take focus as they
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
It needs Accessibility for the process running it, the selected agent ready, and no BenchLab running.

## Compare agents

Use a fresh output directory for each comparison. Keep the same task IDs, run
indices, Hush build and evaluator. Compare the saved briefs and seeds before
comparing scores. Run one trial at a time on a disposable desktop. Agents may
consume provider allowance. A missing price in a result means the provider did
not report a cost.

* For Claude, supply the model ID with `--model`. Claude still has its native
  turn limit. The runner also rejects a result with more tool calls than the
  task allows, even when Claude groups several calls in one turn.
* For signed-in Codex, use `--model gpt-6.3-astra --effort medium` and
  Python 3.11 or newer. The benchmark sets the reasoning effort for this
  thread only. Use `low` to reproduce the earlier setting. Voice keeps its
  own settings.
* For another agent, use `--agent /absolute/path/to/agent --model provider/model`
  with Python 3.11 or newer. The bridge runs the executable directly. Only use
  a trusted program configured with its own tools disabled. It runs as you
  and can use its own network access. Use synthetic data when testing a hosted
  model. The executable must confirm the actual model on every message.

Each row keeps the native count in `turns` and the number of tool calls in
`calls_used`. A batch counts as one call. Discovery counts too. The driver
preserves the original timeout and rejects partial results on provider errors.
For Codex and external agents, inspect `stream.jsonl` to distinguish a tool
request, the Hush reply and delivery to the agent. `timeout_stage` identifies
where the run expired. An interrupted write is never automatically repeated.

### Connect another agent

The runner does not forward provider secrets from your environment. Use a
trusted wrapper with its own credential store if the service needs one.

The bridge writes one JSON object per line to the executable's standard input.
The first object contains `type: "start"`, `model`, the unchanged `system` and
`prompt`, and `tools` with each tool's name, description and input schema.
Send one call at a time on standard output and flush every line. Write diagnostics
to standard error. A call and its reply look like this.

```json
{"type":"call","model":"provider/model","tool":"hush_observe","arguments":{"app":"Example"}}
{"type":"reply","result":{"content":[{"type":"text","text":"t1 field Title"}]}}
```

Replies use MCP content blocks, including images and tool errors. On completion,
send the final answer and exit successfully.

```json
{"type":"finish","model":"provider/model","answer":"DONE"}
```

The bridge rejects unexpected tools, including `script`, and model changes.
The app's independent checker decides whether the task succeeded.
