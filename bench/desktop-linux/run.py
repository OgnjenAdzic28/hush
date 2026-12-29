"""Each container is discarded when its sole trial ends."""

import json
import os
import subprocess
from pathlib import Path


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
        check=False,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode:
        return {
            "package": package,
            "verified": False,
            "blocked": "container exit " + str(result.returncode),
        }
    return decode(package, result.stdout)


def has_proof(data):
    events = data.get("events")
    start = data.get("start_index")
    if (
        data.get("blocked")
        or not isinstance(events, list)
        or type(start) is not int
        or not 0 < start < len(events) <= 40
    ):
        return False
    if not all(
        isinstance(ev, dict)
        and ev.get("code") == 0
        and isinstance(ev.get("reply"), str)
        and (ev["reply"] or ev.get("verb") == "see")
        and ev.get("verb") in ("observe", "act", "see", "controls")
        for ev in events
    ):
        return False
    return (
        events[start]["verb"] == "observe"
        and bool(events[-1]["reply"].strip())
        and events[-1]["verb"] in {"observe", "see"}
        and any(e["verb"] == "act" for e in events[start + 1 : -1])
    )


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
                and (not data["verified"] or has_proof(data))
            ):
                return data
        except ValueError:
            pass
    return {"package": package, "verified": False, "blocked": "missing or invalid trial record"}


def collect(cases, path):
    all_trials = {key: {"package": key, "verified": False, "blocked": "not run"} for key in cases}
    path.write_text(json.dumps(all_trials, indent=2))
    for package in cases:
        try:
            entry = all_trials[package] = run(package)
        except subprocess.TimeoutExpired:
            # We cannot establish that the old container stopped. Never start
            # another desktop on this runner after losing the Docker client.
            all_trials[package]["blocked"] = "host timeout"
            path.write_text(json.dumps(all_trials, indent=2))
            break
        path.write_text(json.dumps(all_trials, indent=2))
        print(package, "verified" if entry["verified"] else entry.get("blocked", "failed"))
    return all_trials


def main():
    if not (
        os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
        and os.environ.get("RUNNER_OS") == "Linux"
        and os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("GITHUB_RUN_ID", "").isdigit()
        and Path.home() == Path("/home/runner")
        and Path.cwd() == Path(os.environ.get("GITHUB_WORKSPACE", "/")).resolve()
        and Path.cwd().is_relative_to("/home/runner/work")
        and Path(os.environ.get("RUNNER_TEMP", "/")).resolve() == Path("/home/runner/work/_temp")
    ):
        raise SystemExit("Requires a hosted Linux runner")
    path = Path(os.environ["RUNNER_TEMP"]) / "trials.json"
    cases = json.loads(Path(__file__).with_name("tasks.json").read_text())
    all_trials = collect(cases, path)
    successes = sum(t["verified"] for t in all_trials.values())
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(f"### {successes}/{len(cases)} tasks verified\n", file=summary)
        for package, trial in all_trials.items():
            outcome = "verified" if trial["verified"] else "incomplete"
            print(f"- {package} · {outcome}", file=summary)
    if successes != len(cases):
        raise SystemExit("Incomplete tasks. See trials.json for evidence.")


if __name__ == "__main__":
    main()
