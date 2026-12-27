"""The worker cannot receive paths or silently continue with a stale frame."""

import json
import unittest
from base64 import b64decode
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from .stream import MAX_LINE, serve

PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)
OBSERVE = {"observe": True}
LOCATE = {"frame": "a", "target": "Settings"}


class Stream(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "screen.png"
        self.path.write_bytes(PNG)
        self.model = Mock()
        self.frame = self.model.observe.return_value
        self.frame.size = (1, 1)
        self.frame.locate.return_value = (0.5, 0.75)

    def run_commands(self, *commands):
        lines = [
            c if isinstance(c, bytes) else json.dumps(c).encode() for c in commands
        ]
        src = BytesIO(b"\n".join(lines) + b"\n")
        out = BytesIO()
        with patch("vision.stream.token_hex", side_effect=list("abcdefgh")):
            serve(self.model, self.path, src, out)
        replies = [json.loads(raw) for raw in out.getvalue().splitlines()]
        self.assertEqual(len(commands), len(replies))
        return replies

    def test_reuse_until_discard(self):
        first, observed, one, two, discarded, old = self.run_commands(
            LOCATE,
            OBSERVE,
            LOCATE,
            dict(LOCATE, target="City"),
            {"discard": True},
            LOCATE,
        )
        self.assertIsNone(first)
        self.assertEqual({"frame": "a", "image_size": [1, 1]}, observed)
        self.assertEqual(dict(observed, point=[0.5, 0.75]), one)
        self.assertEqual(one, two)
        self.assertEqual({"discarded": True}, discarded)
        self.assertIsNone(old)
        self.model.observe.assert_called_once()
        self.assertEqual(2, self.frame.locate.call_count)

    def test_new_frame_rejects_old_id_even_with_same_file(self):
        _, now, wrong, invalidated = self.run_commands(
            OBSERVE, OBSERVE, LOCATE, dict(LOCATE, frame="b")
        )
        self.assertEqual("b", now["frame"])
        self.assertIsNone(wrong)
        self.assertIsNone(invalidated)
        self.frame.locate.assert_not_called()

    def test_failed_observation_drops_previous(self):
        self.model.observe.side_effect = [self.frame, ValueError("invalid input")]
        self.assertEqual([None, None], self.run_commands(OBSERVE, OBSERVE, LOCATE)[1:])
        self.frame.locate.assert_not_called()

    def test_replacement_during_prediction_discards_output(self):
        def change(_):
            new = self.path.with_suffix(".new")
            new.write_bytes(PNG)
            new.replace(self.path)
            return (0.5, 0.75)

        self.frame.locate.side_effect = change
        replies = self.run_commands(OBSERVE, LOCATE, LOCATE)
        self.assertEqual([None, None], replies[1:])
        self.frame.locate.assert_called_once()

    def test_replacement_during_encoding_discards_frame(self):
        def change(_):
            self.path.write_bytes(b"changed")
            return self.frame

        self.model.observe.side_effect = change
        self.assertEqual([None, None], self.run_commands(OBSERVE, LOCATE))

    def test_input_recovery_and_path_boundary(self):
        self.path.unlink()
        self.assertEqual([None], self.run_commands(OBSERVE))
        other = self.path.with_suffix(".other")
        other.write_bytes(PNG)
        self.path.symlink_to(other)
        self.assertEqual([None], self.run_commands(OBSERVE))
        self.path.unlink()
        self.path.write_bytes(PNG)
        for bad in (
            b"\xff",
            b"[" * 3000,
            b"!" * (MAX_LINE + 99),
            b'{"observe":false,"observe":true}',
            {"observe": 1},
            {"observe": True, "path": "other.png"},
        ):
            replies = self.run_commands(OBSERVE, bad, LOCATE, OBSERVE)
            self.assertEqual([None, None], replies[1:3])
            self.assertEqual("b", replies[-1]["frame"])
