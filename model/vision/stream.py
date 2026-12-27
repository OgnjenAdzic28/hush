"""One model per process and one explicitly selected image per observation."""

import json
import os
from pathlib import Path
from secrets import token_hex
from stat import S_ISREG
from typing import BinaryIO

from PIL import Image

from . import Grounder

MAX_LINE = 32 * 1024


def read_image(source: BinaryIO) -> Image.Image:
    with Image.open(source, formats=["PNG", "JPEG"]) as image:
        if image.width * image.height > 32_000_000:
            raise ValueError("Image exceeds 32 megapixels")
        if getattr(image, "is_animated", False) or image.getexif().get(274, 1) != 1:
            raise ValueError("Use a single upright image")
        return image.convert("RGB")


def version(info: os.stat_result) -> tuple[int, ...]:
    if not S_ISREG(info.st_mode):
        raise ValueError("Expected a regular image file")
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def unique(fields: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(fields)
    if len(result) != len(fields):
        raise ValueError("Duplicate key")
    return result


class Session:
    def __init__(self, model: Grounder, path: Path):
        self.model = model
        self.path = path
        self.current = None

    def observe(self):
        self.current = None
        # A producer can replace the screenshot during decoding or inference.
        # Bind the observation to the opened file and check the path again.
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        with os.fdopen(os.open(self.path, flags), "rb") as source:
            stamp = version(os.fstat(source.fileno()))
            with read_image(source) as image:
                frame = self.model.observe(image)
        if version(self.path.lstat()) != stamp:
            return None
        token = token_hex(12)
        self.current = (token, stamp, frame)
        return {"frame": token, "image_size": frame.size}

    def request(self, raw: bytes):
        command = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        if not isinstance(command, dict):
            return None
        if len(command) == 1:
            if command.get("discard") is True:
                self.current = None
                return {"discarded": True}
            if command.get("observe") is True:
                return self.observe()
        if set(command) != {"frame", "target"} or not self.current:
            return None
        token, stamp, frame = self.current
        if command["frame"] != token or not isinstance(command["target"], str):
            return None
        if version(self.path.lstat()) != stamp:
            return None
        point = frame.locate(command["target"])
        if version(self.path.lstat()) != stamp:
            return None
        return {"frame": token, "image_size": frame.size, "point": point}


def serve(model: Grounder, path: Path, source: BinaryIO, output: BinaryIO) -> None:
    session = Session(model, path)
    while raw := source.readline(MAX_LINE + 1):
        reply = None
        if len(raw) > MAX_LINE:
            while raw and not raw.endswith(b"\n"):
                raw = source.readline(MAX_LINE + 1)
        else:
            try:
                reply = session.request(raw)
            except (
                ValueError,
                OSError,
                SyntaxError,
                RecursionError,
                Image.DecompressionBombError,
            ):
                pass
        if reply is None:
            session.current = None
        output.write(json.dumps(reply, allow_nan=False).encode() + b"\n")
        output.flush()
