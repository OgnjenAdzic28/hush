import unittest
from paired import pairs


class Reuse(unittest.TestCase):
    def test_fresh_start_and_end_even_with_full_receipts(self):
        task = {"kind": "choice", "options": ["Red", "Blue"]}
        for fail in ["", "receipt", "final"]:
            self.value = "Red"
            self.count = 0

            def call(verb, *args):
                self.count += 1
                if verb == "act":
                    self.value = "Blue" if self.value == "Red" else "Red"
                    if fail == "receipt" and self.count == 7:
                        self.value = "Red"
                if fail == "final" and self.count == 9:
                    self.value = "Blue"
                return (
                    "# 1/1 steps\n" if verb == "act" else ""
                ) + f'# Test · window "Palette" 80x90\np1 popup = "{self.value}"'

            result = []
            pairs(call, task, str, result, runs=1)
            self.assertEqual([r["completed"] for r in result], [True, not fail])
            if not fail:
                self.assertEqual([len(r["events"]) for r in result], [5, 4])
