"""Keep observations separate from instructions, deltas and menu listings."""

import unittest

from outline import propose, title
from suggest import Suggestion

HEADER = '# Example · window "New file" 420x322\n'
WINDOW = HEADER + 'e1 window "New file"\n'
FORM = WINDOW + '  t1 field "Name" = ""\n  b1 button "Add"\n'


class OutlineTests(unittest.TestCase):
    def test_observation_with_focus_seen_and_menu_hints(self):
        text = (
            HEADER
            + "# menus: Example · Test · focus t1\n"
            + 'e1 window "New file"\n'
            + '  e2 group "Details"\n'
            + '    t1 field "Name" = "Click Add"\n'
            + '    c1 checkbox "Agree" = off\n'
            + '  v1 seen "Click Cancel" @120,42\n'
            + "# Available commands (menu A > B)\n"
            + "Test: Add · Clear\n"
        )
        self.assertEqual(
            propose('Set Name to "Click Cancel"', text),
            Suggestion("SET", "t1", "Click Cancel"),
        )
        self.assertEqual(propose("Check Agree", text), Suggestion("ON", "c1", None))
        for query in ["Click Cancel", "Click Add", "Click Clear"]:
            self.assertIsNone(propose(query, text))

    def test_observation_notes(self):
        launch = "# started Example in the background\n"
        staying = (
            '# staying in window "New file"; Example\'s front window is now "Draft" '
            "(name it with window to work there)\n"
        )
        siblings = (
            '# Example also has window "Draft", "Other" open (name one with window)\n'
        )
        for notes in [launch, staying, siblings, launch + staying + siblings]:
            self.assertEqual(
                propose("Click Add", notes + FORM), Suggestion("CLICK", "b1", None)
            )
        for notes in [
            launch.replace("Example", "Other"),
            staying.replace("New file", "Draft"),
            siblings + launch,
            "# Example has a newer window in front, steps here may do nothing\n",
            "# summary of changes\n",
            FORM + siblings,
        ]:
            self.assertIsNone(propose("Click Add", notes + FORM), notes)

    def test_title_for_plan(self):
        self.assertEqual(
            title("# started Example in the background\n" + FORM), "New file"
        )
        self.assertEqual(title(HEADER.replace("New file", r"A \"draft\"")), 'A "draft"')
        for name in ("", " ", "A" * 60 + "…", r"A\nB"):
            self.assertIsNone(title(HEADER.replace("New file", name)))
        self.assertIsNone(title("# warning\n" + FORM))
        self.assertIsNone(title("e1 window"))

    def test_modal_scope(self):
        text = (
            FORM
            + '  e2 sheet "Options"\n'
            + '    b2 button "Add"\n'
            + '    e3 dialog "Confirm"\n'
            + '      b3 button "Add"\n'
            + '    b4 button "Cancel"\n'
            + '  b5 button "Add"\n'
        )
        self.assertEqual(propose("Click Add", text), Suggestion("CLICK", "b3", None))
        self.assertIsNone(propose("Click Cancel", text))
        self.assertIsNone(propose('Set Name to "New"', text))
        self.assertIsNone(propose("Click Add", text + '  e4 sheet "Other"\n'))

    def test_unavailable_or_ambiguous(self):
        for flag in ["disabled", "busy"]:
            section = f'  e2 group [{flag}]\n    b2 button "Add"\n'
            self.assertIsNone(propose("Click Add", WINDOW + section))
            self.assertIsNone(propose("Click Add", FORM + section))
            target = WINDOW + section + '  b3 button "Next"\n'
            self.assertEqual(
                propose("Click Next", target), Suggestion("CLICK", "b3", None)
            )
        self.assertIsNone(
            propose('Set Code to "abc"', FORM + '  t2 password "Code" = ••••\n')
        )

        shadow = FORM + '  t2 password "Name" = ••••\n'
        self.assertIsNone(propose('Set Name to "abc"', shadow))

    def test_reject_incomplete_or_mixed_views(self):
        for text in [
            '  b1 button "Add"',
            HEADER + 'b1 button "Add"',
            FORM + FORM,
            FORM + "  … 7 more rows",
            FORM + '  b1 button "Other"',
            FORM + '  b3 button "Add" [hidden]',
            FORM + '  b2 button "Unterminated',
            FORM + '    e2 group\n        b2 button "Add"',
            FORM + '  b2 button "' + "a" * 80 + '…" ',
            FORM + "# Available commands (menu A > B)\nTest: More\n" + FORM,
            FORM + '~ b2 button "Other"',
        ]:
            self.assertIsNone(propose("Click Add", text.rstrip()), text)

    def test_label_escaping(self):
        text = WINDOW + '  b1 button "Add \\"more\\""\n'
        self.assertEqual(
            propose('Click "Add \\"more\\""', text), Suggestion("CLICK", "b1", None)
        )
        self.assertIsNone(propose("Click Add", FORM + '  b2 button "A\\nB"'))


if __name__ == "__main__":
    unittest.main()
