# Hush Voice for macOS

Run `mac/build` from a checkout on macOS 15 or later with Xcode, Rust and
uv. It downloads the English speech model, sets up a Python environment in
Application Support and builds a local ad hoc signed app in target. Give
the script an unused absolute output path to keep the app elsewhere.
It depends on this Mac's runtime, CLI paths and model cache.

1. Launch Hush Voice and choose its waveform in the menu bar.
2. Enter the apps you want to work with, for example Notes, Mail. Start in
   Local reads mode. Type “read Notes” and confirm Hush can reach the window.
   macOS may require Accessibility and Screen Recording for the host.
3. Press Talk to allow the microphone. Say “Hush, read Notes” and
   “Hush, also read Mail”. Mute stops dictation independently of the jobs.
4. For free-form tasks, finish or stop active jobs and open Settings.
   Choose an installed CLI. The planner gets your request and recent app
   text. Its own permissions, usage and data policies apply. Check every
   proposed action before approving it. Voice cannot approve actions.
5. Connect MCP is optional. It registers the bundled Hush server in the
   selected CLI for use outside this app. Keep the app at that path.
   This is a separate connection with all Hush tools and its own session.

See the [task runner](../voice) for local commands, alternative speech
models and the custom planner interface.
