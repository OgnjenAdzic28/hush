"""Regression cases for ambiguous, nested, and unnamed controls."""

import unittest

from control import Control
from guest import Blocked
from reading import parse


class Choice(unittest.TestCase):
    def control(self, *views):
        replies = iter(views)
        return Control(lambda cmd, *args: next(replies) if cmd == "observe" else "# 1/1 steps", str, [])

    def test_unnamed_row_keeps_selection_and_requires_one_label(self):
        nodes = list(
            parse('i1 row [selected]\n  t1 field = "West"\ni2 row\n  t2 field = "A"\n  t3 field = "B"')
        )
        self.assertTrue(nodes[0].selected)
        self.assertEqual(nodes[0].name, "West")
        self.assertEqual(nodes[2].name, "")

    def test_only_the_sole_nested_popup_can_supply_the_same_value(self):
        nested = 'p1 popup "Units" = "px"\n  p2 popup = "px"'
        task = {"kind": "choice", "options": ["px", "mm"]}
        trial = self.control(nested, nested.replace("px", "mm"), nested)
        trial.execute(task)
        self.assertEqual(trial.events[1]["steps"][-1], 'pick p2 "mm"')
        with self.assertRaises(Blocked):
            self.control(nested.replace("\n  ", "\n")).execute(task)
        with self.assertRaises(Blocked):
            self.control(nested.replace('p1 popup "Units" = "px"', 'p1 popup "Units" = "mm"')).execute(
                task
            )

    def test_changing_preview_must_match_the_button_being_visited(self):
        def preview(image):
            return f'e1 list\n  b1 button "A"\n  b2 button "B"\n  b3 button "C"\ne2 image "{image}"'

        task = {"kind": "visit", "count": 2, "choices": ["B", "C"]}
        self.control(*map(preview, "ABCA")).execute(task)
        for drift in ("AACA", "ABBA", "ABCC"):
            with self.assertRaises(Blocked):
                self.control(*map(preview, drift)).execute(task)

    def test_new_button_ignores_irrelevant_and_consequential_matches(self):
        trial = self.control()
        for label in ("Create New Document…", "New Project", "Create a New Project..."):
            trial.nodes = list(parse(f'b1 button "{label}"'))
            self.assertEqual(trial.new_button().ref, "b1")
        trial.nodes = list(parse('b1 button "Create New Account…"\nb2 button "New Subscription"'))
        self.assertIsNone(trial.new_button())
