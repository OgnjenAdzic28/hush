"""No browser, trained service or network required."""

import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from windows import Control

from browser import rank, train
from browser.recordings import demonstrated, snapshot


class Ranking(unittest.TestCase):
    def test_use_the_operation_to_resolve_a_shared_name(self):
        controls = (
            Control("5", "textbox", "Destination"),
            Control("4", "link", "Destination"),
            Control("6", "button", "Cancel"),
        )
        self.assertEqual(rank("Enter destination", controls)[0].ref, "5")
        self.assertEqual(rank("Open destination", controls)[0].ref, "4")

    def test_label_beats_a_more_common_role(self):
        controls = (
            Control("a", "button", "Previous"),
            Control("b", "link", "Rivière"),
            Control("c", "textbox", "City"),
        )
        self.assertEqual(rank('Open "Rivière"', controls)[0].ref, "b")

    def test_preserve_ambiguity_and_respect_the_current_turn(self):
        controls = (Control("a", "button", "More"), Control("b", "button", "More"))
        one, two = rank("Open more", controls)
        self.assertEqual(one.score, two.score)
        used = frozenset({"a"})
        self.assertEqual(rank("Open more", controls, used=used)[0].ref, "b")
        self.assertEqual(rank("Open more", controls), (one, two))

    def test_ignore_disabled_and_unnamed_suggestions(self):
        controls = (
            Control("a", "button", "Details", False),
            Control("b", "button", "  "),
            Control("c", "link", "Details"),
        )
        self.assertEqual([m.ref for m in rank("Open details", controls)], ["c"])
        self.assertEqual(rank("Open details", controls[:2]), ())

    def test_invalid_bindings_do_not_receive_a_ranking(self):
        c = Control("a", "link", "Code")
        self.assertEqual(rank("Open code", (c, c)), ())
        self.assertEqual(rank("Open code", (Control("", "button", "Code"),)), ())
        self.assertEqual(rank("  ", (c,)), ())
        self.assertEqual(rank("Open code", (c,), used=frozenset({"old"})), ())

    def test_refs_and_order_do_not_change_the_scores(self):
        controls = (
            Control("41", "checkbox", "Mountain"),
            Control("8", "link", "River"),
            Control("92", "button", "Cloud"),
        )
        other = tuple(
            Control(str(i), c.role, c.label) for i, c in enumerate(reversed(controls))
        )
        q = "Select mountain"
        scores = {c.ref: c.score for c in rank(q, controls)}
        for entry in rank(q, other):
            self.assertEqual(entry.score, scores[controls[2 - int(entry.ref)].ref])


class Recordings(unittest.TestCase):
    def test_skipped_actions_can_still_invalidate_a_snapshot(self):
        tree = snapshot('- button "Share" [ref=e1]\n- link "Details" [ref=e2]')
        for action in (
            "page.locator('e1').click()",
            "page.locator('e1').dblclick()",
            "page.locator('e9').press('Enter')",
        ):
            with self.subTest(action=action):
                program = action + "; page.locator('e2').click()"
                self.assertEqual(list(demonstrated("Open details", program, tree)), [])

    def test_validate_references_and_forget_the_snapshot_after_navigation(self):
        view = snapshot('- textbox "Origin" [ref=e1]\n- button "Explore" [ref=e2]')
        program = "page.locator('e1').fill('x'); page.locator('e2').click(); page.locator('e1').click()"
        choices = list(demonstrated("Explore routes", program, view))
        self.assertEqual(
            [(used, answer) for *_, used, answer in choices], [((), 0), ((0,), 1)]
        )
        self.assertEqual(list(demonstrated("Click e1", program, view)), [])
        self.assertEqual(
            list(demonstrated("Explore", "page.locator('e9').click()", view)), []
        )
        self.assertEqual(snapshot('- link "One" [ref=e3]\n- link "Two" [ref=e3]'), {})


class DataUsage(unittest.TestCase):
    def test_evaluation_never_scores_the_full_fit(self):
        def row(name):
            return ("Open " + name, (Control("0", "link", name),), 0, frozenset())

        rows = {"train": [row("Reports")], "dev": [row("Finances")]}
        source = Path("recordings")
        with (
            patch.object(train, "screens", side_effect=lambda path, fold: rows[fold]),
            patch.object(train, "train", side_effect=list),
            patch.object(train, "rank_with", return_value=()) as score,
            redirect_stdout(StringIO()),
        ):
            self.assertEqual(train.fit(source), rows["train"] + rows["dev"])
            train.evaluate(source)
        step, controls, _, used = rows["dev"][0]
        score.assert_called_once_with(rows["train"], step, controls, used)


if __name__ == "__main__":
    unittest.main()
