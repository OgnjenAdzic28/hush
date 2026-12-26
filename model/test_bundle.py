"""Run the archive outside the checkout with no site packages."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from bundle import build
from commands.phrases import frames
from local import EXAMPLE, resolve
from suggest import ROLES


def examples():
    for (left, right), roles in frames()[0].items():
        for role in roles:
            field = next(name for name, kind in ROLES.items() if kind == role)
            prompt = " ".join(
                word if word is not None else '"April 5"'
                for word in (*left, '"Blue lake"', *right)
            )
            yield {
                "instruction": prompt,
                "controls": [{"ref": "a5", "role": field, "label": "Blue lake"}],
            }
    yield {"instruction": "Click Preview", "observation": EXAMPLE["observations"][1]}
    yield EXAMPLE


class BundleTests(unittest.TestCase):
    def test_round_trip(self):
        lines = [json.dumps(row).encode() for row in examples()]
        expected = [resolve(line) for line in lines]
        self.assertEqual(expected[-2]["ref"], "b2")
        self.assertEqual(expected[-1][1]["actions"][0]["value"], "Lake Mead")
        bad = [
            b"\xff",
            (
                b'{"instruction":"Click B","instruction":"Click A",'
                b'"controls":[{"ref":"a","role":"button","label":"A"}]}'
            ),
            (
                b'{"instruction":"Click A","controls":[{"ref":"a","role":"button",'
                b'"label":"B","label":"A"}]}'
            ),
            b'{"instruction":"Click A","controls":[null]}',
            b'{"instruction":"Click A","observation":23}',
        ]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "local.pyz"
            build(path)
            with self.assertRaises(FileExistsError):
                build(path)
            response = subprocess.run(
                [sys.executable, "-I", "-S", path],
                cwd=tmp,
                input=b"\n".join(bad + lines) + b"\n",
                stdout=subprocess.PIPE,
                timeout=30,
                check=True,
            )
            replies = list(map(json.loads, response.stdout.splitlines()))
            wire = json.loads(json.dumps(expected))
            self.assertEqual(replies, [None] * len(bad) + wire)


if __name__ == "__main__":
    unittest.main()
