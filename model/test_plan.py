"""Bind every instruction to the right window, or return no plan at all."""

import json
import unittest

from plan import Section, decode, plan
from suggest import Suggestion

EDITOR = (
    '# Example · window "Editor" 480x322\n'
    'e1 window "Editor"\n'
    '  t1 field "Title" = ""\n'
    '  c1 checkbox "Snap" = off\n'
    '  b1 button "Preview"\n'
)
VIEWER = (
    EDITOR.replace("Example", "Viewer").replace("Editor", "Clip").replace("b1", "b4")
)
REQUEST = 'In "Clip"\nCheck Snap\nClick Preview\nIn "Editor"\nSet Title to "In Paris"'


class PlanTests(unittest.TestCase):
    def test_distinct_views_with_repeated_names_and_refs(self):
        expected = (
            Section(
                1,
                "Clip",
                (Suggestion("ON", "c1", None), Suggestion("CLICK", "b4", None)),
            ),
            Section(0, "Editor", (Suggestion("SET", "t1", "In Paris"),)),
        )
        self.assertEqual(plan(REQUEST, [EDITOR, VIEWER]), expected)
        self.assertEqual(plan(REQUEST + "\n", [EDITOR, VIEWER]), expected)
        switched = plan(REQUEST, [VIEWER, EDITOR])
        self.assertEqual([s.index for s in switched], [0, 1])
        self.assertEqual(switched[0].actions, expected[0].actions)

    def test_missing_ambiguous_or_invalid_view(self):
        for views in [
            [EDITOR],
            [EDITOR, VIEWER, VIEWER.replace("Viewer", "Other")],
            [EDITOR, VIEWER.replace("Clip", "clip")],
            [EDITOR, VIEWER + "  … 2 more rows"],
            [EDITOR, VIEWER + '  b2 button "Preview"'],
            [EDITOR.replace('= ""', '= "" [disabled]'), VIEWER],
            [EDITOR, "# delta\n" + VIEWER],
            [EDITOR, VIEWER, VIEWER + EDITOR],
        ]:
            self.assertIsNone(plan(REQUEST, views), views)

    def test_no_partial_plans(self):
        for text in [
            REQUEST.replace("Check Snap", "Do not check Snap"),
            REQUEST.replace("Title", "Unknown"),
            REQUEST.replace("Click Preview", "Uncheck Snap"),
            REQUEST.replace("Check Snap\nClick Preview", "Click Preview\nCheck Snap"),
            REQUEST.replace("Check Snap", "Scroll down"),
            REQUEST.replace('In "Editor"', 'In "Clip"'),
            REQUEST.replace('In "Editor"', 'In "Editor"\n'),
            REQUEST + '\nIn "Clip"',
            REQUEST + '\nIn "Clip"\nClick Preview',
            REQUEST + "\nUnknown",
            REQUEST.split("\n", 1)[1],
            'In "Clip"',
            "",
        ]:
            self.assertIsNone(plan(text, [EDITOR, VIEWER]), text)

    def test_json_lines(self):
        request = {"instruction": REQUEST, "observations": [EDITOR, VIEWER]}
        answer = decode(json.dumps(request))
        self.assertEqual(answer[1]["actions"][0]["value"], "In Paris")
        for obj in [
            {},
            request | {"extra": True},
            request | {"observations": [None]},
            [request],
        ]:
            self.assertIsNone(decode(json.dumps(obj)))
        self.assertIsNone(decode("!"))


if __name__ == "__main__":
    unittest.main()
