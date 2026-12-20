"""A disk-backed compressed ring. No historical raw frame queue."""

import math
import os
import shutil
import subprocess
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile

import numpy as np

from ..media import FFMPEG, run
from ..processes import start_tool
from .encoder import negotiate


@dataclass(frozen=True)
class Window:
    key: int
    start: float
    end: float
    others: tuple[int, ...] = ()


class SegmentRing:
    """One-second keyframed MKV segments with optional fast desktop replay.

    Only the capture thread owns the ring. The writer gets immutable snapshots.
    Desktop saves start on a keyframe so the running encoder never has to encode
    the same video twice. Exact CLI cuts retain their frame-accurate transcode.
    """

    def __init__(
        self,
        directory,
        size,
        fps=30,
        pre=8,
        post=4,
        encoder="h264_nvenc",
        lag=3,
        *,
        replay=False,
        low_impact=False,
    ):
        self.output = Path(directory)
        self.output.mkdir(exist_ok=True, parents=True)
        width, height = size
        if min(size) < 2 or width % 2 or height % 2 or not 1 <= fps <= 120:
            raise ValueError("Use positive even dimensions and 1–120 FPS")
        if not all(math.isfinite(t) and t >= 0 for t in (pre, post, lag)) or post == 0:
            raise ValueError("Invalid replay window")
        self.width, self.height = size
        self.pre, self.post, self.lag, self.fps = pre, post, lag, fps
        self.encoder, self.args = negotiate(encoder, width, height, fps)
        self.frames = self.oldest = self.closed = 0
        self.replay = replay
        self.low_impact = low_impact
        if low_impact and self.encoder == "libx264":
            self.args = tuple("superfast" if arg == "veryfast" else arg for arg in self.args) + (
                "-threads:v",
                "2",
            )
        self.limit = 2 * (pre + post) + 1
        self.writes = deque()
        self.pending = []
        self.saved = {}
        self.exports = {}
        self.proc = None
        self.audio = None

    def __enter__(self):
        self.temp = TemporaryDirectory(dir=self.output, prefix="ring-")
        self.root = Path(self.temp.name)
        self.log = TemporaryFile()
        self.writer = ThreadPoolExecutor(max_workers=1)
        try:
            self.proc = start_tool(
                [
                    *FFMPEG,
                    *(["-filter_threads", "2"] if self.low_impact else []),
                    "-f",
                    "rawvideo",
                    "-pix_fmt",
                    "rgb24",
                    "-video_size",
                    f"{self.width}x{self.height}",
                    "-framerate",
                    str(self.fps),
                    "-i",
                    "pipe:0",
                    "-an",
                    *self.args,
                    "-f",
                    "segment",
                    "-segment_time",
                    "1",
                    "-reset_timestamps",
                    "1",
                    "s%09d.mkv",
                ],
                cwd=self.root,
                stdin=subprocess.PIPE,
                stderr=self.log,
                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | (getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) if self.low_impact else 0),
                start_new_session=os.name != "nt",
            )
        except BaseException:
            self.writer.shutdown()
            self.log.close()
            self.temp.cleanup()
            raise
        return self

    @property
    def duration(self):
        return self.frames / self.fps

    def segment(self, index):
        return self.root / f"s{index:09d}.mkv"

    def push(self, rgb: np.ndarray):
        if rgb.shape != (self.height, self.width, 3) or rgb.dtype != np.uint8:
            raise ValueError("Frame format changed during capture")
        try:
            self.proc.stdin.write(memoryview(np.ascontiguousarray(rgb)).cast("B"))
        except (OSError, BrokenPipeError) as exc:
            raise RuntimeError(self._error()) from exc
        self.frames += 1
        if self.frames % self.fps == 0:
            self._rotate()

    def mark(self, key, time):
        if not math.isfinite(time) or not 0 <= time < self.duration:
            raise ValueError("Event is outside captured time")
        # Include the frame containing a fractional mark, even at the end of capture.
        start_frame = math.floor((time - self.pre) * self.fps + 1e-8)
        start = max(0, min(start_frame, self.frames - 1) / self.fps)
        if start < self.oldest:
            raise ValueError("Event is older than retained history")
        end = max(
            (round(time * self.fps) + 1) / self.fps, round((time + self.post) * self.fps) / self.fps
        )
        if self.replay:
            start = math.floor(start)
            # A late model result can precede a manual marker. Preserve both
            # and bound the union even when detections keep arriving.
            for i, prior in reversed(list(enumerate(self.pending))):
                left, right = min(prior.start, start), max(prior.end, end)
                if start < prior.end and prior.start < end and right - left <= self.limit:
                    self.pending[i] = Window(prior.key, left, right, (*prior.others, key))
                    return
        self.pending.append(Window(key, start, end))

    def _rotate(self, final=False):
        self._collect()
        # A new file guarantees that the preceding segment has been closed.
        while self.segment(self.closed + 1).exists():
            self.closed += 1
        if final and self.segment(self.closed).exists():
            self.closed += 1
        ready = self.duration if final else min(self.closed, self.duration)
        for event in self.pending.copy():
            if not final and event.end > ready:
                continue
            end = min(event.end, ready)
            folder = self.root / f"event-{event.key}"
            folder.mkdir()
            names = []
            for i in range(math.floor(event.start), math.ceil(end)):
                part = self.segment(i)
                try:
                    os.link(part, folder / part.name)
                except OSError:
                    shutil.copyfile(part, folder / part.name)
                names.append(f"file '{part.name}'\nduration 1\n")
            (folder / "parts.txt").write_text("".join(names), encoding="ascii")
            if self.audio is not None:
                self.audio.save(folder / "audio.wav", event.start, end)
            self.saved[event.key] = event.others
            # Bound snapshots to one write and one queued job. Surface I/O
            # failures to the capture thread, including the last write on stop.
            self._collect(block=len(self.writes) >= 2)
            self.writes.append(
                self.writer.submit(self._export, event.key, folder, event.start, end)
            )
            self.pending.remove(event)
        keep = min(
            [max(0, self.duration - self.pre - self.lag - 1), *(e.start for e in self.pending)]
        )
        while self.oldest < min(self.closed, math.floor(keep)):
            self.segment(self.oldest).unlink()
            self.oldest += 1

    def _collect(self, block=False):
        while self.writes and (block or self.writes[0].done()):
            key, result = self.writes.popleft().result()
            self.exports[key] = result
            block = False

    def _export(self, key, folder, start, end):
        dest = self.output / f"event-{key:06d}.mkv"
        audio = []
        if self.audio is not None:
            audio = [
                "-itsoffset",
                str(start % 1),
                "-i",
                str(folder / "audio.wav"),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:a",
                "aac",
            ]
        video = ["-c:v", "copy"] if self.replay else ["-ss", str(start % 1), *self.args]
        run(
            [
                *FFMPEG,
                "-f",
                "concat",
                "-safe",
                "1",
                "-i",
                str(folder / "parts.txt"),
                *audio,
                *video,
                "-t",
                str(end - start),
                str(dest),
            ]
        )
        shutil.rmtree(folder)
        return key, (dest.resolve(), start, end)

    def _error(self):
        self.log.seek(0)
        return self.log.read().decode(errors="replace")[-2000:] or "FFmpeg recording failed"

    def finish(self):
        if self.proc is None:
            return
        try:
            try:
                self.proc.stdin.close()
            except BrokenPipeError:
                pass
            if self.proc.wait(timeout=45):
                raise RuntimeError(self._error())
            self._rotate(final=True)
            if self.closed != math.ceil(self.duration):
                raise RuntimeError("Unexpected segment count. Check encoder keyframe support.")
            while self.writes:
                self._collect(block=True)
        finally:
            self._cleanup()

    def _cleanup(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        if not self.proc.stdin.closed:
            self.proc.stdin.close()
        self.proc = None
        self.writer.shutdown()
        self.log.close()
        self.temp.cleanup()

    def __exit__(self, exc_type, exc, tb):
        if self.proc is not None:
            if exc_type is None:
                self.finish()
            else:
                self._cleanup()
