"""Non-destructive review of ordered local edits, independent of the GUI."""

from collections import deque
from pathlib import Path

from ..media import FFMPEG, LOCAL, local_path
from ..processes import run_tool
from ..styles import grade
from . import load, save, validate
from .mixer import resolve_mix


class Timeline:
    def __init__(self, path):
        path = local_path(path).resolve()
        self.plan = load(path)
        if "mix" in self.plan:
            self.plan["mix"] = resolve_mix(self.plan["mix"], path.parent)
        self.past = deque(maxlen=50)
        self.future = deque(maxlen=50)
        for clip in self.clips:
            clip["source"] = str(local_path((path.parent / clip["source"]).resolve()))

    @property
    def clips(self):
        return self.plan["clips"]

    def snapshot(self, index, fields):
        return self.clips.copy(), index, {k: self.plan.get(k) for k in fields}

    def record(self, index, fields=()):
        # Commands replace clips instead of mutating their dictionaries.
        self.past.append(self.snapshot(index, fields))
        self.future.clear()

    def restore(self, index, redo=False):
        src, dst = (self.future, self.past) if redo else (self.past, self.future)
        if not src:
            return index
        clips, previous, metadata = src.pop()
        dst.append(self.snapshot(index, metadata))
        self.plan["clips"], index = clips, previous
        for key, value in metadata.items():
            if value is None:
                self.plan.pop(key, None)
            else:
                self.plan[key] = value
        return index

    def replace_sequence(self, index, clips):
        result = validate(self.plan | dict(clips=clips))
        if result != self.plan:
            self.record(index)
            self.plan = result

    def finish_edit(self, index, transitions, title, description):
        clips = []
        for i, (clip, kind) in enumerate(zip(self.clips, transitions, strict=True)):
            updated = clip.copy()
            if i and kind != "cut":
                updated["transition"] = kind
            else:
                updated.pop("transition", None)
            clips.append(updated)
        result = validate(self.plan | dict(clips=clips, title=title, description=description))
        if result != self.plan:
            self.record(index, ("title", "description"))
            self.plan = result

    def split(self, index, seconds, fps):
        clip = self.clips[index]
        if not clip["start"] + 1 / fps - 1e-7 <= seconds <= clip["end"] - 1 / fps + 1e-7:
            raise ValueError("Move the playhead inside the cut, at least one frame from each end.")
        left, right = clip | {"end": seconds}, clip | {"start": seconds}
        right.pop("transition", None)
        if "captions" in clip:
            left["captions"] = [
                c | {"end": min(c["end"], seconds)}
                for c in clip["captions"]
                if c["start"] < seconds
            ]
            right["captions"] = [
                c | {"start": max(c["start"], seconds)}
                for c in clip["captions"]
                if c["end"] > seconds
            ]
        for part in (left, right):
            if "moment" in part and not part["start"] <= part["moment"] < part["end"]:
                for key in ("moment", "score", "label"):
                    part.pop(key, None)
        self.record(index)
        self.clips[index : index + 1] = [left, right]
        return index + 1

    def append(self, index, clip):
        validate(self.plan | {"clips": [clip]})
        self.record(index)
        self.clips.append(clip.copy())
        return len(self.clips) - 1

    def set_captions(self, index, clips):
        updated = [
            c | {"captions": other.get("captions", [])}
            if c.get("captions", []) != other.get("captions", [])
            else c
            for c, other in zip(self.clips, clips, strict=True)
        ]
        if updated != self.clips:
            validate(self.plan | {"clips": updated})
            self.record(index)
            self.plan["clips"] = updated

    def trim(self, index, start, end):
        updated = self.clips[index] | {"start": float(start), "end": float(end)}
        validate(self.plan | {"clips": [updated]})
        if updated != self.clips[index]:
            self.record(index)
            self.clips[index] = updated

    def move(self, index, step):
        destination = index + step
        if 0 <= destination < len(self.clips):
            self.record(index)
            self.clips.insert(destination, self.clips.pop(index))
            return destination
        return index

    def remove(self, index):
        if len(self.clips) == 1:
            raise ValueError("Keep at least one clip")
        self.record(index)
        del self.clips[index]

    def write(self, path, ratio, fps, *, style=None, size=None):
        plan = self.plan | {"aspect_ratio": ratio, "output_fps": int(fps)}
        if style is not None:
            plan["style"] = style
        if size is not None:
            plan["short_side"] = size
        save(path, plan)


def preview(clip, style="Auto", ratio=None, portrait="crop", *, cover=False):
    """Return a bounded PNG of the first visible frame, never launch the input."""
    from ..media import VIDEO
    from .render import framing

    source = local_path(local_path(clip["source"]).resolve(strict=True))
    if source.suffix.lower() not in VIDEO or not source.is_file():
        raise ValueError("Choose a local video.")
    filters = framing(
        ratio or "16:9", 720 if cover else 360 if ratio else 180, portrait, clip, still=True
    )
    result = run_tool(
        [
            *FFMPEG,
            *LOCAL,
            "-ss",
            str(clip["start"]),
            *(["-t", str(clip["end"] - clip["start"])] if cover else []),
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-frames:v",
            "1",
            "-vf",
            filters + ",setsar=1" + grade(style),
            "-c:v",
            "png",
            "-f",
            "image2pipe",
            "pipe:1",
        ],
        timeout=20,
        capture_output=True,
    )
    if result.returncode or not result.stdout:
        raise ValueError(f"Could not preview {Path(source).name}. Check the file and in point.")
    return result.stdout
