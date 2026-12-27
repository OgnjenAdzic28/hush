"""Locate a requested element in a local screenshot on Apple silicon."""

import argparse
import json
import sys
from pathlib import Path

from . import Grounder
from .stream import read_image, serve


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("screenshot", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("target", nargs="?")
    mode.add_argument("--stream", action="store_true", help="Read JSON lines on stdin")
    args = parser.parse_args()
    if args.stream:
        serve(
            Grounder(args.model), args.screenshot, sys.stdin.buffer, sys.stdout.buffer
        )
        return

    try:
        with args.screenshot.open("rb") as source:
            image = read_image(source)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    with image:
        frame = Grounder(args.model).observe(image)
        point = frame.locate(args.target)
        print(json.dumps({"image_size": frame.size, "point": point}))


if __name__ == "__main__":
    main()
