"""Inspect local drafts and plan explicit media repairs without rewriting edit lists."""

import subprocess
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..media import VIDEO, local_path, probe
from .timeline import Timeline

MAX_SECONDS = (2**31 - 1) / 1000  # QSlider positions use signed 32-bit milliseconds.


def check_duration(clips):
    if (
        any(c["end"] > MAX_SECONDS for c in clips)
        or sum(c["end"] - c["start"] for c in clips) > MAX_SECONDS
    ):
        raise ValueError("Recording or sequence exceeds the desktop timeline's 24.8-day range.")


def missing_recordings(clips):
    """One prompt per missing path, covering even its last use in an unordered edit."""
    limits = {}
    for clip in clips:
        path = clip["source"]
        limits[path] = max(clip["end"], limits.get(path, 0))
    return {path: end for path, end in limits.items() if not local_path(path).is_file()}


@dataclass(frozen=True)
class Draft:
    path: Path
    saved: datetime
    names: tuple[str, ...]
    cuts: int
    seconds: float
    missing: int
    title: str


def drafts_in(folder, stop=None):
    """Newest first. Keep moved recordings discoverable. Ignore incomplete saves."""
    entries = []
    for path in (local_path(folder) / "drafts").glob("*.edl.json"):
        if stop is not None and stop.is_set():
            return
        try:
            if not path.is_symlink() and path.is_file():
                entries.append((path.stat().st_mtime_ns, path))
        except OSError:
            continue  # Another window may have rotated a draft.
    for modified, path in sorted(entries, reverse=True):
        if stop is not None and stop.is_set():
            return
        try:
            timeline = Timeline(path)
            clips = timeline.clips
            check_duration(clips)
            names = tuple(dict.fromkeys(Path(c["source"]).name for c in clips))
            yield Draft(
                path=path,
                saved=datetime.fromtimestamp(modified / 1e9),
                names=names,
                cuts=len(clips),
                seconds=sum(c["end"] - c["start"] for c in clips),
                missing=len(missing_recordings(clips)),
                title=timeline.plan.get("title", "").strip() or names[0],
            )
        except (ValueError, OSError, OverflowError, RuntimeError):
            continue


def match_folder(missing, folder, stop=None):
    """Propose only unambiguous, direct children of the chosen local folder."""
    root = local_path(local_path(folder).resolve(strict=True))
    if not root.is_dir():
        raise ValueError("Choose a local folder containing the recordings.")
    counts = Counter(Path(source).name.casefold() for source in missing)
    matches = {}
    for source in missing:
        if stop is not None and stop.is_set():
            raise InterruptedError("Folder search cancelled.")
        name = Path(source).name
        if counts[name.casefold()] != 1 or Path(name).suffix.lower() not in VIDEO:
            continue
        path = root / name
        if path.is_file() and not path.is_symlink() and path.resolve().parent == root:
            matches[source] = str(path)
    return matches


class RecordingError(ValueError):
    def __init__(self, source, message):
        self.source = source
        super().__init__(message)


def verify_recordings(missing, replacements, stop):
    """Return validated media only when the complete selection covers the edit."""
    checked = {}
    seen = {}
    for source, end in missing.items():
        if stop.is_set():
            raise InterruptedError("Reconnection cancelled.")
        if source not in replacements:
            raise RecordingError(source, "Choose the missing recording first.")
        try:
            path = local_path(local_path(replacements[source]).resolve(strict=True))
            if path in seen:
                raise RecordingError(
                    source,
                    "Two different recordings point to the same file. Choose a distinct file for each.",
                )
            media = probe(path)
        except RecordingError:
            raise
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            raise RecordingError(
                source,
                "Could not read this video. Choose a local recording and check FFmpeg in System.",
            ) from exc
        if media.duration + 0.001 < end:
            raise RecordingError(
                source,
                f"This video ends at {media.duration:.3f} s. The edit uses it through {end:.3f} s.",
            )
        seen[path] = source
        checked[source] = media
    if stop.is_set():
        raise InterruptedError("Reconnection cancelled.")
    return checked


def repaired_clips(clips, checked):
    return [
        c | {"source": str(checked[c["source"]].path)} if c["source"] in checked else c
        for c in clips
    ]
