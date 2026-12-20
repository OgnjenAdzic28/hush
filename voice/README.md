# Hush Voice task runner

Run from this directory with Python 3.11+ and Hush on PATH.

    python3 -m hush_voice --allow Notes --allow Mail --instant

Try “read Notes; read Mail”, then “status”. Separate independent requests
with a semicolon or “and also”. A plain “and” keeps a sequence together.
Use “pause task 2”, “resume 2”, “change task one, use December”,
“stop all” or “/quit”. Pause and stop apply between desktop calls.
They do not undo actions. Each task has its own Hush MCP connection and
history. Jobs can overlap across apps. Hush may refuse a busy window.

By default only the task controls run. Opt into exact local reads with
`--instant`. To plan free-form requests choose `--agent codex`,
`--agent claude`, `--agent gemini` or `--planner /absolute/path`.
These run your installed CLI as a subprocess for each turn. Use only trusted
planners. They can see the goal and recent app outlines, may use their own
tools and can consume your plan. Hush's app list limits the desktop calls
this runner makes. It does not sandbox external programs. Choose apps by
their exact unambiguous names. Observing an app can open it in the background.

A custom planner reads the instructions and task on stdin and writes one JSON
object to stdout. See RULES in hush_voice/driver.py. A proposed step waits for
typed `approve N`. Read the target and step before approving. A reported
result needs a fresh outline containing the proposed evidence. A match
verifies visible text only. Check consequential outcomes independently.
Jobs and transcripts stay in memory until exit, subject to your planner's
own logging. Run `python3 -m unittest` for offline tests.
