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

    def test_remember_an_offscreen_original_and_resolve_new_cell_refs(self):
        before = 'e4 table\ni1 cell "J" [selected]\ni2 cell "K"'
        above = 'e9 table\ni3 cell "A"\ni4 cell "B"'
        first = above.replace('"B"', '"B" [selected]')
        second = above.replace('"A"', '"A" [selected]')
        below = before.replace(" [selected]", "")
        self.drive(["visit_restore", "B", "A"], [before, above, first, second, below, before])
        self.assertEqual(
            self.commands,
            [("scroll e4 up 2",), ("click i4",), ("click i3",), ("scroll e9 down 2",), ("click i1",)],
        )
        with self.assertRaisesRegex(Blocked, "not found"):
            self.drive(["visit_restore", "B", "A"], [before, before])

    def test_two_distinct_results_needed_for_a_drawn_display(self):
        controls = "\n".join(f'b{i} button "{symbol}"' for i, symbol in enumerate("123+*="))
        task = ["math", "2", "+", "3", "5", "*", "2", "10"]

        def check(pictures):
            shots = iter(pictures)
            solve(lambda verb, *a: next(shots) if verb == "see" else controls, task)

        check(["0", "5.", "10"])
        for repeated in [["0", "5", "5"], ["5", "5", "10"], ["0", "3 + 2 = 5", "10"]]:
            with self.assertRaises(Blocked):
                check(repeated)

    def test_read_back_both_cells_by_address(self):
        def view(addr, v):
            return f't1 field = "{addr}"\ne1 group "Formula"\nt2 field = "{v}"'

        task = ["sheet", "A4", "3", "B4", "6"]
        stages = [view("A4", ""), view("B4", ""), view("A4", "3"), view("B4", "6")]
        self.drive(task, stages)
        for last in [view("A4", "6"), view("B4", "3")]:
            with self.assertRaises(Blocked):
                self.drive(task, [*stages[:3], last])
