# Hush Voice for macOS

The optional menu bar app runs on macOS 15 or later. The standard Hush installer
installs the CLI and MCP server. Use the separate Voice download below for the app.
It includes its own Hush binary.

## Install the release

Install [uv](https://docs.astral.sh/uv/) first. If you use Homebrew, run
`brew install uv`. Then run this in Terminal from an empty directory.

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

The installer creates `~/Applications/Hush Voice.app`, sets up Python 3.12
and downloads the English Whisper model. It signs the app locally. The app
uses paths on this Mac, so run the installer on each Mac where you want it.
It won't replace an existing app. Quit Voice and move the old app aside before
updating, or pass a different output path to `./hush-voice/install`.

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
   “Hush, also read Mail”. Mute stops dictation independently of the jobs.
4. For free-form tasks, finish or stop active jobs and open Settings.
   For local questions, clicks and field edits, choose **On this Mac**.
   It requires macOS 26 or later with Apple Intelligence already available.
   Name one allowed app per task. The planner sees the first 3,600 characters
   of its latest outline. Read the proposed action before approving.
   For other tasks choose an installed CLI or a trusted Custom executable. The planner gets your request and recent app
   text. Its own permissions, usage and data policies apply. Check every
   proposed action before approving it. Voice cannot approve actions.
5. Connect MCP is optional. It registers the bundled Hush server in the
   selected CLI for use outside this app. Keep the app at that path.
   This is a separate connection with all Hush tools and its own session.

See the [task runner](../voice) for local commands, alternative speech
models and the custom planner interface.

To check local planning on synthetic window data, run
`python3 mac/check_planner.py "/path/to/Hush Voice.app/Contents/Resources/bin/local-planner"`.
This measures the model alone. It does not use the microphone or click anything.

The local planner handles a single app per task. Use “also” to start a
separate task for another app. A paused task needs clarification or a
manual check before it can continue.
