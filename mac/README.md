# Hush Voice for macOS

## Install the release

**Updating?** Quit Hush Voice and move the existing app out of `~/Applications` first.
The installer leaves an existing app in place and stops.

On macOS 15 or later, paste this into Terminal to install Hush and the Voice menu bar app together.
This also installs agent skills and, if you use Codex, adds a rule that lets
Codex run `hush` outside its sandbox. For just the app, see below.

```sh
curl -fsSL https://raw.githubusercontent.com/OgnjenAdzic28/hush/main/install.sh | sh -s -- --voice
```

Open **Hush Voice** in `~/Applications` and [try your first task](#get-started).

The installer checks the download, sets up Python 3.12, downloads the English
Whisper model and signs the app locally. If you don't have [uv](https://docs.astral.sh/uv/),
it downloads a verified copy for Voice. The [CLI setup](../#install) asks for
Accessibility and Screen Recording permissions for your terminal.

<details>
<summary>Install just the menu bar app</summary>

The app includes its own Hush binary. To leave your CLI and agent settings
alone, install uv first (`brew install uv` with Homebrew), then run this in
an empty directory.

```sh
(
  set -e
  asset=hush-voice-macos.tar.gz
  base=https://github.com/OgnjenAdzic28/hush/releases/latest/download
  curl -fSLO "$base/$asset"
  curl -fSLO "$base/$asset.sha256"
  shasum -a 256 -c "$asset.sha256"
  tar -xzf "$asset"
  ./hush-voice/install
)
```

To choose a different location, pass an unused path to `./hush-voice/install`.
Run the installer on each Mac because the app uses local paths.

</details>

## Build from source

Run `mac/build` from a checkout on macOS 15 or later with a macOS 26 or newer SDK, Rust and
uv. It downloads the English speech model, sets up a Python environment in
Application Support and builds a local ad hoc signed app in target. Give
the script an unused absolute output path to keep the app elsewhere.
It depends on this Mac's runtime, CLI paths and model cache.

## Get started

1. Launch Hush Voice and choose its waveform in the menu bar.
2. Enter the apps you want to work with, for example Notes, Mail. Start in
   Local reads mode. Type “read Notes” and confirm Hush can reach the window.
   macOS may require Accessibility and Screen Recording for the host.
3. Press Talk to allow the microphone. Say “Hush, read Notes” and
   “Hush, read Mail”. Each starts a separate job. The glass around the cursor
   spins slowly while listening and speeds up when the Mac detects speech.
   Use the stop button to mute. Turn on Reduce Motion in macOS to keep
   the indicator still. You can turn off **Require
   a wake word** in Settings until the app quits. Any recognized speech can
   then reach your planner while Talk is on. A live draft stays on the Mac.
   Say “hold on” or “actually, use December” with your chosen prefix to
   steer a single task. For several tasks, name the number. Mute stops
   dictation independently of the jobs.
4. For free-form tasks, finish or stop active jobs and open Settings.
   For local questions, clicks and field edits, choose **On this Mac**.
   It requires macOS 26 or later with Apple Intelligence already available.
   With one running allowed app, “click Save” can appear for review as you
   pause. Keep speaking to correct it before approval. Finish speaking
   before you approve, since an approved click can happen immediately.
   Name one allowed app per task. The planner sees the first 3,600 characters
   of its latest outline. Read the proposed action before approving.
   For other tasks choose an installed CLI or a trusted Custom executable. The planner gets your request and recent app
   text. Its own permissions, usage and data policies apply. Check every
   proposed action before approving it. Voice cannot approve actions.
5. Connect MCP is optional. It registers the bundled Hush server in the
   selected CLI for use outside this app. Keep the app at that path.
   This is a separate connection with all Hush tools and its own session.

## Ask a follow-up

In Settings, choose **codex**, **claude** or **gemini** under **Agent**. Sign
in to that CLI first. Leave **Model** blank for its default, or enter a model
ID. Voice uses your CLI sign-in and keeps its own conversation. To use a
session you already have open, [connect a compatible host](../voice/#connect-an-existing-conversation).

For a question about a window, allow one app and turn on **Include current
window text with each request**. This shares the latest window text with your
agent on every question, including the first. Open your travel notes, press **Start** and
**Talk**, then ask “Hush, when does my train leave?” Follow up with “Hush,
what about the return trip?” Use **Read aloud** to hear the answer. Say
“Hush, new topic, how do I decline an invitation?” to start fresh.

Transcription stays on your Mac. Your selected agent receives the finished
request, recent exchanges and any app text you share. Its usage limits
apply. Silence sends no new requests. Existing jobs can keep running.
For local answers, turn on **Answer spoken questions on this Mac** on a
Mac with Apple Intelligence available on macOS 26 or later.

Codex keeps a private connection open between turns. It closes after 30
seconds of inactivity. Voice uses low reasoning effort for both spoken
answers and desktop plans. Review each action before approving it.
[How conversation history works](../voice/#codex-connection)

**Read aloud** uses the Mac’s speech synthesizer. It turns off the mic
before reading the result so your computer cannot dictate its own reply.
Press **Talk** to interrupt it and ask the next question.

## Local planning

See the [task runner](../voice) for local commands, alternative speech
models and the custom planner interface.

To check local planning on synthetic window data, run
`python3 mac/check_planner.py "/path/to/Hush Voice.app/Contents/Resources/bin/local-planner"`.
This measures the model alone. It does not use the microphone or click anything.

The local planner handles a single app per task. Give a new request for
another app whenever you like. A paused task needs clarification or a
manual check before it can continue.
