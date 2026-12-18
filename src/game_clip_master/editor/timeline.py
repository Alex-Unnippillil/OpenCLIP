"""Non-destructive review of ordered local edits, independent of the GUI."""

import subprocess
from pathlib import Path

from ..media import FFMPEG, LOCAL, local_path
from ..styles import grade
from . import load, save, validate


class Timeline:
    def __init__(self, path):
        path = local_path(path).resolve()
        self.plan = load(path)
        for clip in self.clips:
            clip["source"] = str(local_path((path.parent / clip["source"]).resolve()))

    @property
    def clips(self):
        return self.plan["clips"]

    def trim(self, index, start, end):
        updated = self.clips[index] | {"start": float(start), "end": float(end)}
        validate(self.plan | {"clips": [updated]})
        self.clips[index] = updated

    def move(self, index, step):
        destination = index + step
        if 0 <= destination < len(self.clips):
            self.clips.insert(destination, self.clips.pop(index))
            return destination
        return index

    def remove(self, index):
        if len(self.clips) == 1:
            raise ValueError("Keep at least one clip")
        del self.clips[index]

    def write(self, path, ratio, fps):
        save(path, self.plan | {"aspect_ratio": ratio, "output_fps": int(fps)})


def preview(clip, style="Auto"):
    """Return a bounded PNG of the first visible frame, never launch the input."""
    source = local_path(clip["source"])
    result = subprocess.run(
        [
            *FFMPEG,
            *LOCAL,
            "-ss",
            str(clip["start"]),
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-frames:v",
            "1",
            "-vf",
            "scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2"
            + grade(style),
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
