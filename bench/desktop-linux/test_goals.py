"""The checker consumes a new observation after each action."""

import re
import unittest
from unittest.mock import patch

from goals import solve
from one import choose_entry
from view import Blocked


class Outcomes(unittest.TestCase):
    def drive(self, task, views, pictures=()):
        frames = iter(pictures)
        reads = iter(views)
        self.commands = []

        def call(verb, *args):
            if verb == "observe":
                return next(reads)
            if verb == "controls":
                return "50,80"
            if verb == "see":
                return str(next(frames))
            self.commands.append(args)
            return "# 1/1 steps · 0.02 s"

        with patch("view.monotonic", side_effect=range(0, 30, 2)):
            solve(call, task)

    def test_multiple_launchers_require_an_exact_package_entry(self):
        apps = {"draw": "New draw", "draw-test": "Draft"}
        self.assertEqual(choose_entry("draw", apps), "New draw")
        self.assertEqual(choose_entry("writer", {"editor": "New"}), "New")
        for options in [{}, apps]:
            with self.assertRaises(Blocked):
                choose_entry("dra", options)

    def test_named_buttons_in_table_cells_share_one_tool_palette(self):
        palette = "e1 table"
        for idx, title in enumerate(["Brush", "Pencil", "Ink"], 1):
            label = title + r"\nShortcut key: " + title[0]
            palette += f'\n  i{idx} cell "{label}"\n    b{idx} button "{label}"'

        def selected(i):
            return re.sub(rf'(b{i} button ".*")', r"\1 [checked]", palette)

        self.drive(["visit", "Pencil", "Ink"], [selected(i) for i in range(1, 4)])
        self.assertEqual(self.commands, [("click b2",), ("click b3",)])
        with self.assertRaises(Blocked):
            self.drive(["visit", "Pencil", "Ink"], [selected(1), selected(2), selected(2)])

    def test_only_start_from_a_selected_empty_template(self):
        blank = 'i1 cell "Blank Workbook" [selected]\nb2 button "Open Existing Document"'
        for wrong in [blank.replace(" [selected]", ""), blank + '\ne2 dialog "Warning"']:
            with self.assertRaises(Blocked):
                self.drive(["sheet", "A1", "21", "B1", "42"], [wrong])
            self.assertFalse(self.commands)
        with self.assertRaises(Blocked):
            self.drive(["sheet", "A1", "21", "B1", "42"], [blank, blank])
        self.assertEqual(self.commands, [("double i1",)])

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

    def test_labelled_button_wrappers_share_only_their_own_toolbar(self):
        before = (
            'e1 toolbar\n  e2 group "Ink"\n    b1 button "Ink" [checked]\n'
            '  e3 group "Wash"\n    b2 button "Wash"'
        )
        after = before.replace(" [checked]", "") + " [checked]"
        self.drive(["visit_restore", "Wash"], [before, after, before])
        for wrong in [
            before.replace("e1 toolbar", "e1 group"),
            before.replace("  e3", "e4 toolbar\n  e3"),
        ]:
            with self.assertRaises(Blocked):
                self.drive(["visit_restore", "Wash"], [wrong])
            self.assertEqual(self.commands, [])

    def test_numbered_line_requires_consistent_cursor_and_length(self):
        start = '# Local · window "new 3 - Test"\np1 tab "new 3"\nb1 button "UTF-8"'

        def draft(text):
            return (
                start
                + '\ne4 web "Editor"\n  e6 text "1 '
                + text
                + '"\ne7 text "Ln 1, Col 4    Sel 0 (1)    3 chars, 1 lines"'
            )

        self.drive(["draft", "red", "sky"], [start, draft("red"), draft("sky")], [""])
        for wrong in [draft("old"), draft("red").replace("3 chars", "4 chars")]:
            with self.assertRaises(Blocked):
                self.drive(["draft", "red"], [start, wrong], ["", ""])

    def test_clear_only_accepts_original_cell_prefix(self):
        start = 't1 search = ""\ne2 table\n  i1 cell "Bright"\n  i2 cell "Bright"'
        found = 't1 search = "Sky"\ne2 table\n  i3 cell "Sky blue"'
        later = start + '\n  i4 cell "White"'
        self.drive(["search", "Sky"], [start, found, later, later])
        with self.assertRaises(Blocked):
            self.drive(["search", "Sky"], [start, found, later, later.replace("i2", "i9")])

    def test_restore_the_first_row_when_the_grid_preserves_a_scroll_anchor(self):
        start = 't1 search = ""\ne2 table\n  i1 cell "Oak"\n  i2 cell "Pine"'
        found = 't1 search = "Sky"\ne2 table\n  i5 cell "Sky"'
        partial = start.replace('i1 cell "Oak"', 'i9 cell "Nuts"')
        self.drive(["search", "Sky"], [start, found, partial, partial, start, start])
        self.assertEqual(self.commands[-2:], [("scroll e2 up 64",)] * 2)

    def test_a_new_unsaved_note_must_be_blank(self):
        before = 'b1 button "New Note"\nb2 button "Save" [disabled]\nb3 button "Undo" [disabled]'
        self.drive(["draft", "An idea"], [before, 't1 textarea = ""', 't1 textarea = "An idea"'])
        self.assertEqual(self.commands, [("click b1",), ('set t1 "An idea"',)])
        with self.assertRaises(Blocked):
            self.drive(["draft", "An idea"], [before, 't1 textarea = "private"'])
        self.assertEqual(self.commands, [("click b1",)])

    def test_named_tools_must_be_unambiguous_and_really_checked(self):
        start = 'c1 checkbox "Draw Tool (D): Tip" = on\nc2 checkbox "Cut Tool: Tip" = off'
        end = start.replace(" = on", " = off").replace('"Cut Tool: Tip" = off', '"Cut Tool: Tip" = on')
        self.drive(["visit", "Cut", "Draw"], [start, end, start])
        with self.assertRaises(Blocked):
            self.drive(["visit", "Cut"], [start + '\nc3 checkbox "Cut" = off'])
        self.assertFalse(self.commands)

    def test_calculator_preview_requires_both_the_right_expression_and_answer(self):
        start = 't1 textarea = ""\ne2 text "Type an expression here"'
        first = 't1 textarea = "4+3"\ne3 text "Current result: 7"'
        second = 't1 textarea = "7*5"\ne3 text "Current result: 35"'
        case = ["math", "4", "+", "3", "7", "*", "5", "35"]
        self.drive(case, [start, first, second])
        self.assertEqual(self.commands, [('type "4+3"',), ("key ctrl+a", 'type "7*5"')])
        for wrong in [
            first,
            second.replace("7*5", "6*5"),
            second.replace("35", "28"),
            second + '\ne4 text "Current result: 34"',
        ]:
            with self.assertRaises(Blocked):
                self.drive(case, [start, first, wrong])

    def test_math_accepts_only_two_fresh_results_in_an_expression_editor(self):
        ui = 't1 textarea = ""\ne2 tabs "Calculator"'
        task = ["math", "4", "+", "3", "7", "*", "5", "35"]
        self.drive(task, [ui] * 3, ["", "7", "35"])
        self.assertEqual(self.commands, [('type "4+3"', "key Return"), ('type "*5"', "key Return")])
        for frames in [["", "4+3", "4+3"], ["", "7", "7", "7"]]:
            with self.assertRaises(Blocked):
                self.drive(task, [ui] * 3, frames)

    def test_search_closes_a_newly_opened_panel_and_recovers_prior_selection(self):
        start = 'b1 button "Search"\ni1 row "People" [selected]'
        opened = 'b1 button "Search" [checked]\nt1 field = ""\ne1 group "Search Results"'
        for restored in [start, start.replace("People", "Places")]:
            screens = [start, opened, opened.replace('""', '"rocket"'), opened, opened, restored]
            args = (["search", "rocket"], screens, [0.1, 0.96, 0.1])
            if restored == start:
                self.drive(*args)
            else:
                with self.assertRaises(Blocked):
                    self.drive(*args)
            self.assertEqual(self.commands[0], self.commands[-1])

    def test_empty_timeline_requires_a_visible_new_track_and_undo(self):
        start = '# Editor · window "Untitled"\ne1 window "Timeline"\ni1 row "<empty>"\nb1 button "Undo" [disabled]\nb2 button "Timeline Menu"'
        menu = start + '\nm1 menuitem "Add Video Track"'
        added = start.replace(" [disabled]", "") + '\ne2 text "V1"'
        for restored in [start, added]:
            screens = [start, menu, menu, added, restored]
            if restored == start:
                self.drive(["track", "Video Track"], screens, ["", ""])
            else:
                with self.assertRaises(Blocked):
                    self.drive(["track", "Video Track"], screens, ["", ""])

    def test_a_changed_category_may_require_a_newly_enabled_back_control(self):
        start = 't1 search = ""\nt2 combo "Food"\nb1 button "Back" [disabled]\ni1 cell "Carrot"'
        found = 't1 search = "Tree"\nt2 combo "Forest"\nb1 button "Back"\ni1 cell "Tree"'
        after = found.replace('= "Tree"', '= ""')
        self.drive(["search", "Tree"], [start, found, after, start, start])
        self.assertEqual(self.commands[-1], ("click b1",))
        with self.assertRaises(Blocked):
            self.drive(["search", "Tree"], [start, found, after, after])

    def test_a_search_heading_is_not_proof_of_the_symbol(self):
        before = 't1 search = ""\ne1 group "Names"\ne2 text "Search the list"'
        after = (
            't1 search = "smiling face with halo"\ne1 group "Search Results"\ne2 text "Search the list"'
        )
        for scores, verified in [
            ([0.1, 0.93, 0.1], True),
            ([0.1, 0.22], False),
            ([0.99], False),
            ([0.1, 0.9, 0.8], False),
        ]:
            try:
                self.drive(
                    ["search", "smiling face with halo"], [before, after, before, before], scores
                )
            except Blocked:
                self.assertFalse(verified)
            else:
                self.assertTrue(verified)
