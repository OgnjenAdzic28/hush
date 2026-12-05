# Hush Bench

Most computer-use benchmarks ask whether a model finished a task. Hush Bench measures the layer
underneath, the one every agent's speed and reliability sits on: does the tool answer when the app
has really finished, does it type exactly what it was given, do the names it hands out survive the
window changing, what does a big window cost, and did it disturb the person at the keyboard.

It needs no model and no judgment. The other side is the **lab** (`bench/lab/HushLab.swift`), an
AppKit app built to be measured. Each scenario logs the moment the app really finished reacting,
on `CLOCK_UPTIME_RAW`, the clock Rust's `Instant` reads on macOS. The bench compares that with
when Hush answered, to the tenth of a millisecond.

```sh
cargo build --release -p hush -p hush-bench
target/release/hush-bench --runs 20 --out hush-bench-results
```

It writes `results.json` and `report.html`, and prints a summary. The lab opens behind your apps
and moves to Hush's lane, so nothing appears on your screen while it runs (about two minutes). It
needs Accessibility and Screen Recording, and the Xcode command line tools to build the lab.

## What it measures

| Suite | The question | How |
|---|---|---|
| Settle | Did the answer already show the result? How long after the app finished did it come? | Six reaction shapes: instant, 40 ms, 250 ms and 900 ms with nothing happening until then, "working" then a result, and a burst of ten changes. Each runs alone (`act`) and with a `wait` for the result, as an agent that knows what it's waiting for would write it. |
| Refs | Does the name an agent learned still point at the same thing after the window changes? | A list reorders, gains a row at the top, or renames one row. The bench counts the rows that keep their ref. |
| Typing | Does exactly that text arrive? | ASCII, symbols and quotes, accents, emoji with skin tones, flags and ZWJ sequences, CJK, Arabic and Hebrew, combining marks, and 1,120 characters, checked against the field's value as the app logged it. |
| Size | What does a 600-button window cost to read, first and again? | Read time and tokens, the repeat read of an unchanged window, and a screenshot for comparison. |
| Timing | Do scheduled keys arrive on time? | 40 key taps 50 ms apart from `timeline`, against when the app received each one. |
| Sessions | What happens with several agents at once? | Four sessions reading the lab at the same time. |
| Disturbance | Did the user notice? | The lab logs being activated, being the front app (sampled every 10 ms) and the clipboard changing. Every count must be zero. |

## Result (5 Dec 2026, M4 Pro, macOS 27.2.1, Hush 0.4.0, 20 runs per reaction)

Raw: [`bench/hush-bench-2026-12-05.json`](bench/hush-bench-2026-12-05.json).

**Disturbed the user: 0.** No activation, no front-app sample, no clipboard write in 108 s of
clicking and typing.

| Reaction | `act` caught | over-wait p50 / p95 | `act` + `wait` caught | over-wait p50 / p95 |
|---|---|---|---|---|
| instant | 20/20 | 120 / 125 ms | 20/20 | 133 / 135 ms |
| 40 ms | 20/20 | 78 / 83 ms | 20/20 | 93 / 96 ms |
| 250 ms, silent until then | 0/20 | | 20/20 | 32 / 41 ms |
| 900 ms, silent until then | 0/20 | | 20/20 | 34 / 39 ms |
| "working", then the result at 600 ms | 0/20 | | 20/20 | 35 / 46 ms |
| ten changes 30 ms apart, then the result | 0/20 | | 20/20 | 23 / 24 ms |

- **Refs:** after a reorder 13/13 visible rows kept their ref, after an insert at the top 12/12,
  after a rename 12/12.
- **Typing:** 8/8 samples exact, emoji, right-to-left and combining marks included. Long text at
  6,800 characters a second.
- **Size:** a 600-button window reads in 77 ms the first time and comes back as 95 tokens (long
  parts are folded until the agent opens one). Read again unchanged: 46 ms and 11 tokens. A
  screenshot of the same window is 148 KB.
- **Timing:** 40/40 keys arrived, 6.5 ms off schedule at the median and 32 ms at p99. Hush posted
  them 0.35 ms late at the median; the rest is the app's own event loop.
- **Sessions:** four at once, 147 reads a second, 17.5 ms per read at the median.

## What it found

- **A reaction that stays silent at first isn't caught by `act` alone.** Hush settles on the
  app's accessibility events: when nothing happens for 100 ms after a click, the app counts as
  having no reaction, and the report shows the window as it was. With a `wait` for the result,
  every slow reaction was caught 23 to 46 ms after the app finished. The skill already tells agents
  to use `wait` for slow things. This is the number behind that advice.
- **An instant reaction still waited about 100 ms. Fixed.** The bench traced it to the press, not
  the wait: AppKit answers `AXPress` on a button only after its ~100 ms highlight animation, though
  the button's action has already run. Hush now stops waiting for that reply after 25 ms, and while
  no event has come it reads the window every 25 ms to see the change for itself. Same lab, same
  machine ([`bench/hush-bench-2026-12-05-press.json`](bench/hush-bench-2026-12-05-press.json)):

  | Reaction | before: over-wait p50 | after: over-wait p50 |
  |---|---|---|
  | instant | 120 ms | **34 ms** |
  | 40 ms | 78 ms | **31 ms** (19/20 caught) |
  | slow ones, with `wait` | 23 to 35 ms | **17 to 27 ms** |

  The one 40 ms run in 20 that came back early is the cost: when presses follow each other within
  a few milliseconds, the previous press's late AppKit event can land in the next press's wait.
  With an agent's model turn between calls it can't happen.

## Reading the numbers

- *Caught* means the report Hush returned already showed the result. A report that didn't is
  stale: an agent reading it would act on a window that's about to change.
- *Over-wait* is from the moment the app finished to the moment Hush answered. It includes the
  final read of the window and writing the report, not only waiting.
- All of this runs in Hush's lane, the way agents run while someone works. Each suite uses the lab
  only, so results from different machines and versions compare directly.
