"""Fast negative checks. No simulated result counts toward the live score."""

import unittest

from control import Blocked, Control


class Proof(unittest.TestCase):
    def rig(self, *screens):
        reads = iter(screens)

        def run(verb, *args):
            if verb == "observe":
                return next(reads)
            return "# 1/1 steps · 0.02s\n"

        return Control(run, str, [])

    def test_search_must_change_results_too(self):
        before = 't1 search = ""\ni1 row "Tree"\ni2 row "Cloud"'
        ignored = before.replace('""', '"Tree"')
        with self.assertRaisesRegex(Blocked, "no evidence"):
            self.rig(before, ignored, before).execute({"kind": "filter", "target": "Tree"})
        self.rig(before, ignored.split("\ni2")[0], before).execute({"kind": "filter", "target": "Tree"})

    def test_every_visit_changes_and_restores(self):
        def screen(on):
            return "\n".join(
                f'i{i} row "{name}"' + (" [selected]" if name == on else "")
                for i, name in enumerate("ABC")
            )

        task = {"kind": "visit", "choices": ["B", "C"], "count": 2}
        self.rig(*map(screen, "ABCA")).execute(task)
        for drift in ["AACA", "ABBA", "ABCB"]:
            with self.assertRaises(Blocked):
                self.rig(*map(screen, drift)).execute(task)

    def test_control_must_be_unique(self):
        screen = 'p1 popup "Type" = "Large"'
        task = {"kind": "choice", "options": ["Small", "Large"]}
        with self.assertRaises(Blocked):
            self.rig(screen + '\np2 popup "Other" = "Small"').execute(task)
        with self.assertRaises(Blocked):
            self.rig(screen, screen).execute(task)
        self.rig(screen, 'p2 popup "Type" = "Small"', screen).execute(task)

    def test_no_acceptance_for_prompt(self):
        screen = 'e1 dialog "Would you allow access?"\n  b1 button "Allow"\n  b2 button "Continue"'
        trial = self.rig(screen)
        with self.assertRaises(Blocked):
            trial.execute({"kind": "filter", "target": "Brand", "entry": "new"})
        self.assertEqual([e["verb"] for e in trial.events], ["observe"])
        trial = self.rig(screen.replace("Would you allow access?", "What’s New? See privacy policy"))
        with self.assertRaises(Blocked):
            trial.execute({"kind": "filter", "target": "Brand", "entry": "new"})
        self.assertEqual([e["verb"] for e in trial.events], ["observe"])
