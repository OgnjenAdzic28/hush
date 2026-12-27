"""Locate one requested element in a local screenshot on Apple silicon."""

import argparse
import json
from pathlib import Path

from PIL import Image

from . import Grounder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("screenshot", type=Path)
    parser.add_argument("target")
    args = parser.parse_args()
    with Image.open(args.screenshot, formats=["PNG", "JPEG"]) as image:
        if getattr(image, "is_animated", False) or image.getexif().get(274, 1) != 1:
            parser.error("Use a single upright image")
        if image.width * image.height > 32_000_000:
            parser.error("Image exceeds 32 megapixels")
        frame = Grounder(args.model).observe(image.convert("RGB"))
        point = frame.locate(args.target)
        print(json.dumps({"image_size": frame.size, "point": point}))


if __name__ == "__main__":
    main()
