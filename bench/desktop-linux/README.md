# Offline Linux desktops

Run `gh workflow run desktop-linux.yml` from a Hush checkout. Pull requests run the offline tests. Only manual runs start the live suite. Download `desktop-linux` from Actions within two days.

Each case gets a fresh non-root container, temporary home directory, X server, D-Bus session and Hush session. The build installs Ubuntu packages and compiles Pinta from a pinned upstream archive when available. The container provides a silent virtual sound device. During a task there is no network, host display, mounted host directory or personal profile. The runner waits for each container to exit before starting the next one.

The 50 [tasks](tasks.json) specify outcomes. Hush must see the change after an action. For example, a calculator must display two different correct results, and an editor must replace a draft with a second exact value. When native controls expose no useful result, a check can use local OCR or compare a rendered symbol against a fresh Hush capture. Images stay in the guest. If a tool needs a pointer press, Hush targets the center of a fresh native control in the same window. The suite never derives click locations from pictures.

Read `trials.json` for the calls, timings and results. The first readable view ends the launch interval. Task time includes all the actions and verification reads. Missing packages, ambiguous controls, timeouts, and unverified changes stay in the denominator. Any incomplete task fails the run. The container has 90 seconds. Launch and the task share a 40-call limit. A host timeout stops the suite because the guest might still be running. The remaining cases stay marked as unattempted.

The last ten apps form a separate transfer group. For failures, check the package’s desktop entries, the running app names after a launch error, and the native control frames used to check a press. All come from a disposable guest.

To add a case, include the package in the image and add a goal under its package name. Keep the actor independent of package names. Use disposable data and verify changes through Hush. Keep first attempts separate from repeated cases. This checks the tool on specified goals without a model.

On a Mac, run `scripts/quiet python3 -m unittest discover -s bench/desktop-linux` for the offline tests.
