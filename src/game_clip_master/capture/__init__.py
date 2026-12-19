"""RGB frames use a zero-based media clock in seconds."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass(frozen=True)
class Frame:
    time: float
    rgb: np.ndarray
    audio: float | None = None
    pcm: np.ndarray | None = None
    rate: int = 16000


class FrameCapturer(Protocol):
    def frames(self) -> Iterator[Frame]:
        """Produce RGB24 frames in timestamp order and release handles on close."""
        raise NotImplementedError


def resize(rgb, size):
    """Scale directly from the capture array, without constructing a PIL frame."""
    if rgb.shape[:2] == size[::-1]:
        return rgb
    try:
        import cv2
    except ImportError:
        from PIL import Image

        return np.asarray(Image.fromarray(rgb).resize(size, Image.Resampling.BILINEAR))
    return cv2.resize(rgb, size, interpolation=cv2.INTER_LINEAR)
