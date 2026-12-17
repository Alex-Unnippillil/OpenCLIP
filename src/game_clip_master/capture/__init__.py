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
