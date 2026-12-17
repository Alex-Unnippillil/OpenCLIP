"""Models return (score, label). Scores are ranking heuristics, not probabilities."""

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import numpy as np
from PIL import Image

from ..capture import Frame
from ..fusion import Signals

PROMPTS = (
    "a victory screen in a video game",
    "a dramatic battle in a video game",
    "a player achieving an objective",
    "ordinary exploration",
    "a menu or loading screen",
)


class VisionModel(Protocol):
    def score(self, rgb: np.ndarray) -> tuple[float, str]:
        """Evaluate one RGB image."""
        raise NotImplementedError


def similarity(image, text, prompts=PROMPTS):
    """Compare unit embeddings against positive prompts and two negative prompts."""
    scores = (image @ text.T).reshape(-1)
    index = int(scores[:-2].argmax())
    margin = float(scores[index] - scores[-2:].max())
    return 1 / (1 + math.exp(-12 * margin)), prompts[index]


class Motion:
    def __init__(self):
        self.previous = None

    def score(self, rgb):
        current = np.asarray(Image.fromarray(rgb).resize((160, 90)).convert("L"), dtype=np.float32)
        delta = 0 if self.previous is None else np.mean(np.abs(current - self.previous))
        self.previous = current
        return min(1.0, float(delta) / 48), "motion"


class Hud:
    """Measure change or compare a reference inside a normalized HUD rectangle."""

    def __init__(self, region, template=None):
        left, top, right, bottom = region
        if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
            raise ValueError("HUD bounds must be ordered fractions in [0, 1]")
        self.region = region
        self.motion = Motion()
        self.reference = None
        if template:
            from ..media import local_path

            with Image.open(local_path(template), formats=("PNG", "JPEG")) as image:
                self.reference = self.pixels(image)

    @staticmethod
    def pixels(image):
        return np.asarray(image.convert("RGB").resize((96, 32)), dtype=np.float32)

    def __call__(self, frame):
        h, w = frame.rgb.shape[:2]
        x, y, right, bottom = self.region
        crop = frame.rgb[int(y * h) : math.ceil(bottom * h), int(x * w) : math.ceil(right * w)]
        if self.reference is None:
            return self.motion.score(crop)[0]
        error = np.abs(self.pixels(Image.fromarray(crop)) - self.reference).mean()
        return max(0, 1 - float(error) / 96)


@dataclass
class Analyzer:
    """Hooks receive the same Frame. Return a [0,1] score or None when unavailable."""

    vision: VisionModel
    audio_hook: Callable[[Frame], float | None] | None = None
    hud_hook: Callable[[Frame], float | None] | None = None

    def sample(self, frame: Frame):
        value, label = self.vision.score(frame.rgb)
        audio = self.audio_hook(frame) if self.audio_hook else frame.audio
        hud = self.hud_hook(frame) if self.hud_hook else None
        return Signals(frame.time, float(value), audio, hud), label
