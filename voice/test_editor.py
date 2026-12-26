import unittest
from hush_voice.editor import literal, document
from hush_voice.edits import edit_request
from hush_voice.calculator import calculation


class CodeValues(unittest.TestCase):
    def test_explicit_literal(self):
        edit = edit_request("change retries from 3 to 5")
        self.assertEqual(literal(edit, "  retries: 3,"), ("3", "5", "  retries: 5,"))
        color = edit_request("set palette from Copper to Blue")
        self.assertEqual(literal(color, '  "palette": "copper"'),
                         ("copper", "blue", '  "palette": "blue"'))

    def test_ambiguous_or_executable_changes_are_rejected(self):
        edit = edit_request("change retries from 3 to 5")
        for text in ("retries: 4", "retries: 3,\nother: 3", "retries: 3,\nretries: 4",
                     "retries: 3 - 1", "other: 3", "retries: 30"):
            self.assertIsNone(literal(edit, text))
        for value in ("print()", "False", "1+2", "05"):
            self.assertIsNone(literal(edit_request("change retries from 3 to " + value), "retries: 3"))

    def test_no_terminal_or_chat(self):
        screen = '# Visual Studio Code · window "values.py" 600x300\nt1 textarea "values.py" = "retries = 3"'
        self.assertEqual(document(screen), ("t1", "retries = 3"))
        self.assertIsNone(document(screen.replace('textarea "values.py"', 'textarea "Chat"')))
        self.assertIsNone(document(screen + " (3000 chars)"))

    def test_grouped_currency(self):
        _, expr = calculation("calculate split the $1,200 from the concert between the four of us.",
                              ["Calculator"])
        self.assertEqual(expr, "1200 ÷ 4")
        self.assertIsNone(calculation("calculate split $1,20 three ways", ["Calculator"]))
