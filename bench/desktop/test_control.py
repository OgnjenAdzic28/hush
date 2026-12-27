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

    def test_an_unavailable_list_needs_a_fresh_read_before_filtering(self):
        before = 't1 search = ""\ne1 list [disabled]\n  i1 row "Cap"\n  i2 row "Cloth"'
        busy = 't1 search = ""\ne1 list [disabled]\n  i2 row "Cloth"'
        during = before.replace('""', '"Cap"').split("\n  i2")[0]
        trial = self.rig(busy, before, during, before)
        trial.execute({"kind": "filter", "target": "Cap"})
        self.assertEqual([e["verb"] for e in trial.events[:4]], ["observe", "act", "observe", "act"])
        self.assertEqual(trial.events[1]["steps"], ["--full", 'wait text "Cap" within 18s'])
        invalid = self.rig(busy, busy)
        with self.assertRaises(Blocked):
            invalid.execute({"kind": "filter", "target": "Cap"})
        self.assertFalse(
            any(v["steps"][-1].startswith("set ") for v in invalid.events if v["verb"] == "act")
        )
        with self.assertRaises(Blocked):
            self.rig(busy, busy.replace("Cloth", "Consent")).execute(
                {"kind": "filter", "target": "Cap"}
            )

    def test_a_choice_can_open_on_another_window_of_the_same_app(self):
        settings = '# Utility also has window "Document (Wide)" open (name one with window)\n# Utility · window "General" 45x60\np1 popup = "Automatic"'
        main = '# Utility · window "Document (Wide)" 50x65\np2 popup = "Wide"'
        task = {"kind": "choice", "options": ["Narrow", "Wide"]}
        more = settings.replace('window "Document (Wide)"', 'window "Status", "Document (Wide)"')
        for header in [settings, more]:
            trial = self.rig(header, main, main, main.replace("Wide", "Narrow"), main)
            trial.execute(task)
            self.assertEqual(trial.events[3]["steps"], ["--full", 'pick p2 "Narrow"'])
        for header in [more.replace("Status", "Another (Wide)"), more.replace("Status", "Narrow")]:
            trial = self.rig(header)
            with self.assertRaises(Blocked):
                trial.execute(task)
            self.assertEqual(len(trial.events), 1)
        for wrong in [settings, main.replace("Wide", "Narrow"), main + '\nb2 button "Allow access"']:
            invalid = self.rig(settings, main, wrong)
            with self.assertRaises(Blocked):
                invalid.execute(task)
            self.assertFalse(any(e["verb"] == "act" for e in invalid.events))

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
