"""Reviewable timeline filters using only the requested signals."""

import math
import re
import sqlite3
from bisect import bisect_left, bisect_right
from contextlib import ExitStack, closing
from dataclasses import dataclass

import numpy as np

from ..capture.file import VideoFile
from ..controls import Controls
from ..media import LOCAL, decoded, probe
from ..vision import PROMPTS, Motion
from ..vision.models import VISION, resolve
from ..vision.openclip import OpenCLIP
from .captions import sequence

RATE = 4


@dataclass(frozen=True)
class Rules:
    mode: str = "any"
    invert: bool = False
    before: float = 3.0
    after: float = 1.5
    db: float | None = None
    stream: int = 0
    motion: float | None = None
    caption: str = ""
    event: str = ""
    query: str = ""
    threshold: float = 0.55
    model: str = "openclip"

    def validate(self):
        if self.mode not in ("any", "all", "xor"):
            raise ValueError("Choose any, all or XOR.")
        if not (0 <= self.before <= 60 and 0 <= self.after <= 60):
            raise ValueError("Use 0–60 seconds of padding.")
        if (
            self.db is None
            and self.motion is None
            and not (self.caption.strip() or self.event.strip() or self.query.strip())
        ):
            raise ValueError("Choose at least one signal.")
        if not 0 <= self.stream < 16 or (self.db is not None and not -96 <= self.db <= 0):
            raise ValueError("Check your audio track and dBFS level.")
        if self.motion is not None and not 0 <= self.motion <= 1:
            raise ValueError("Motion must be between 0 and 1.")
        if self.model not in VISION or len(self.query) > 200 or not 0 <= self.threshold <= 1:
            raise ValueError("Check the model and minimum score.")


def excerpt(clip, a, b):
    part = clip | dict(start=a, end=b)
    if "moment" in clip and not a <= clip["moment"] < b:
        for key in ("moment", "label", "score"):
            part.pop(key, None)
    if a != clip["start"]:
        part.pop("transition", None)
    if "captions" in clip:
        lines = clip["captions"]
        first = bisect_right(lines, a, key=lambda c: c["end"])
        last = bisect_left(lines, b, key=lambda c: c["start"])
        part["captions"] = [
            c | dict(start=max(a, c["start"]), end=min(b, c["end"])) for c in lines[first:last]
        ]
    return part


def hits(clip, rules, controls, scorer, offset, total):
    start, end = clip["start"], clip["end"]
    lines = clip.get("captions", [])
    phrase = rules.caption.strip().casefold()
    event = rules.event.strip().casefold()
    motion = Motion()
    with ExitStack() as stack:
        if rules.db is not None:
            media = probe(clip["source"])
            if media.audio_count <= rules.stream:
                raise ValueError(f"{media.path.name} has no audio track {rules.stream + 1}.")
            audio = stack.enter_context(
                decoded(
                    [
                        *LOCAL,
                        "-ss",
                        str(start),
                        "-t",
                        str(end - start),
                        "-i",
                        str(media.path),
                        "-map",
                        f"0:a:{rules.stream}",
                        "-af",
                        "aresample=async=1:first_pts=0,apad",
                        "-t",
                        str(end - start),
                        "-ac",
                        "1",
                        "-ar",
                        "16000",
                        "-f",
                        "f32le",
                    ]
                )
            )
        frames = None
        if rules.motion is not None or scorer:
            video = VideoFile(clip["source"], fps=RATE, max_width=480 if scorer else 160)
            frames = stack.enter_context(closing(video.frames(start=start, end=end)))
        for i in range(math.ceil((end - start) * RATE)):
            if controls.stop.is_set():
                raise InterruptedError("Scan cancelled")
            a, b = start + i / RATE, min(end, start + (i + 1) / RATE)
            if i % RATE == 0:
                controls.report(offset + i / RATE, total, 0)
            flags = []
            if rules.db is not None:
                data = np.frombuffer(audio.read(4 * 16000 // RATE), dtype="<f4")
                flags.append(bool(data.size and np.mean(data**2) >= 10 ** (rules.db / 10)))
            if event:
                flags.append(
                    a <= clip.get("moment", start) < b and event in clip.get("label", "").casefold()
                )
            if phrase:
                first = bisect_right(lines, a, key=lambda c: c["end"])
                last = bisect_left(lines, b, key=lambda c: c["start"])
                flags.append(any(phrase in line["text"].casefold() for line in lines[first:last]))
            frame = next(frames, None) if frames is not None else None
            if rules.motion is not None:
                flags.append(frame is not None and motion.score(frame.rgb)[0] >= rules.motion)
            # Skip model work on bins already decided by cheaper signals.
            decided = (rules.mode == "any" and any(flags)) or (
                rules.mode == "all" and not all(flags)
            )
            if scorer and not decided:
                flags.append(frame is not None and scorer.score(frame.rgb)[0] >= rules.threshold)
            match = {"any": any(flags), "all": all(flags), "xor": sum(flags) % 2 == 1}[rules.mode]
            if match != rules.invert:
                yield max(start, a - rules.before), min(end, b + rules.after)
        if frames is not None:
            for _ in frames:
                pass
        if rules.db is not None:
            while audio.read(65536):
                pass


def model_for(home, model, device, query):
    record = resolve(home, model)
    scorer = OpenCLIP(
        device,
        *VISION[model],
        checkpoint=record["path"],
        prompts=(query.strip(), *PROMPTS[-2:]),
    )
    scorer.fingerprint = record["sha256"]
    return scorer


def scan(clips, rules, fps, *, controls=None, home=None, device="cpu"):
    rules.validate()
    controls = controls or Controls()
    scorer = model_for(home, rules.model, device, rules.query) if rules.query.strip() else None
    total = sum(c["end"] - c["start"] for c in clips)
    offset = 0
    result = []
    for clip in clips:
        regions = []
        for a, b in hits(clip, rules, controls, scorer, offset, total):
            if regions and a <= regions[-1][1] + 1e-7:
                regions[-1][1] = max(b, regions[-1][1])
            else:
                regions.append([a, b])
        result.extend(excerpt(clip, a, b) for a, b in regions if b - a >= 1 / fps - 1e-7)
        offset += clip["end"] - clip["start"]
    if controls.stop.is_set():
        raise InterruptedError("Scan cancelled")
    return result


def search(clips, query, *, controls=None, model=None, home=None, device="cpu", index_mb=0):
    """Rerank up to twenty whole cuts by BM25 and optional visual rank fusion."""
    tokens = re.findall(r"\w+", query)
    if not tokens or len(query) > 200:
        raise ValueError("Enter a phrase of up to 200 characters.")
    controls = controls or Controls()
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE VIRTUAL TABLE notes USING fts5(label,transcript)")
        db.executemany(
            "INSERT INTO notes(rowid,label,transcript) VALUES(?,?,?)",
            (
                (i, c.get("label", ""), " ".join(line.text for line in sequence([c])))
                for i, c in enumerate(clips, 1)
            ),
        )
        words = [
            row[0] - 1
            for row in db.execute(
                "SELECT rowid FROM notes WHERE notes MATCH ? ORDER BY bm25(notes,2.0,1.0),rowid",
                (" OR ".join(f'"{word}"' for word in tokens),),
            )
        ]
    visual = {}
    if model:
        scorer = model_for(home, model, device, query)
        index = None
        if index_mb:
            from ..vision.index import FrameIndex

            index = FrameIndex(
                home, model + "-" + scorer.fingerprint, "fp32-" + device, controls, index_mb
            )
        for i, c in enumerate(clips):
            video = VideoFile(c["source"], fps=2, max_width=480)
            if index:
                visual[i] = max(index.scores(video, scorer, c["start"], c["end"]), default=0)
            else:
                with closing(video.frames(start=c["start"], end=c["end"])) as frames:
                    for frame in frames:
                        if controls.stop.is_set():
                            raise InterruptedError("Search cancelled")
                        visual[i] = max(visual.get(i, 0), scorer.score(frame.rgb)[0])
            controls.report(i + 1, len(clips), 0)
    scores = {}
    for order in (words, sorted(visual, key=visual.get, reverse=True)):
        for rank, i in enumerate(order, 1):
            scores[i] = scores.get(i, 0) + 1 / (60 + rank)
    return [clips[i] for i in sorted(scores, key=lambda i: (-scores[i], i))[:20]]
