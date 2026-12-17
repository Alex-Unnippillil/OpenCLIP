"""Fuse synchronous samples on the media timeline, in seconds."""

import math
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Signals:
    time: float
    vision: float
    audio: float | None = None
    hud: float | None = None


@dataclass(frozen=True)
class Decision:
    score: float
    triggered: bool


class Scorer:
    """Mean of weighted samples. Missing modalities contribute no denominator."""

    def __init__(
        self,
        threshold=0.70,
        hysteresis=0.15,
        window=0.6,
        cooldown=6,
        dedup=2,
        weights=(0.65, 0.2, 0.15),
    ):
        if not (0 < hysteresis < threshold <= 1 and math.isfinite(window) and window > 0):
            raise ValueError("Require 0 < hysteresis < threshold <= 1 and a positive window")
        if not all(math.isfinite(x) and x >= 0 for x in (cooldown, dedup, *weights)):
            raise ValueError("Weights and suppression intervals must be non-negative and finite")
        if len(weights) != 3 or weights[0] <= 0:
            raise ValueError("Provide vision, audio and HUD weights with positive vision weight")
        self.weights, self.threshold, self.low = weights, threshold, threshold - hysteresis
        self.window, self.cooldown, self.dedup = window, cooldown, dedup
        self.history = deque()
        self.armed = True
        self.last = -math.inf
        self.labels = {}

    def update(self, sample: Signals, label: str) -> Decision:
        t = sample.time
        if not math.isfinite(t) or t < 0 or self.history and t <= self.history[-1][0]:
            raise ValueError("Samples must have strictly increasing finite timestamps")
        values = (sample.vision, sample.audio, sample.hud)
        if any(v is not None and not 0 <= v <= 1 for v in values):
            raise ValueError("Signals must be in [0,1]")
        active = [(v, w) for v, w in zip(values, self.weights, strict=True) if v is not None]
        score = sum(v * w for v, w in active) / sum(w for _, w in active)
        self.history.append((t, score))
        while self.history[0][0] <= t - self.window:
            self.history.popleft()
        mean = sum(x[1] for x in self.history) / len(self.history)
        if mean <= self.low:
            self.armed = True
        trigger = False
        if self.armed and mean >= self.threshold:
            self.armed = False
            self.labels = {k: v for k, v in self.labels.items() if t - v < self.dedup}
            if t - self.last >= self.cooldown and label not in self.labels:
                trigger = True
                self.labels[label] = self.last = t
        return Decision(mean, trigger)
