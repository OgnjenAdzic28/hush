# Disposable Mac

From a checkout of Hush, run `gh workflow run desktop.yml`. Follow the run in Actions and download the `desktop` artifact within two days. Pull requests run the offline proof tests. Only manual runs launch apps.

Each live run gets a fresh GitHub-hosted Mac. It builds Hush, takes the Xcode and system apps from that VM, and checks the checksum and signature of the pinned Keka download before use. It shares no display, personal profile, files or clipboard with your computer. The VM has network access. No account or API keys are needed.

The runner applies [six goals](cases.json) serially. It checks the bundle path and a private launch marker before each Hush call and before closing the process. An unowned target, uncertain cleanup or missing guest identity stops the run. The runner leaves consent and account setup alone. Never enable permissions or accept a license just to improve a score.

A successful task needs fresh evidence of the requested changes and the return to the original state. A changed input field alone cannot prove that a list was filtered. The run fails on any incomplete task. Read `desktop.json` for the steps, observations and reasons. System Information retains only allowlisted category labels. Launch and readiness are measured from the same start. The separate task time includes the checks and CLI calls.

To add a case, give it a matching entry in `targets` and `cases.json`. Use a reversible choice, category visit or filter with a result check. Keep new tasks separate from known regressions when reporting first attempts. This is a tool benchmark with explicit goals. It does not measure free-form planning.

Run the offline tests on a Mac with `scripts/quiet python3 -m unittest discover -s bench/desktop`.

## Compare Voice reads

Run `gh workflow run desktop.yml -f voice=true` for a separate timing check. It uses the Voice board with a fixed final transcript, a deterministic planner, and simulated reviews restricted to three named row selections per task. It visits two categories and returns to the starting one in VoiceOver Utility and System Information. It never enables VoiceOver or changes settings.

The ordinary arm requests the default Hush action result and reads the window again. The other arm requests the full result when eligible. Both read before acting and check the restored selection in a fresh observation. The run stops a comparison if either arm fails. Compare only matching pairs in `desktop.json`. Each task has six pairs in alternating order, using the same app process. Elapsed time covers the board, Hush CLI calls and ownership checks. App launch, speech recognition, remote reasoning, human review time and the regular MCP transport are outside this measurement.
