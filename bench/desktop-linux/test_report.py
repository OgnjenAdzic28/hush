import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from run import collect, decode, main, run


class Results(unittest.TestCase):
    def test_accept_one_identified_result_even_with_noisy_children(self):
        events = [
            {"verb": v, "code": 0, "reply": "ok"} for v in ("observe", "observe", "act", "observe")
        ]

        def record(items):
            return (
                "HUSH-RESULT "
                + json.dumps({"package": "p", "verified": True, "events": items, "start_index": 1})
                + "\n"
            )

        ok = record(events)
        self.assertTrue(decode("p", "Registry started\n" + ok + "shutdown\n")["verified"])
        for text in (
            "",
            "HUSH-RESULT {",
            ok + ok,
            ok.replace('"p"', '"another"'),
            ok.replace("true", '"true"'),
            record(events[:-1]),
            record([events[0]] * 5),
            record([*events[:-1], dict(events[-1], code=1)]),
        ):
            self.assertFalse(decode("p", text)["verified"])

    def test_timeout_records_the_app_and_stops_before_the_next_desktop(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.json"
            with patch("run.run", side_effect=subprocess.TimeoutExpired("docker", 120)) as start:
                trials = collect(["editor", "calculator"], path)
            start.assert_called_once_with("editor")
            self.assertEqual(json.loads(path.read_text()), trials)
            self.assertEqual(trials["editor"]["blocked"], "host timeout")
            self.assertEqual(trials["calculator"]["blocked"], "not run")
            self.assertFalse(any(v["verified"] for v in trials.values()))

    def test_host_refuses_before_starting_a_container(self):
        with patch.dict(os.environ, {}, clear=True), patch("run.subprocess.run") as start:
            with self.assertRaises(SystemExit):
                main()
            start.assert_not_called()

    def test_trial_cannot_see_network_or_host_mounts(self):
        with patch("run.subprocess.run", return_value=subprocess.CompletedProcess([], 137)) as start:
            self.assertFalse(run("sample")["verified"])
        args = start.call_args.args[0]
        for arg in (
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--rm",
            "--security-opt=no-new-privileges",
        ):
            self.assertIn(arg, args)
        self.assertFalse(set(args) & {"--mount", "-v", "--volume", "--privileged"})
