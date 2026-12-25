"""Build reviewable, source-relative cuts from local highlights or sampled recordings."""

import json
import math
from bisect import bisect_left
from contextlib import closing
from dataclasses import dataclass
from pathlib import PureWindowsPath

from .capture.file import VideoFile
from .controls import Controls
from .editor import save
from .media import VIDEO, local_path, probe
from .storage import Store
from .vision import PROMPTS, Motion
from .vision.models import VISION, resolve
from .vision.openclip import OpenCLIP

# Observed event keys from videoInfo.json exports. Unknown IDs remain reviewable.
EVENTS = {
    0: "Elimination",
    1: "Death",
    2: "Assist",
    3: "Knockdown",
    4: "Defeat",
    5: "Victory",
    11: "Ability",
    12: "Critical hit",
    16: "Goal",
    17: "Low health",
    18: "Ultimate ready",
}


@dataclass(frozen=True)
class Moment:
    time: float
    label: str
    score: float | None = None

    def cut(self, media, seconds):
        start = max(0, min(self.time - seconds * 0.65, media.duration - seconds))
        return {
            "source": str(media.path),
            "start": start,
            "end": min(media.duration, start + seconds),
            "label": self.label,
            "moment": self.time,
            **({"score": self.score} if self.score is not None else {}),
        }


def publish(home, title, clips):
    if not clips:
        raise ValueError("No highlights found. Try a different search or edit the full recording.")
    with Store(home) as store:
        store.start(title)
        edl = store.folder / "highlights.edl.json"
        save(edl, dict(project=store.session, aspect_ratio="16:9", output_fps=30, clips=clips))
        store.import_clips(clips)
        return {"session": store.session, "edl": str(edl), "events": len(clips)}


def check_seconds(seconds):
    if not 1 <= seconds <= 120:
        raise ValueError("Choose a clip length from 1 to 120 seconds.")


def read_events(metadata):
    path = local_path(local_path(metadata).resolve(strict=True))
    if path.suffix.lower() != ".json" or path.stat().st_size > 4_000_000:
        raise ValueError("Choose a videoInfo JSON file up to 4 MB.")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except RecursionError as exc:
        raise ValueError("Unexpected nesting in the video metadata.") from exc
    try:
        videos = data["small_videos"]["videos"]
    except (TypeError, KeyError) as exc:
        raise ValueError("Expected small_videos.videos in the metadata.") from exc
    if not isinstance(videos, list) or not 1 <= len(videos) <= 500:
        raise ValueError("Expected between 1 and 500 local videos.")
    for item in videos:
        if not isinstance(item, dict) or not isinstance(item.get("highlights"), list):
            raise ValueError("Each video must have a highlights list.")
        name = item.get("file_name")
        if (
            not isinstance(name, str)
            or PureWindowsPath(name).name != name
            or local_path(name).suffix.lower() not in VIDEO
        ):
            raise ValueError("Expected a video filename without directories.")
        yield name, item["highlights"]


def import_events(metadata, directory, home, *, unit, seconds=10, controls=None):
    """Ignore all embedded paths. Require explicit units and a user-chosen media root."""
    check_seconds(seconds)
    if unit not in ("ms", "s"):
        raise ValueError("Choose milliseconds (ms) or seconds (s).")
    controls = controls or Controls()
    root = local_path(local_path(directory).resolve(strict=True))
    if not root.is_dir():
        raise ValueError("Choose the folder containing the recordings.")
    clips = []
    seen = set()
    sources = {}
    for name, events in read_events(metadata):
        if controls.stop.is_set():
            raise InterruptedError("Import cancelled")
        if not events:
            continue
        path = local_path((root / name).resolve(strict=True))
        if path.parent != root:
            raise ValueError("A video points outside the selected folder.")
        if path not in sources:
            sources[path] = probe(path)
        media = sources[path]
        moments = []
        for event in events:
            if controls.stop.is_set():
                raise InterruptedError("Import cancelled")
            if not isinstance(event, dict) or type(event.get("event")) is not int:
                raise ValueError(f"Invalid event ID in {name}")
            code, raw = event["event"], event.get("timestamp")
            if type(raw) not in (float, int) or not 0 <= raw < 1e12:
                raise ValueError(f"Invalid timestamp in {name}")
            time = raw / 1000 if unit == "ms" else raw
            if time >= media.duration:
                raise ValueError(
                    f"Event outside {name} at {time:g}s. Check the timestamp units and recording."
                )
            key = (path, time, code)
            if key in seen:
                continue
            seen.add(key)
            if len(seen) > 5000:
                raise ValueError("Import at most 5,000 events at once.")
            moments.append(Moment(time, EVENTS.get(code, f"Event {code}")))
        clips.extend(m.cut(media, seconds) for m in sorted(moments, key=lambda x: x.time))
        controls.report(0, 0, len(clips))
    if controls.stop.is_set():
        raise InterruptedError("Import cancelled")
    return publish(home, "Legion highlights", clips)


def rank(frames, model, controls, *, targeted=False):
    """Keep per-sample costs bounded. Scores are relative, never event probabilities."""
    motion = Motion()
    previous = None
    for index, frame in enumerate(frames):
        if controls.stop.is_set():
            raise InterruptedError("Highlight search cancelled")
        change, _ = motion.score(frame.rgb)
        energy = frame.audio or 0
        burst = max(0, energy - (energy if previous is None else previous))
        previous = energy if previous is None else previous * 0.85 + energy * 0.15
        if model:
            similarity, label = model.score(frame.rgb)
            score = similarity if targeted else 0.84 * similarity + 0.1 * change + 0.06 * burst
        else:
            label = "Audio peak" if burst > change else "Motion peak"
            score = 0.68 * change + 0.32 * burst if frame.audio is not None else change
        if index % 4 == 0:
            controls.report(frame.time, index + 1, 0)
        if math.isfinite(score) and (targeted or score > 0.015):
            yield Moment(frame.time, label, round(min(score, 1.0), 5))


def matching_windows(samples, media, seconds):
    """Rank the visible interval, so hard transitions cannot dominate a text search."""
    times = [m.time for m in samples]
    last = max(0, media.duration - seconds)
    for start in sorted({t for t in times if t < last} | {last}):
        end = min(start + seconds, media.duration)
        window = samples[bisect_left(times, start) : bisect_left(times, end)]
        if not window:
            continue
        peak = max(window, key=lambda m: (m.score, -abs(m.time - (start + end) / 2)))
        average = sum(m.score for m in window) / len(window)
        yield peak.cut(media, seconds) | {
            "start": start,
            "end": end,
            "score": round(0.75 * average + 0.25 * peak.score, 5),
        }


def select(moments, media, count, seconds, targeted=False):
    """Suppress overlapping candidates before restoring source order."""
    selected = []
    cuts = (
        matching_windows(list(moments), media, seconds)
        if targeted
        else (m.cut(media, seconds) for m in moments)
    )
    for c in sorted(cuts, key=lambda c: c["score"], reverse=True):
        if any(c["start"] < x["end"] and c["end"] > x["start"] for x in selected):
            continue
        selected.append(c)
        if len(selected) == count:
            break
    return sorted(selected, key=lambda c: c["start"])


def highlights(
    source,
    home,
    *,
    engine="activity",
    query="",
    count=5,
    seconds=8,
    device="cpu",
    model_home=None,
    controls=None,
    index_mb=0,
):
    check_seconds(seconds)
    if type(count) is not int or not 1 <= count <= 30:
        raise ValueError("Choose between 1 and 30 highlights.")
    controls = controls or Controls()
    query = " ".join(query.split())
    if len(query) > 200 or (query and engine == "activity"):
        raise ValueError("Text search needs a prepared vision model and at most 200 characters.")
    video = VideoFile(source, fps=2, audio=not query, max_width=480)
    model = None
    if engine != "activity":
        if engine not in VISION:
            raise ValueError("Unknown search model.")
        receipt = resolve(model_home or home, engine)
        path = receipt["path"]
        model = OpenCLIP(
            device,
            *VISION[engine],
            checkpoint=path,
            prompts=(query, *PROMPTS[-2:]) if query else PROMPTS,
        )
    stats = {}
    if query and index_mb:
        from .vision.index import FrameIndex

        index = FrameIndex(
            model_home or home,
            engine + "-" + receipt["sha256"],
            "fp32-" + device,
            controls,
            index_mb,
        )
        values = index.scores(video, model, 0, video.media.duration)
        candidates = (Moment(i / 2, query, round(score, 5)) for i, score in enumerate(values))
        clips = select(candidates, video.media, count, seconds, targeted=True)
        stats = index.stats
    else:
        with closing(video.frames()) as frames:
            candidates = rank(frames, model, controls, targeted=bool(query))
            clips = select(candidates, video.media, count, seconds, targeted=bool(query))
    if controls.stop.is_set():
        raise InterruptedError("Highlight search cancelled")
    return publish(home, video.media.path, clips) | {"engine": engine} | stats
