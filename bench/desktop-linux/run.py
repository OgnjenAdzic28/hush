"""Each container is discarded when its sole trial ends."""

import json
import os
from pathlib import Path
import subprocess


def run(package):
    result = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--init",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--tmpfs",
            "/tmp:mode=1777",
            "--tmpfs",
            "/home/ubuntu:uid=1000,gid=1000,mode=700",
            "hush-trial",
            package,
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode:
        return dict(
            package=package,
            verified=False,
            blocked="container exit " + str(result.returncode),
            diagnostic=result.stderr[-700:],
        )
    return decode(package, result.stdout)


def decode(package, output):
    # Children of the session bus can write startup messages on stdout.
    records = [
        line.removeprefix("HUSH-RESULT ")
        for line in output.splitlines()
        if line.startswith("HUSH-RESULT ")
    ]
    if len(records) == 1:
        try:
            data = json.loads(records[0])
            if (
                isinstance(data, dict)
                and data.get("package") == package
                and type(data.get("verified")) is bool
            ):
                return data
        except ValueError:
            pass
    return dict(package=package, verified=False, blocked="missing or invalid trial record")


def main():
    if not (
        os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
        and os.environ.get("RUNNER_OS") == "Linux"
        and os.environ.get("GITHUB_ACTIONS") == "true"
    ):
        raise SystemExit("Requires a hosted Linux runner")
    path = Path(os.environ["RUNNER_TEMP"]) / "trials.json"
    cases = json.loads(Path(__file__).with_name("tasks.json").read_text())
    all_trials = {key: dict(package=key, verified=False, blocked="not run") for key in cases}
    path.write_text(json.dumps(all_trials, indent=2))
    for package in cases:
        entry = all_trials[package] = run(package)
        path.write_text(json.dumps(all_trials, indent=2))
        print(package, "verified" if entry["verified"] else entry.get("blocked", "failed"))
    successes = sum(t["verified"] for t in all_trials.values())
    print(f"{successes}/{len(cases)} tasks verified")


if __name__ == "__main__":
    main()
