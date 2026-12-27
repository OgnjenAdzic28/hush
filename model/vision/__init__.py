"""Suggest a point on a caller-supplied screenshot. No access to the desktop."""

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL.Image import Image

    from .network import Network


@dataclass(frozen=True)
class Screenshot:
    """One immutable observation. Discard it whenever the interface changes."""

    _model: "Network"
    _features: object
    size: tuple[int, int]

    def locate(self, instruction: str) -> tuple[float, float]:
        """Return x, y in image pixels from the top left. Always verify before use."""
        if (
            not isinstance(instruction, str)
            or not instruction.strip()
            or len(instruction) > 2048
        ):
            raise ValueError("Expected a short description of one visible target")
        x, y = self._model.point(self._features, instruction)
        if not (0 <= x < 1000 and 0 <= y < 1000):
            raise ValueError("Invalid location")
        width, height = self.size
        return x * width / 1000, y * height / 1000


class Grounder:
    """Load the converted model once. The caller controls all observation and action."""

    def __init__(self, directory: Path):
        from .network import Network

        self._model = Network(directory)

    def observe(self, image: "Image") -> Screenshot:
        if (
            image.mode != "RGB"
            or min(image.size) < 1
            or image.width * image.height > 32_000_000
        ):
            raise ValueError("Expected one RGB screenshot of at most 32 megapixels")
        return Screenshot(self._model, self._model.encode(image), image.size)
