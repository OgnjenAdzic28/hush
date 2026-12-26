"""Exercise the fitted policy through the same token interface as the caller."""

import json
import unittest
from pathlib import Path

from .__main__ import decode_line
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
        for verb, op in (("Enable", "ON"), ("Choose", "ON"), ("Disable", "OFF")):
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

    def test_state_requires_an_unambiguous_instruction(self):
        area = Token("Down", "area")
        toggle = Token("Off", "toggle")
        for instruction in (
            [area],
            [Token("scroll"), Token("the"), area],
            [Token("scroll"), area, Token("down"), Token("up")],
            [toggle],
            [Token("click"), toggle],
            [Token("enable"), toggle, Token("off")],
            [Token("turn"), toggle, Token("on"), Token("off")],
        ):
            with self.subTest(request=instruction):
                self.assertIsNone(predict(instruction))
        self.assertEqual(
            predict([Token("turn"), toggle, Token("on")]),
            Proposal("ON", 1, None),
        )

    def test_unknown_words_can_be_copied_but_not_ignored(self):
        for role in ("field", "picker"):
            control = Token("Heading", role)
            command = [Token("set"), control, Token("to"), Token("York")]
            for word in ("dont", "no", "refrain", "maybe", "Don‘t"):
                self.assertIsNone(predict([Token(word), *command]))
            literal = Token("dont", quoted=True)
            self.assertEqual(predict([*command[:-1], literal]).value, "dont")

    def test_one_answer_per_input_even_for_malformed_requests(self):
        bad = [
            "",
            "42",
            "null",
            "{}",
            '"test"',
            "[{}]",
            "[null]",
            "[1]",
            '[{"text":23}]',
            '[{"text":"foo","role":[]}]',
            '[{"text":"a","quoted":"false"}]',
            '[{"text":"a","extra":0}]',
        ]
        good = '["click", {"text":"Archive","role":"button"}]'
        self.assertEqual(
            [decode_line(line) for line in [*bad, good]],
            [None] * len(bad) + [Proposal("CLICK", 1, None)],
        )

    def test_polite_requests_keep_the_control_index_and_literal(self):
        area = Token("Please", "area")
        label = Token("Name", "field")
        self.assertEqual(
            predict(
                [
                    Token("Could"),
                    Token("you"),
                    Token("please"),
                    Token("scroll"),
                    area,
                    Token("up"),
                ]
            ),
            Proposal("UP", 4, None),
        )
        self.assertEqual(
            predict(
                [
                    Token("I"),
                    Token("need"),
                    label,
                    Token("set"),
                    Token("to"),
                    Token("Please", quoted=True),
                ]
            ),
            Proposal("SET", 2, "Please"),
        )
        self.assertEqual(
            predict([Token("set"), label, Token("to"), Token("Please")]),
            Proposal("SET", 1, "Please"),
        )
        for prompt in [
            [Token("do"), Token("I"), Token("scroll"), area, Token("up")],
            [
                Token("please"),
                Token("never"),
                Token("set"),
                label,
                Token("to"),
                Token("Elm"),
            ],
            [
                Token("set"),
                label,
                Token("to"),
                Token("Elm"),
                Token("if"),
                Token("visible"),
            ],
            [Token("set"), label, Token("to"), Token("Elm?")],
            [Token("could"), Token("you")],
        ]:
            with self.subTest(prompt=prompt):
                self.assertIsNone(predict(prompt))

    def test_retraining(self):
        artifact = Path(__file__).with_name("policy.json")
        self.assertEqual(fit(131441, 32), json.loads(artifact.read_text()))


if __name__ == "__main__":
    unittest.main()
