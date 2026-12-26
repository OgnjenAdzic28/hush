"""Exercise the fitted policy through the same token interface as the caller."""

import json
import unittest
from pathlib import Path

from .predict import Proposal, Token, predict
from .train import fit


class CommandTests(unittest.TestCase):
    def test_copies_literals_without_rewriting(self):
        field = Token("Destination", role="field")
        text = 'São Tomé, "A" 12 / 浅草'
        literal = Token(text, quoted=True)
        self.assertEqual(
            predict([Token("set"), field, Token("to"), literal]),
            Proposal("SET", 1, text),
        )
        self.assertEqual(
            predict([Token("type"), literal, Token("into"), field]),
            Proposal("SET", 3, text),
        )

    def test_control_role_determines_operation(self):
        for role, op in (("field", "SET"), ("picker", "PICK")):
            control = Token("Region", role=role)
            tokens = [control, Token(":"), Token("Lake"), Token("Mead")]
            self.assertEqual(predict(tokens), Proposal(op, 0, "Lake Mead"))
        control = Token("Color", role="toggle")
        for verb, op in (("Enable", "ON"), ("Disable", "OFF")):
            self.assertEqual(predict([Token(verb), control]), Proposal(op, 1, None))

    def test_grounding_and_literal_are_distinct(self):
        button = Token("Overview", role="button")
        self.assertEqual(predict([Token("Click"), button]), Proposal("CLICK", 1, None))
        for request in [
            [Token("click"), Token("@button")],
            [Token("click"), Token("Overview", quoted=True)],
            [Token("click"), button, Token("or"), button],
            [Token("Do"), Token("not"), Token("click"), button],
            [Token("inspect"), button],
            [Token("double"), Token("click"), button],
            [Token("click"), button, Token("Overview", quoted=True)],
            [Token("set"), Token("Title", role="field"), Token("to")],
            [Token("Open", role="button", quoted=True)],
            [button] * 100,
            [],
        ]:
            with self.subTest(request=request):
                self.assertIsNone(predict(request))

    def test_instruction_words_inside_values(self):
        field = Token("Location", role="field")
        for words in (
            ["In", "Transit"],
            ["Open", "Air"],
            ["North", "End"],
            ["To", "Toronto"],
        ):
            parts = list(map(Token, words))
            for command in [
                [Token("change"), field, Token("to"), *parts],
                [Token("put"), *parts, Token("in"), field],
            ]:
                self.assertEqual(
                    predict(command),
                    Proposal("SET", command.index(field), " ".join(words)),
                )
        self.assertIsNone(
            predict(
                [Token("what"), Token("does"), Token("Preview", "button"), Token("do")]
            )
        )

    def test_scroll_directions(self):
        area = Token("Reading pane", role="area")
        for direction in ("up", "down", "left", "right"):
            request = [Token("scroll"), area, Token(direction)]
            self.assertEqual(predict(request), Proposal(direction.upper(), 1, None))
            distant = [
                Token("scroll"),
                Token(direction),
                Token("through"),
                Token("the"),
                area,
            ]
            self.assertEqual(predict(distant), Proposal(direction.upper(), 4, None))

    def test_retraining(self):
        artifact = Path(__file__).with_name("policy.json")
        self.assertEqual(fit(131441, 32), json.loads(artifact.read_text()))


if __name__ == "__main__":
    unittest.main()
