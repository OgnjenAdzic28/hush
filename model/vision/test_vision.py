"""Offline interface tests, independent of the Apple GPU and model files."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

from . import Grounder
from .assets import convert


class Vision(unittest.TestCase):
    def setUp(self):
        self.grounder = object.__new__(Grounder)
        self.network = Mock()
        self.grounder._model = self.network
        self.image = SimpleNamespace(
            size=(1470, 956), width=1470, height=956, mode="RGB"
        )

    def test_original_pixel_space_and_reuse(self):
        self.network.point.side_effect = [(500, 500), (0, 999)]
        shot = self.grounder.observe(self.image)
        self.assertEqual(shot.locate("Region"), (735, 478))
        self.assertEqual(shot.locate("Status"), (0, 955.044))
        self.network.encode.assert_called_once_with(self.image)
        self.network.point.assert_called_with(
            self.network.encode.return_value, "Status"
        )

    def test_new_frame_binds_a_new_encoding(self):
        self.network.encode.side_effect = ["before", "after"]
        self.network.point.return_value = (100, 200)
        old = self.grounder.observe(self.image)
        self.grounder.observe(self.image).locate("Row")
        self.network.point.assert_called_with("after", "Row")
        old.locate("Row")
        self.network.point.assert_called_with("before", "Row")

    def test_invalid_inputs_and_coordinates(self):
        shot = self.grounder.observe(self.image)
        for prompt in ("  ", "a" * 2049, None):
            with self.assertRaises(ValueError):
                shot.locate(prompt)
        self.network.point.assert_not_called()
        self.network.point.return_value = (1000, 0)
        with self.assertRaises(ValueError):
            shot.locate("Search")
        self.image.mode = "P"
        with self.assertRaises(ValueError):
            self.grounder.observe(self.image)

    def test_wrong_source_rejected_before_loading_tensors(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)
            (path / "model.safetensors").write_bytes(b"unexpected model")
            with self.assertRaisesRegex(ValueError, "GoClick-Base"):
                convert(path, path / "new")
            self.assertFalse((path / "new").exists())


if __name__ == "__main__":
    unittest.main()
