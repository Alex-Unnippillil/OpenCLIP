"""Shared local-only FFmpeg primitives. Arguments are always passed without a shell."""

import json
import math
import os
import re
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryFile

from .processes import run_tool, start_tool

FFMPEG = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-n"]
LOCAL = ["-protocol_whitelist", "file,pipe"]
VIDEO = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".ts"}


def local_path(value):
    """Reject UNC, device, URL, stream and drive-relative paths before touching disk."""
    raw = os.fspath(value).replace("\\", "/")
    tail = raw[2:] if re.match(r"^[a-zA-Z]:/", raw) else raw
    if not raw.strip() or raw.startswith("//") or ":" in tail or "\0" in raw:
        raise ValueError("Use a local filesystem path")
    path = Path(value)
    if os.name == "nt":
        import ctypes

        drive = path.absolute().anchor
        if ctypes.windll.kernel32.GetDriveTypeW(drive) == 4:
            raise ValueError("Network drives are not supported")
    return path


@dataclass(frozen=True)
class Media:
    path: Path
    width: int
    height: int
    duration: float
    audio: bool
    codec: str = ""
    frames: int | None = None
    audio_count: int = 0


def run(args, timeout=600):
    result = run_tool(
        args, capture_output=True, timeout=timeout, encoding="utf-8", errors="replace"
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[-2000:] or f"{args[0]} failed")
    return result.stdout


def probe(source: Path) -> Media:
    path = local_path(local_path(source).resolve(strict=True))
    if path.suffix.lower() not in VIDEO or not path.is_file():
        raise ValueError(f"Expected a local video file: {path}")
    data = json.loads(
        run(
            [
                "ffprobe",
                "-v",
                "error",
                *LOCAL,
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(path),
            ],
            30,
        )
    )
    streams = data.get("streams", [])
    video = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video"
            and not any(
                s.get("disposition", {}).get(key)
                for key in ("attached_pic", "timed_thumbnails", "still_image")
            )
        ),
        None,
    )
    if not video:
        raise ValueError(
            "Source has no video stream to play. Select a recording with moving video."
        )
    container = data.get("format", {})
    if video.get("duration") in (None, "N/A"):
        duration = float(container.get("duration", 0))
        # Matroska's segment duration includes a positive timestamp offset.
        if "matroska" in container.get("format_name", "").split(","):
            duration -= max(0, float(container.get("start_time", 0)))
    else:
        duration = float(video["duration"])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Source requires a finite, positive duration")
    if not video.get("width") or not video.get("height"):
        raise ValueError("Missing video dimensions. Check that recording has finished.")
    audio_count = sum(s.get("codec_type") == "audio" for s in streams)
    return Media(
        path,
        video["width"],
        video["height"],
        duration,
        bool(audio_count),
        video.get("codec_name", ""),
        int(video["nb_frames"]) if str(video.get("nb_frames")).isdigit() else None,
        audio_count,
    )


@contextmanager
def decoded(args):
    """Drain errors to a temporary file so a full stderr pipe cannot block decoding."""
    with TemporaryFile() as log:
        proc = start_tool([*FFMPEG, *args, "pipe:1"], stdout=subprocess.PIPE, stderr=log)
        try:
            yield proc.stdout
            if proc.wait(timeout=30):
                log.seek(0)
                raise RuntimeError(log.read().decode(errors="replace")[-2000:])
        finally:
            proc.stdout.close()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
