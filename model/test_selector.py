import json
import unittest
from pathlib import Path

from selector import choose, words
from train import fit
from windows import VOCAB, Control, Example, generate


class SelectorTests(unittest.TestCase):
    def test_conflicting_examples_veto_a_suffix(self):
        controls = (Control("b4", "button", "Adjust size"),)
        accept = Example("button", "Adjust", controls, "b4", "plain")
        refuse = Example("button", "Adjust", controls, None, "missing")
        self.assertIn(("button", "size"), fit([accept] * 50))
        self.assertNotIn(("button", "size"), fit([accept] * 50 + [refuse]))

    def test_unsafe_substitutions(self):
        for query, label in [
            ("Save", "Save as"),
            ("Copy", "Copy all"),
            ("10:02", "10.02"),
            ("From north to south", "From south to north"),
            ("C++", "C#"),
            ("5", "-5"),
            ("A", "A*"),
            ("Row 4", "Row 40"),
            ("", ""),
        ]:
            with self.subTest(label=label):
                self.assertIsNone(
                    choose("button", query, (Control("b1", "button", label),))
                )

    def test_window_scope(self):
        first = Control("b1", "button", "Café…")
        self.assertEqual(choose("button", "Cafe\u0301", (first,)), "b1")
        for other in [
            Control("b2", "button", "Café"),
            Control("b2", "button", "Café", enabled=False),
            Control("b1", "row", "Other"),
        ]:
            self.assertIsNone(choose("button", "Café", (first, other)))
            self.assertIsNone(choose("button", "Café", (other, first)))

    def test_training_is_reproducible(self):
        saved = Path(__file__).with_name("weights.json").read_text()
        self.assertEqual(
            json.loads(saved), [list(t) for t in fit(generate("train", 24000, 191))]
        )

    def test_split_and_permutation(self):
        seen = set()
        for vocabulary in VOCAB.values():
            nouns = {token for noun in vocabulary.split() for token in words(noun)}
            self.assertFalse(nouns & seen, "shared noun across splits")
            seen.update(nouns)
        for case in generate("dev", 1000, 991):
            for controls in (case.controls, case.controls[::-1]):
                self.assertEqual(
                    choose(case.role, case.query, controls), case.answer, case
                )


if __name__ == "__main__":
    unittest.main()
