"""The checker consumes a new observation after each action."""

import unittest
from unittest.mock import patch

from goals import Blocked, solve


class Outcomes(unittest.TestCase):
    def drive(self, task, views):
        reads = iter(views)
        self.commands = []

        def call(verb, *args):
            if verb == "observe":
                return next(reads)
            self.commands.append(args)
            return "# 1/1 steps · 0.02 s"

        with patch("goals.monotonic", side_effect=range(0, 30, 2)):
            solve(call, task)

    def test_each_draft_is_read_back(self):
        task = ["draft", "first", "next"]
        views = ['t1 textarea = ""', 't2 textarea = "first"', 't2 textarea = "next"']
        self.drive(task, views)
        self.assertEqual(self.commands, [('set t1 "first"',), ('set t2 "next"',)])
        with self.assertRaisesRegex(Blocked, "not verified"):
            self.drive(task, views[:2] + views[1:2])

    def test_ambiguous_editor_stops_before_writing(self):
        with self.assertRaises(Blocked):
            self.drive(["draft", "first", "next"], ['t1 textarea = ""\nt2 textarea = ""'])
        self.assertFalse(self.commands)

    def test_a_match_and_unchanged_results_do_not_prove_a_filter(self):
        before = 't1 search = ""\ni1 row "Birch"\ni2 row "Oak"'
        with self.assertRaisesRegex(Blocked, "not verified"):
            self.drive(["search", "Oak"], [before, before.replace('""', '"Oak"')])

    def test_selection_must_move_and_return(self):
        def view(selected):
            return "\n".join(
                f'i{i} row "{n}"' + (" [selected]" if n == selected else "")
                for i, n in enumerate("ABC", 1)
            )

        self.drive(["visit_restore", "B", "C"], map(view, "ABCA"))
        with self.assertRaisesRegex(Blocked, "not verified"):
            self.drive(["visit_restore", "B", "C"], map(view, "ABCC"))
