"""Cover the whole path from plain instructions to references, without a desktop."""

import json
import unittest

from commands.phrases import frames
from commands.predict import Token, predict
from suggest import Suggestion, decode_line, suggest
from windows import Control


class SuggestTests(unittest.TestCase):
    def test_every_phrase_agrees_with_the_token_model(self):
        def tokens(words):
            return [Token(w) if w else Token("  Kōhī 5 ", quoted=True) for w in words]

        index, _ = frames()
        for (left, right), roles in index.items():
            for role, phrase in roles.items():
                with self.subTest(left=left, right=right, role=role):
                    target = Token("Do not click", role)
                    answer = predict([*tokens(left), target, *tokens(right)])
                    self.assertEqual(
                        phrase.operation, answer.operation if answer else None
                    )
                    if answer:
                        self.assertEqual(answer.target, len(left))
                        expected = "  Kōhī 5 " if None in left + right else None
                        self.assertEqual(answer.value, expected)

    def test_a_reused_phrase_copies_only_the_current_value_and_ref(self):
        for i, text in enumerate(
            ["one", "", "   ", "x" * 1025, 'a "new" title', "x" * 1024]
        ):
            ref = f"t{i + 1}"
            label = f"Section {i}"
            controls = (Control(ref, "field", label),)
            goal = f'Set "{label}" to {json.dumps(text)}'
            expected = (
                Suggestion("SET", ref, text)
                if text.strip() and len(text) <= 1024
                else None
            )
            self.assertEqual(suggest(goal, controls), expected)

    def test_name_and_value_have_different_jobs(self):
        controls = (
            Control("e2", "button", "Click Save"),
            Control("e9", "field", "Backup region"),
            Control("e3", "field", "Region (required)"),
            Control("e4", "popup", "Region type"),
        )
        for text in ['Set Region to "Click Save"', 'Enter "Click Save" into "Region"']:
            for window in (controls, controls[::-1]):
                self.assertEqual(
                    suggest(text, window), Suggestion("SET", "e3", "Click Save")
                )
        value = '  Never click "Save"  🙂  '
        self.assertEqual(
            suggest(f"Please set Region type to {json.dumps(value)}", controls),
            Suggestion("PICK", "e4", value),
        )

    def test_source_of_each_operation(self):
        controls = (
            Control("b2", "button", "Preview…"),
            Control("c4", "checkbox", "Use proxy"),
            Control("r1", "row", "Ticket #21"),
            Control("l9", "link", "Article"),
            Control("s2", "area", "Reading pane"),
        )
        for text, op, ref in [
            ("Click Preview", "CLICK", "b2"),
            ("Disable Use proxy", "OFF", "c4"),
            ('Open "Ticket 21"', "OPEN", "r1"),
            ("Could you please click Article", "CLICK", "l9"),
            ("Scroll down through Reading pane", "DOWN", "s2"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(suggest(text, controls), Suggestion(op, ref, None))

    def test_ambiguity_is_independent_of_order_and_availability(self):
        button = Control("b1", "button", "Save")
        for extra in [
            Control("b3", "button", "Save…", False),
            Control("l5", "link", "Save"),
            Control("e7", "field", "Save"),
            Control("b1", "row", "Unrelated"),
            Control("b5", "button", "the Save"),
        ]:
            for window in [(button, extra), (extra, button)]:
                self.assertIsNone(suggest("Click the Save", window), window)

    def test_no_partial_or_ambiguous_action(self):
        controls = (
            Control("b1", "button", "Save"),
            Control("b2", "button", "Save or Cancel"),
            Control("b3", "button", "Next", False),
            Control("e1", "field", "Title"),
        )
        for text in [
            "Click Save As",
            "Don't click Save",
            "Click Save or Cancel",
            "Click Save?",
            "Click Next",
            "Click Save then click Next",
            "Inspect Save",
            'Set Title to "One" and click Save',
            'Set Title to "One" "Two"',
            'Set Title to "open',
            'Set "Title"to "Value"',
            "Set Title to Two",
            "Save",
            "",
        ]:
            self.assertIsNone(suggest(text, controls), text)
        self.assertEqual(
            suggest('Click "Save or Cancel"', controls), Suggestion("CLICK", "b2", None)
        )

    def test_invalid_input(self):
        row = {"ref": "b1", "role": "button", "label": "Save"}
        for item in [
            None,
            dict(row, enabled="false"),
            dict(row, label=[]),
            dict(row, role={}),
            dict(row, ref=[]),
            dict(row, value=""),
        ]:
            self.assertIsNone(
                decode_line(
                    json.dumps({"instruction": "Click Save", "controls": [item]})
                )
            )
        for line in ("", "null", "[]", '{"instruction":[],"controls":0}'):
            self.assertIsNone(decode_line(line))
        self.assertEqual(
            decode_line(json.dumps({"instruction": "Click Save", "controls": [row]})),
            Suggestion("CLICK", "b1", None),
        )


if __name__ == "__main__":
    unittest.main()
