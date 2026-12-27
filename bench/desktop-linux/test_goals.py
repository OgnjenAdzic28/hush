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
            [
                ("scroll e4 up 2",),
                ("select i4",),
                ("select i3",),
                ("scroll e9 down 2",),
                ("select i1",),
            ],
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

    def test_restore_the_active_tab_in_the_same_group(self):
        def view(first):
            return (
                'e1 tabs\n  p1 tab "One"'
                + first[0]
                + '\n    e2 tabs\n      p2 tab "Nested" [selected]'
                + '\n  p3 tab "Two"'
                + first[1]
                + '\n  p4 tab "Three"'
                + first[2]
            )

        a, b, c = [view([" [selected]" if x == i else "" for x in range(3)]) for i in range(3)]
        self.drive(["visit_restore", "Two", "Three"], [a, b, c, a])

    def test_mixed_tool_and_unrelated_disabled_state_are_insufficient(self):
        start = 'b1 button "Pick" [checked]\nb2 button "Crop"'
        end = 'b1 button "Pick"\nb2 button "Crop" [checked]'
        self.drive(["visit", "Crop", "Pick"], [start, end, start])
        for state in ["mixed", "disabled", "busy"]:
            with self.assertRaises(Blocked):
                self.drive(["visit", "Crop", "Pick"], [start, end.replace("checked", state)])

    def test_ignore_a_numeric_button_next_to_a_display(self):
        def view(value):
            return (
                'e1 window\n  e2 window "'
                + value
                + '"\n  b1 button "5"\n  b2 button "10"\n'
                + "\n".join(
                    f'  b{i} button "{label}"'
                    for i, label in enumerate(["2", "3", "add", "multiply", "result"], 3)
                )
            )

        task = ["math", "2", "+", "3", "5", "*", "2", "10"]
        self.drive(task, map(view, ["0", "5", "10"]))
        with self.assertRaises(Blocked):
            self.drive(task, map(view, ["0", "5", "5"]))

    def test_a_search_heading_is_not_proof_of_the_symbol(self):
        before = 't1 search = ""\ne1 group "Names"\ne2 text "Search the list"'
        after = 't1 search = "smiling face with halo"\ne1 group "Search Results"'
        for scores, verified in [
            ([0.1, 0.93, 0.1], True),
            ([0.1, 0.22], False),
            ([0.99], False),
            ([0.1, 0.9, 0.8], False),
        ]:
            frames = iter(scores)
            screens = iter([before, after, before, before])

            def call(verb, *args):
                if verb == "observe":
                    return next(screens)
                return str(next(frames)) if verb == "see" else ""

            try:
                solve(call, ["search", "smiling face with halo"])
            except Blocked:
                self.assertFalse(verified)
            else:
                self.assertTrue(verified)
