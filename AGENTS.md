# Working in Hush

Hush lets any agent see and drive desktop apps in the background, while the user keeps working.
macOS and Linux today; Windows next on the same core. Hush never calls a model: it answers tool
calls as fast as the target app allows, in as few tokens as possible.

## Layout

| Crate | Owns | Depends on |
|---|---|---|
| `hush-core` | domain model, refs, outline, diff, steps, settle policy, the `Platform` trait | serde |
| `hush-engine` | mirrors per window, running batches, waiting for settle | core |
| `hush-macos` | the macOS `Platform`: Accessibility, background input, capture, AppleScript | core |
| `hush-linux` | the Linux `Platform`: AT-SPI, and a hidden Xvfb lane for input, capture and recording | core |
| `hush-mcp` | the MCP server: tool schemas and dispatch | core, engine |
| `hush` | the `hush` binary: CLI verbs and `hush mcp`, picks the platform for the OS | all of the above |

Dependencies point down this table and never sideways between platform crates. `hush-core` knows
nothing about any OS, process or protocol. A platform crate knows nothing about MCP or the CLI.
Domain words are defined in `CONTEXT.md`.

Crates appear as they are built; the table is the plan they follow.

## Rules that keep it fast and small

- Every OS call lives in a platform crate. Undocumented (private) OS APIs live in one file per
  platform (`hush-macos/src/private.rs`), resolved at runtime, failing closed when missing.
- Never disturb the user: no activation, raise, focus switch, pointer warp, clipboard use or
  global event posting. Events go to the target process only. If a route can't do that, fail.
  The one exception: the lane guard (`hush-macos/src/lane/guard.rs`) puts the user's pointer back
  on their own screens when it slips onto the lane display, so they never land on a screen they
  can't see.
  One move: a window of the user's that they can't see (other windows cover it, it is
  minimized, or its app is hidden) and that only half works there goes to the lane for the steps on it, and back when
  the user switches to its app (`hush-macos/src/lane/borrow.rs`). A window they can see never moves.
  And one activation: when an app Hush opened for an agent activates itself without the user
  clicking it or switching to it, Hush puts the user's app back in front (`hush-macos/src/workspace.rs`).
- No fixed sleeps. Wait on an observable condition (an accessibility event, a value read-back)
  with a deadline. A sleep that remains needs a comment saying what it waits for and the
  measurement behind its length.
- Tool output is for a model: short, stable refs, byte-stable ordering, no decoration. Measure
  token counts when changing the outline or diff format.
- Pure logic (outline, diff, refs, settle rules, step parsing) lives in `hush-core` and is tested
  there with plain data. Platform code stays thin.
- Files stay focused. If one passes about 400 lines or mixes concerns, split it. Use the
  `untangle-codebase` skill for larger cleanups, `codebase-design` for the vocabulary.

## Checks

```sh
cargo fmt --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
```

CI runs these on Linux for every PR, and again on macOS when platform code changes. Tests that
read real apps are `#[ignore]` and run with `cargo test -- --ignored` on a Mac with Accessibility
permission. Tests that act on real apps need the owner's go-ahead: they can disturb whoever is
using the machine.

### On the owner's Mac

Someone is working on this Mac while agents build. Local work must not be felt:

- Run every `cargo`, `swiftc` or test command through `scripts/quiet`. It runs in the background
  tier (efficiency cores only, throttled disk), with at most two compiler jobs and one target
  directory shared by every worktree.
- Locally, check only what you changed: `scripts/quiet cargo test -p <crate>`. The workspace
  clippy and test runs belong to CI; push and let it run them.
- Run live tests only with `scripts/live [live_name]`: one at a time, debug profile. Never run
  several test commands at once, and never release builds unless you are measuring speed.
- Before finishing, nothing you started is still running.

## Climbing the benchmark (Fence and Verify)

For a goal stated as a number (the `climb` skill), on Cua Driver Bench v2:

- **Fence.** Never change the bench's tasks, checkers, prompts, the 360 s and 45-turn limits,
  or the `script` tool being off. No fix aimed at one task, and no app notes that tell a model
  what to do: Hush gets better at reading and driving apps in general, or not at all. Never
  disturb the user.
- **Verify.** `bench/cdb/run.py --hold --tasks <task>` opens a task's apps in the lane with no
  agent; drive them with `TMPDIR=~/.cache/hush-cdb/tmp hush ...` (the bench's own host) to try a
  fix in seconds, then `touch <trial>/done` to score and close. Run agent trials with a copy of
  the build per run, so a rebuild mid-run measures nothing new. Read each trial's
  `stream.jsonl` for where the turns went before changing anything. `docs/benchmark.md` has the
  setup.
