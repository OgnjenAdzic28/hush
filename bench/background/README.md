# Background control on macOS

From the checkout run `scripts/live background` with Accessibility and Screen
Recording already available. It builds two temporary AppKit targets behind
the wallpaper. It uses an isolated Hush host, three passes and a debug build
at background priority. Neither a browser nor any personal documents are
needed. The app records control values and event counts. The monitor samples
the front application, pointer position and pasteboard change counter.
It never reads clipboard content. A change fails the run even though another
person may have caused it. Sampling can miss brief changes. There is no
typing or key-window interference check here.

For speech set VOICE_PYTHON to the absolute path of the Python environment
from [Voice](../../voice/), with base.en already cached, and install ffmpeg.
Use `scripts/live background --voice-only` to run just this part. The test
synthesizes a spoken request to read two windows. The speech model, job
manager, MCP sessions and window reads are real. A deterministic planner
selects the test targets and asks for proof of their titles. Both jobs must
be working concurrently and finish with the correct distinct evidence.
No microphone or hosted model is involved.

The JSON lines report elapsed caller time for each successful operation.
State checks happen separately. Failure exits nonzero. HUSH_BENCH_BIN can
select a specific debug binary. Keep it fixed across runs.

## Local result

On the development Mac, the debug binary with the hover primer fix passed
36 of 39 checks. Median caller time across successes was 793 ms. Both
voice jobs passed. Neither target came forward and no clipboard, front app
or pointer change was sampled in that run. Another run observed foreground
changes without either fixture coming forward. These counters cannot
establish causation.

Click, edit, slider, checkbox, menu, selection and replacement, canvas,
drag, batch, transfer, wait and parallel writes passed three times each.
For hover, the target process saw three moves at the expected point, but
the hidden view received no mouseMoved callback. All three remain failures.
This is a Hush regression suite. Its tasks and environment differ from
TandemClick's published benchmark and it cannot rank the two tools.

## Full local planner check

Set VOICE_APP to the absolute path of a built Hush Voice.app and use
`scripts/live background --voice-only`. This mode uses the app's bundled
Hush binary, speech runner and actual Apple Intelligence planner. It
requires the system model to be available. The first prompt is a WAV
with a wake word and two questions about one fixture. Both jobs must
run together and verify the count and window title. A separate transcript
asks for one field edit. The harness approves only the expected command
on the disposable target after checking the field was untouched. It checks
the fixture's own recorded value and requires one completed step.

## Self-activation and keyboard recovery

With the Mac free for a focus change, run `scripts/live background --focus-only`.
This separate test deliberately makes a disposable app take focus three times.
Each time it checks that the app activated, received its keyboard shortcut in
the lane and returned focus to the previous app. It also checks the pointer
and clipboard counters. The ordinary benchmark still fails on any activation.

## File panels and switching apps

Run `scripts/live background --everyday` to exercise real AppKit Open and
Save sheets on a disposable app that was already running when the test
host started. The target has two documents with identical Attach buttons.
The app checks the full URL of the selected file against a same-name decoy.
The harness checks exported bytes, overwrite refusal and two parameterized
workflow runs against the app's own field value. Use column view for the
native panels. The test leaves the system's view preference alone.

Only with explicit permission to interrupt typing, run
`scripts/live background --everyday --switch`. This version briefly brings
the fixture forward. The first click returns focus to the previous app.
The same batch waits for the fixture to observe that change before opening
the file picker. The test requires both transitions, the original app back
in front, and no subsequent focus changes. It sends no app-switch shortcut.

`request_to_attach_ms` measures the interval from invoking the CLI to the
app's Attach callback, including the initial click and handoff in switch
mode. The three `callback_gaps_ms` intervals cover choosing the file,
starting the next command and saving the file. These times exclude model
latency. The same sampling limitations as the ordinary suite apply.
