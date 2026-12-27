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
These use your installed CLI or planner. Use only trusted
planners. They can see the goal and recent app outlines, may use their own
tools and can consume your plan. Hush's app list limits the desktop calls
this runner makes. It does not sandbox external programs. Choose apps by
their exact unambiguous names. Observing an app can open it in the background.

With automatic actions enabled, try “in Studio, select the Map view”,
“show Map then show List” or “set capacity to 30 then set room to Atrium”.
For a single view, say “tab” or “view” after its name. Voice binds every clause
to a visible tab, toolbar view selector or named field in the same window.
It waits for the finished request. It checks the result of each step and
the current values of earlier edits before continuing. A correction or
stop discards the remaining actions. An action already sent may still finish.
Ending a sequence with “actually stop” also stops it before planner handoff.

After reading a window, a planner can propose a [short plan](../docs/plans.md).

```json
{"app":"Studio","window":"Project","plan":["select tab \"Details\"","set field \"Room\" \"Atrium\""]}
```

Use one to eight exact `select tab`, `select radio`, `select row`, `set field`,
`set checkbox`, `set switch` or `click button "Name" expect window "Title"`
steps. Voice reviews each planner action separately. Row selection requires review
even with automatic actions enabled. Some apps open an item when selecting it.
A plan saves calls to
the planner between steps. The planner still checks the overall result.
Checked plans need a Hush build with the `plan` tool. Voice stops if a
check fails. Re-read the window before retrying. Plans cannot be saved
as ordinary workflows.

A custom planner reads the instructions and task on stdin and writes one JSON
object to stdout. See RULES in hush_voice/driver.py. By default a proposed step waits for
typed `approve N`. Read the target and step before approving. A reported
result needs a fresh outline containing the proposed evidence. A match
verifies visible text only. Check consequential outcomes independently.
Jobs and transcripts stay in memory until exit, subject to your planner's
own logging. Run `python3 -m unittest` for offline tests.

## Automatic actions

The Mac app enables **Handle routine actions automatically** on first setup.
Existing installations keep their previous settings. In the CLI use
`--automatic`. It includes `--edits` and adds these shortcuts.

* “Open Calculator and split $90 three ways” starts opening Calculator
  while you speak. “Go to” and “pull up” also work with an allowed app.
  Voice waits for a repeated name or a continuation like “and find”.
  A new request can cancel a queued launch. A window already opened stays
  open. For “open Notes and find the budget”, Voice waits for the
  finished query before touching a unique native search box.
* “Go to TextEdit and move the design review from Tuesday to Thursday”
  updates a matching line such as `Design review: Tuesday` in TextEdit.
  The old value must match. This edits the note only.
* “Open Calendar and show me my meetings on Thursday” navigates an English
  Day view to the upcoming Thursday, including today. It checks each date
  and leaves appointments unchanged.
* With an agent and automatic actions enabled, Voice can send stable
  partial requests and allowed app outlines to the planner **while you
  speak**. This can use extra model calls. Disable automatic actions to
  keep partial speech out of the planner. Only allow apps whose contents
  you want the agent to see.
* For example, “In Calendar, switch to month view and check the last
  Thursday” lets the planner choose a tab from the actual window. It can
  also request another allowed app read, scroll or use simple navigation
  buttons. Voice rechecks the controls and skips early input in the
  frontmost app. A request can start up to two planning attempts and
  dispatch one view change. Corrections stop pending work. A view that
  already changed stays changed.
* Other proposals are ideas for the finished request. Voice checks the
  current window again and tells the planner which navigation already
  happened. A planner cannot authorize writes with partial speech.
* In a focused VS Code editor on macOS, try “In Visual Studio Code, change
  retries from 3 to 5”. Voice waits for the final wording, checks a single
  named literal in the accessible code, checks Find across the file, then
  verifies the changed editor text. It leaves saving to the editor and
  respects its Auto Save setting. This needs screen reader support in VS Code.
* Say “set the capacity to 30 and also change the room to Studio A”. When
  two successive transcripts agree on the first number and the second
  includes “and also”, Voice can change the first cell while you speak.
  It requires one match and a formula bar showing the literal number.
  A correction or cancellation triggers a check before restoring the
  previous number. Check the sheet if the window or cell changed meanwhile.
  The temporary value can affect formulas and other people in a shared sheet.
* “In Calculator, type 84 divided by 7 and hit equals” uses the keypad
  and reads back the result. This clears the current calculation.
* Navigation and drafting in an empty editor can run without a click.
  Voice checks the actual control and reads the window again before acting.
  Other planner steps and saved workflows still go through review.
* A standalone final command such as “in Mail, send this draft” or
  “in Files, delete the selected file named Notes” can click one exact
  native button in a matching window. Name the app if several are allowed.
  A missing target needs clarification. “Write a draft” never gives a
  planner permission to send it. A click receipt confirms only the click.
  Hush's own confirmation rules still apply.

A wake phrase cannot identify the speaker. Keep automatic actions off in
shared spaces or when someone else could dictate commands.

## Changes you spell out

With `--edits`, “set the capacity to 30” runs as soon as you finish speaking.
Voice finds the value itself. No model picks the target or the new value, so
text in an app cannot change what gets written. It looks in the running
allowed apps for exactly one of these:

- a text field with that name
- a number in the cell to the right of that label, such as Capacity | 18
- a line in a document, such as `Room: Studio A`

It must read every allowed app that is running. If one does not answer, or
shows only part of a long text, nothing changes without your approval. It
reads the window again just before the change and once more after it. If the
window was busy or hidden, it looks for the value from the start. The
reply gives the new value and any labeled number in the sheet that changed
with it. You can join requests with “and also”.

With just `--edits`, other changes go to your planner for review. That
includes a label that matches twice or not at all, a word where a number was,
a condition, “the same as last week”, and names such as password, card or
recipient. Voice cannot tell a formula from its result. If you name a cell
that holds a formula, the new value replaces it. Undo works in the app.

By default each planner or workflow step needs approval, including
waiting and selecting text. The review names the app, the window and the full
text. Voice reads that window again after you approve. If it is a different
window, or the step now means something else, it asks again. A replacement
selects the text you saw and replaces it in one call.

A short answer such as “the April file” goes to a question Hush asked in the
last 30 seconds. After that, say “change task two, use the April file”.
Without a planner, a label alone is not enough to change a value. Repeat the
full request with the exact label and new value.

## Use your agent for spoken replies

Choose Codex, Claude or Gemini in **Agent**. Leave **Model** blank for
the CLI default or enter the model ID used by your chat. Voice uses this
selection for spoken answers and desktop plans. The two have separate
permissions. An answer can request an allowed app read and cannot make edits.
Voice uses your CLI sign-in without resuming a desktop chat.
It supplies up to four recent question and answer pairs per prompt.
Only allow apps whose contents you want to share. With window
context off, an agent can request one allowed app for a question using
`{"app":"Notes","read":true}`. Voice checks the returned `evidence` quote
against a fresh read. With context on, the single app is included up
front in every question, even when the agent did not ask for it.
A later question never reuses an answer that came from an app. Voice withholds
the old reading, so the agent has to read the app again.

    python3 -m hush_voice --listen --wake Hush --allow Notes --agent auto
    python3 -m hush_voice --listen --wake Hush --allow Notes --agent claude --agent-model sonnet

Use `--agent auto` when launching from one agent that sets `CODEX_THREAD_ID`,
`CLAUDECODE` or `GEMINI_CLI`. Multiple matches or no match require an
explicit choice. For Codex, Voice looks up the invoking thread's model by
ID in local state when available, then the top-level model in config.toml.
It leaves custom providers to the host. Claude and Gemini honor
`ANTHROPIC_MODEL` and `GEMINI_MODEL` or their CLI defaults. An explicit
`--agent-model` overrides model lookup. `--model` selects the speech
recognizer only. A GUI-only model switch may be invisible to the CLI.

### Codex connection

Voice opens the installed Codex app server over private pipes on the first
request. The Mac app opens it while you are still speaking. No listening port or extra sign-in is needed. For quick replies it
uses low reasoning effort and the default service tier. Voice disables MCP
servers, hooks, plugins and shell access for the child process. Your installed
configuration stays unchanged.

Consecutive questions can share a read-only, ephemeral thread for up to
five replies. That thread can also see up to four earlier exchanges included
with its first question. Changing model or window text, resetting the topic,
or losing continuity starts a new thread. Desktop plans and follow-up reads
with evidence always get separate threads. A concurrent job gets an independent
connection so cancelling one job leaves others alone.

Voice keeps at most one idle connection and closes it after 30 seconds.
It sends no model warm-up, heartbeat or transcript drafts. Already submitted
work can still consume usage after you finish speaking.

Voice checks the selected model and rejects an unexpected tool or approval
request. An interrupted request is never automatically submitted again.
If the app server lacks the required protocol or isolation settings, the
job fails. Use a compatible CLI or connect your own host. Claude and Gemini
still run a separate CLI call for each request.

### Connect an existing conversation

A harness that owns a session can start Voice with `--agent host --json`
and keep its pipes open. The harness chooses its current model on each
turn. It can use the same connection across model changes. Voice launches
no model CLI in this mode. It emits one JSON line per inference request,
alongside ordinary status updates.

    {"request":1,"kind":"answer","prompt":"..."}
    {"request":2,"kind":"plan","prompt":"..."}

Run the prompt as a tool-free completion. Keep window content untrusted.
Return one line to stdin per request. Match IDs even when jobs overlap.

    /response {"id":1,"result":{"reply":"The train leaves at eight."}}
    /response {"id":2,"result":{"ask":"Which note?"}}

Only the trusted parent should write stdin. Never pipe raw model output
directly into the command channel. Parse the result as a JSON object
and serialize the whole envelope on one line. A plan follows RULES.
Unknown, cancelled and duplicate IDs are rejected. Voice times out after
100 seconds. The host controls its own history, usage and cancellation.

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
320 ms of context and ends a phrase after 640 ms of quiet. After four loud blocks, Voice starts a local
Whisper worker during speech. It exits after 20 seconds without a decode
request. The next phrase may take longer while the model reloads. Cache
the model before listening. A missing model is reported on first use. The CLI can emit partial transcripts for display. In automatic mode, parts
of an addressed command can reach a planner as you speak. A new word during
the pause invalidates the tentative ending. A dropped audio block discards the
turn. Run `python bench_stream.py` on a Mac with ffmpeg and cached base.en
to compare warmed batch and streaming recognition on the same eight clips. Adjust
`--floor` for room noise. Silence does not call a planner. Whisper filters
non-speech locally. To require several words at the start of every spoken
command, use `--wake "Hush Voice"`. A transcript that starts with just “Hush”
will be ignored. This filter cannot authenticate the speaker. Check the text
and approve proposed changes by hand. A protected press needs a second
approval with the app's warning. Use /quit to disconnect.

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

With a planner alone, after a verified read, try “what about Tuesday?” as a separate spoken
question. Voice includes the previous question and reads the window again.
It asks for a full question when another job is still open. Follow-ups
cannot run desktop steps through the runner. Ask for edits as new tasks.

## The pill on a Mac

Choose Talk in the menu bar. The pill shows listening and task status at
the top of the main display. The bubble below shows replies and notices.
Voice keeps partial and final speech transcripts off screen.

The default wake phrase is “Hush”. To change it, stop listening and enter
one or more words in Settings. You can say the full phrase, pause and give
the request within eight seconds.
With [automatic actions](#automatic-actions) enabled, Voice can start opening
a named app, preparing a search or updating a spreadsheet while you speak.
With automatic actions off, it can warm up running apps and prepare reviews.

When a change needs approval, the pill shows it in plain words with **Do it**
and **Skip**. Saying no skips it. Saying yes does nothing, because anyone in
the room could say it. When a task needs an answer, the question stays under
the pill until you reply or ask for something else.

The stop button mutes the microphone. Tasks already running can finish, and
the pill stays until they do. Press it again to stop them. Results clear after
about eight seconds. They can show private text from an app. To hide results, turn off
**Show replies under the pill** in Settings.
Questions, problems and reviews still show. The pill is left out of screen
recordings and shared screens.

The bars beside the cursor respond to speech. Moving dots mean a task is
underway. The highlight around the cursor turns once every 24 seconds at
rest and once every 4 seconds during speech. Reduce Motion keeps the
indicators still. Voice detects speech from the local audio level before
transcription, so sustained background noise can also trigger the bars.
Only the Mac overlay uses these activity events. They never start a task
or reach the planner.

To test the controls and render sample frames without a microphone,
a running agent or an on-screen window, run from the repository root.

```sh
frames=$(mktemp -d)
scripts/quiet swiftc -parse-as-library -DVOICE_OVERLAY_TEST mac/HushVoice.swift mac/VoiceOverlay.swift mac/VoiceArtwork.swift mac/VoiceSettings.swift mac/VoiceOverlayTests.swift -o "$frames/check"
scripts/quiet "$frames/check" "$frames"
```

## Talk through a question

For optional local replies, enable **Answer spoken questions on this Mac**
before starting. This overrides the agent for questions and requires
macOS 26 and Apple Intelligence. Desktop plans keep the selected agent. For questions about an app, allow just that app and enable
**Include window text with each request**. This setting also shares
app text with the selected planner for desktop requests.

Try “When's the workshop?”, “Who's joining me?” and “Could you turn that
into a reminder? Just say it here.” Choose **Read Last Answer Aloud** in the
menu to hear it.
Voice handles common English question and drafting phrases after speech
ends. Keep the wake phrase on to filter unrelated speech. A request that
Voice treats as a desktop task can still reach your selected planner.
Start with a verb such as “set” or “open” if Voice mistakes a request for a question.

The answer helper gets the last four completed exchanges in this session
and, with window context enabled, a fresh read of accessible text. Voice
can use a close phrase in that text to interpret a misheard word. The
transcript stays as heard. Answers can be wrong. They have no desktop
steps or verification and cannot become workflows. Say “new topic” to clear
the conversation.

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
