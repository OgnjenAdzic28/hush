"""Both expected actions and literal text must match before a test can run."""

from pathlib import Path
import json
import unittest
from language import predict


class Commands(unittest.TestCase):
    def test_frozen_requests_decode_to_authorized_goals(self):
        here = Path(__file__).parent
        goals = json.loads((here / "tasks.json").read_text())
        for name, request in json.loads((here / "prompts.json").read_text()).items():
            with self.subTest(name=name):
                self.assertEqual(predict(request), goals[name])

    def test_ambiguous_or_irreversible_requests_are_rejected(self):
        for request in [
            'Visit "Send" then "Undo"',
            'Actually switch to "A" then "B"',
            'Do not write "Bob" then replace that with "Tom"',
            'Type "OK" and "Later" into the chat',
            'Switch to "one" then "two" or "three"',
            'Write "draft" then "new" and save',
            "Add 3 plus 5",
            'Compare "A" with "B"',
        ]:
            with self.subTest(request=request):
                self.assertIsNone(predict(request))
