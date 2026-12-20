"""Small source-clock activity samples for live and offline highlight drafts."""

import math
from contextlib import closing
from dataclasses import dataclass

from .capture import resize
from .capture.file import VideoFile
from .fusion import Signals
from .vision import Motion

RATE = 3
LEVELS = {"Selective": 0.44, "Balanced": 0.26, "Sensitive": 0.14}
LENGTHS = (4, 6, 8, 12, 15, 20, 30)
COUNTS = (3, 5, 8, 12, 20)


@dataclass(frozen=True)
class Peak:
    time: float
    label: str
    score: float


class Detector:
    """One tiny previous image, two adaptive baselines and one peak per second."""

    def __init__(self, sensitivity="Balanced"):
        self.threshold = LEVELS[sensitivity]
        self.motion = Motion()
        self.previous = self.floor = self.samples = self.due = 0
        self.sound = None
        self.peaks = {}
        self.marks = []

    def mark(self, when):
        self.marks.append(Peak(when, "Manual mark", 1.0))

    def sample(self, when, rgb, audio):
        if when + 1e-7 < self.due:
            return
        self.due = (math.floor(when * RATE + 1e-7) + 1) / RATE
        self.samples += 1
        change, _ = self.motion.score(resize(rgb, (160, 90)))
        # A single hard cut should not outrank two consecutive action samples.
        sustained = min(self.previous, change)
        movement = sustained * 0.3 + 0.7 * max(0, sustained - self.floor)
        self.floor += (change - self.floor) * 0.08
        self.previous = change
        burst = 0
        if audio is not None and math.isfinite(audio):
            audio = min(1, max(0, audio))
            if self.sound is None:
                self.sound = audio
            burst = max(0, audio - self.sound)
            self.sound += (audio - self.sound) * 0.12
        score = min(0.99, max(movement, burst * 0.78) + min(movement, burst) * 0.45)
        label = (
            "Action + sound"
            if min(movement, burst) > 0.12
            else "Sound burst"
            if burst > movement
            else "Fast action"
        )
        slot = int(when)
        peak = Peak(when, label, round(score, 4))
        if score >= self.threshold and (slot not in self.peaks or self.peaks[slot].score < score):
            self.peaks[slot] = peak
        return peak

    def windows(self, source, duration, seconds):
        for p in [*sorted(self.marks, key=lambda p: p.time), *self.peaks.values()]:
            if not 0 <= p.time < duration:
                continue
            start = max(0, min(duration - seconds, p.time - seconds * 0.65))
            yield dict(
                source=str(source),
                start=start,
                end=min(duration, start + seconds),
                moment=p.time,
                label=p.label,
                score=p.score,
            )


class Suggestions:
    """Bounded live backup independent of OCR throughput and the banner gate."""

    def __init__(self, sensitivity, seconds):
        self.detector = Detector(sensitivity)
        self.seconds = seconds
        self.candidate = None
        self.until = self.next_allowed = 0.0

    def confirmed(self, when):
        self.candidate = None
        self.next_allowed = max(self.next_allowed, when + self.seconds)

    def sample(self, when, rgb, audio):
        peak = self.detector.sample(when, rgb, audio)
        self.detector.peaks.clear()
        if not peak or when < max(1.0, self.next_allowed):
            return
        if peak.score >= self.detector.threshold:
            if self.candidate is None:
                self.until = when + 1.5
            if self.candidate is None or peak.score > self.candidate.score:
                self.candidate = peak
        if when >= self.until:
            return self.flush()

    def flush(self):
        if self.candidate is None:
            return
        best, self.candidate = self.candidate, None
        self.next_allowed = best.time + max(60, self.seconds * 3)
        return Peak(best.time, "Suggested · " + best.label, min(0.69, best.score))


class ReplayActivity:
    """Use the same adaptive score on the replay worker without a session history."""

    audio_hook = None

    def __init__(self, sensitivity):
        self.detector = Detector(sensitivity)

    def sample(self, frame):
        peak = self.detector.sample(frame.time, frame.rgb, frame.audio)
        self.detector.peaks.clear()
        if peak is None:
            return Signals(frame.time, 0), "Activity"
        return Signals(frame.time, peak.score), peak.label


def select(sources, seconds, limit):
    """Keep marks first, coalesce overlapping marks, then fill with distinct peaks."""
    if seconds not in LENGTHS or limit not in COUNTS:
        raise ValueError("Choose a supported moment length and count.")
    ranked = []
    for index, (detector, source, duration) in enumerate(sources):
        ranked.extend((index, c) for c in detector.windows(source, duration, seconds))
    selected = []
    for index, c in sorted(ranked, key=lambda pair: -pair[1]["score"]):
        marked = c["score"] == 1
        if len(selected) >= limit and not marked:
            break
        overlaps = [
            other
            for _, other in selected
            if other["source"] == c["source"]
            and c["start"] < other["end"]
            and c["end"] > other["start"]
        ]
        if overlaps:
            if marked:
                overlaps[-1]["end"] = max(overlaps[-1]["end"], c["end"])
            continue
        selected.append((index, c))
    return [clip for _, clip in sorted(selected, key=lambda p: (p[0], p[1]["start"]))]


def scan(paths, values, controls, marks=()):
    """Scan selected files sequentially without making intermediate videos."""
    sources = []
    elapsed = count = 0
    for path in dict.fromkeys(paths):
        video = VideoFile(path, fps=RATE, audio=True, max_width=256)
        detector = Detector(values["sensitivity"])
        for t in marks:
            if not 0 <= t < video.media.duration:
                raise ValueError("Enter marks within the recording in seconds.")
            detector.mark(t)
        with closing(video.frames()) as frames:
            for frame in frames:
                if controls.stop.is_set():
                    raise InterruptedError("Highlight scan cancelled")
                detector.sample(frame.time, frame.rgb, frame.audio)
                count += 1
                if count % RATE == 0:
                    controls.report(elapsed + frame.time, count, 0)
        elapsed += video.media.duration
        sources.append((detector, video.media.path, video.media.duration))
    return dict(
        suggestions=select(sources, values["moment_length"], values["moment_count"]),
        samples=count,
        analyzed_seconds=elapsed,
    )
