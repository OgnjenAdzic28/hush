"""End-to-end Voice board checks with a fake app. No Hush process."""

import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from guest import Blocked
from voice_trial import Visit, checked_row, exercise


class Pair(unittest.TestCase):
    def simulate(self, mode, ignore=False):
        active = 1
        result = {"mode": mode, "selections": [], "calls": []}

        def call(name, *args):
            nonlocal active
            header = ""
            if name == "act":
                header = "# 1/1 steps · 0.05 s · settled in 22 ms\n"
                if not ignore:
                    active = int(args[-1].removeprefix("select i"))
                self.assertEqual("--full" in args, mode == "reuse")
                # Hush may also return the whole view for a large diff.
            labels = ["General", "Verbosity", "Navigation"]
            return (
                header
                + '# VoiceOver Utility · window "Tools" 600x400\n'
                + "\n".join(
                    f'i{i} row "{n}"' + (" [selected]" if i == active else "")
                    for i, n in enumerate(labels, 1)
                )
            )

        with patch.object(sys, "path", [str(Path(__file__).resolve().parents[2] / "voice"), *sys.path]):
            asyncio.run(exercise(Visit(call, "VoiceOver Utility", "Tools", result)))
        return result

    def test_exact_effects_and_fresh_final_read_for_both_arms(self):
        for mode, reads in [("ordinary", 8), ("reuse", 5)]:
            result = self.simulate(mode)
            self.assertEqual(result["selections"], ["General", "Verbosity", "Navigation", "General"])
            verbs = [event["verb"] for event in result["calls"]]
            self.assertEqual(verbs.count("act"), 3)
            self.assertEqual(verbs.count("observe"), reads)
            self.assertEqual(verbs[-1], "observe")

    def test_ignored_input_never_counts(self):
        for mode in ["ordinary", "reuse"]:
            with self.assertRaises(Blocked):
                self.simulate(mode, ignore=True)

    def test_no_unreviewed_or_ambiguous_input(self):
        def no_dispatch(*args):
            self.fail("unexpected action")

        trial = Visit(no_dispatch, "VoiceOver Utility", "Tools", {"calls": []})
        with self.assertRaises(ValueError):
            asyncio.run(trial.call("act", app=trial.app, steps=["select i3"]))
        screen = 'i1 row "One" [selected]\ni2 row "Two"\ni3 row "Two"'
        with self.assertRaises(Blocked):
            checked_row(screen, "Two", "One")
