# Hush Voice task runner

Run from this directory with Python 3.11+ and Hush on PATH.

    python3 -m hush_voice --allow Notes --allow Mail --instant

Try “read Notes; read Mail”, then “status”. Separate independent requests
with a semicolon or “and also”. A plain “and” keeps a sequence together.
Use “pause task 2”, “resume 2”, “change task one, use December”,
“stop all” or “/quit”. Pause and stop apply between desktop calls.
They do not undo actions. While speaking, “hold on”, “keep going” and
“actually, use December” work when just one job fits. For several, say
“pause the second task” or “change task two, use December”. Each new
request starts its own job. You can leave out “also”. Each task has its own Hush MCP connection and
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

## Local dictation

Create a virtual environment here and install the speech dependencies.
Download a model once or point `--model` at a local faster-whisper directory.

    uv venv --python 3.12
    uv pip install -r requirements.txt
    .venv/bin/python -m hush_voice --download --model base.en
    .venv/bin/python -m hush_voice --listen --dictate
    .venv/bin/python -m hush_voice --listen --wake Hush --agent codex --allow Notes

Use `--model turbo` on both commands for multilingual speech. For a file,
use `--wav clip.wav --dictate` with mono 16 kHz 16-bit PCM. File mode
exits after processing the input. Use interactive mode to approve steps.

Microphone input is opt-in. While listening, a local level detector keeps
320 ms of context and ends a phrase after 640 ms of quiet. Local Whisper
can start decoding during speech. Treat JSON `partial` events as temporary
display text. Only a finished turn can reach a planner. A new word during the
pause invalidates the tentative ending. A dropped audio block discards the
turn. Run `python bench_stream.py` on a Mac with ffmpeg and cached base.en
to compare warmed batch and streaming recognition on the same eight clips. Adjust
`--floor` for room noise. Silence does not call a planner. Whisper filters
non-speech locally. A wake word filters transcripts, it does not authenticate
the speaker. Check the text and approve proposed changes by hand. A protected
press needs a second approval with the app's warning. Use /quit to disconnect.

On Apple silicon with compatible CTranslate2, live base.en uses Metal.
If Metal is unavailable, Voice retries on the CPU. The streaming benchmark
compares against the earlier two-thread CPU decoder with the same silence
threshold. Timings exclude model loading.

With one running allowed app, `--buttons` can prepare a local review for
a single named button while you finish speaking. On supported Macs, Talk
prepares the Metal encoder locally before opening the mic. After at least
288 ms of quiet, Voice can offer an early review. Continuing to speak within
the normal 640 ms pause withdraws an unapproved proposal. An approval can
take effect immediately, so finish speaking before you approve. A click
that already went through cannot be undone by a later correction.

This uses native controls in the running app, without reading pixels for the
two button checks. Other requests keep the normal desktop reader. Use the
matching Hush binary. Earlier versions may ignore the native option.
For example, “press Cancel, actually, press Save instead” proposes Save.
It needs a unique button on the current screen and another match after
you approve. “Clicked” confirms the click only. It cannot prove an email
arrived or a document was saved, so these tasks cannot become workflows.

## Replay an agent's work

After a task finishes, type `/save 2 report` to save task 2 as “report”.
Say “run workflow report” to replay the actions locally. Each action still
needs approval, and the last check needs fresh evidence. Editing the goal
during replay returns the job to your planner. A saved workflow uses the
same values. It cannot generalize dates, amounts or recipients.

Use named controls. Temporary references and coordinates are rejected.
Saving writes the step text and final evidence in plain text under
`~/.config/hush/workflows/`. This may include typed values. Only save
non-sensitive workflows. Existing names are never overwritten.

## Ask about the current window

With a planner and one allowed app, add `--context` to include a fresh
window outline with the first planner call. This can open the allowed app
in the background. It saves an extra round trip when a planner would ask
to read the window first. Hush supplies accessible text and any labels
recognized by the desktop reader. It does not stream the screen to the
planner. A planner may still request additional observations.

After a verified read, try “what about Tuesday?” as a separate spoken
question. Voice includes the previous question and reads the window again.
It asks for a full question when another job is still open. Follow-ups
cannot run desktop steps through the runner. Ask for edits as new tasks.

## Talk through a question

In Hush Voice, enable **Answer spoken questions on this Mac** before you
start. This needs macOS 26 and Apple Intelligence. Choose any planner for
desktop tasks. For questions about an app, allow just that app and enable
**Include current window text with each request**. This setting also shares
app text with the selected planner for desktop requests.

Try “When's the workshop?”, “Who's joining me?” and “Could you turn that
into a reminder? Just say it here.” Use **Read aloud** to hear an answer.
Voice handles common English question and drafting phrases after speech
ends. Keep the wake word on to filter unrelated speech. A request that
Voice treats as a desktop task can still reach your selected planner.
Type a desktop request if Voice mistakes it for a question.

The answer helper gets the last four completed exchanges in this session
and, with window context enabled, a fresh read of accessible text. Voice
can use a close phrase in that text to interpret a misheard word. The
transcript stays as heard. Answers can be wrong. They have no desktop
steps or verification and cannot become workflows. Return to Settings and
start again to clear the conversation.

The CLI accepts `--conversation /absolute/path/to/local-reply` alongside
any planner. The Mac app includes this executable in `Contents/Resources/bin`.
A replacement must be a trusted program. It receives one JSON object on
stdin with `question`, `window` and `history` (question and answer pairs).
Return only `{"reply":"..."}` or `{"error":"..."}`. The runner never forwards
a failed answer to the planner. A custom program controls its own network use.

### Correct a request

With one desktop task open, “Actually, could you do that tomorrow?” revises
the task and clears any pending approval. An action already sent cannot be
undone this way. A new question such as “Actually, who is coming?” can run
alongside the task. Short corrections after a completed answer stay in the
conversation when no desktop task is open.

If more than one target fits, Voice asks which one. Say “task two” or, when
offered, “my question” on the next turn within 30 seconds. Voice discards
the choice if the task ends or completes another step. You can always say
“change task two, use the April file” directly.

Say “new topic” before a question to leave older exchanges out of the
answer helper's context. The job log and window setting stay unchanged.
After two consecutive answers, a short correction can stay in chat even
if an older read is paused. An edit awaiting approval still requires you
to choose which request you meant.
