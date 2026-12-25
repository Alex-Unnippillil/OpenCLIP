"""Select one encoder for the whole montage. Never silently change the video codec."""

import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from ..media import FFMPEG, LOCAL, probe, run

CODECS = {"h264": "H.264", "hevc": "H.265", "av1": "AV1"}
DEVICES = {"auto": "Auto", "nvenc": "NVENC", "qsv": "Intel QSV", "amf": "AMD AMF", "cpu": "CPU"}
PORTRAIT = {
    "crop": "Center crop",
    "fit": "Full frame with blurred background",
    "track": "Follow tracked subjects",
}


def frame_size(ratio, short):
    long = short * 16 // 9
    return (long, short) if ratio == "16:9" else (short, long)


@dataclass(frozen=True)
class Encoder:
    name: str
    flags: tuple[str, ...]

    @property
    def hardware(self):
        return self.name.endswith(("_nvenc", "_qsv", "_amf"))

    def args(self):
        pixels = "nv12" if self.name.endswith(("_qsv", "_amf")) else "yuv420p"
        return ["-c:v", self.name, "-pix_fmt", pixels, "-bf", "0", *self.flags]


SOFTWARE = {
    "h264": [Encoder("libx264", ("-preset", "veryfast", "-crf", "21"))],
    "hevc": [
        Encoder(
            "libx265", ("-preset", "fast", "-crf", "24", "-x265-params", "log-level=error:pools=4")
        )
    ],
    "av1": [
        Encoder(
            "libaom-av1",
            ("-cpu-used", "8", "-crf", "30", "-b:v", "0", "-threads", "4", "-lag-in-frames", "0"),
        ),
        Encoder("libsvtav1", ("-preset", "10", "-crf", "30")),
    ],
}


def candidates_for(codec, device):
    if codec not in CODECS or device not in DEVICES:
        raise ValueError("Choose a supported MP4 codec and encoder.")
    candidates = []
    if device in ("nvenc", "auto"):
        quality = {"h264": "21", "hevc": "24", "av1": "26"}[codec]
        flags = ("-preset", "p4", "-rc", "vbr", "-cq", quality, "-b:v", "0")
        candidates.append(Encoder(f"{codec}_nvenc", flags))
    if device in ("qsv", "auto"):
        candidates.append(Encoder(f"{codec}_qsv", ("-preset", "fast", "-global_quality", "22")))
    if device in ("amf", "auto"):
        candidates.append(
            Encoder(
                f"{codec}_amf", ("-quality", "balanced", "-rc", "cqp", "-qp_i", "20", "-qp_p", "23")
            )
        )
    if device in ("auto", "cpu"):
        candidates.extend(SOFTWARE[codec])
    return candidates


def reset_encoder_cache():
    select_encoder.cache_clear()


def check_profile(codec, device, size, fps, stop):
    """Write, inspect and decode real MP4 video at the requested output settings."""
    reset_encoder_cache()
    with TemporaryDirectory(prefix="gcm-profile-") as tmp:
        return _select(codec, device, size, fps, Path(tmp), stop)


@lru_cache(maxsize=24)
def select_encoder(codec, device, size, fps):
    return _select(codec, device, size, fps)


def _select(codec, device, size, fps, folder=None, stop=None):
    failures = []
    width, height = size
    for candidate in candidates_for(codec, device):
        if stop is not None and stop.is_set():
            raise InterruptedError("Encoder check cancelled")
        target = folder / f"{candidate.name}.mp4" if folder else None
        try:
            # A compiled-in encoder can still fail with the installed driver or frame size.
            run(
                [
                    *FFMPEG,
                    "-f",
                    "lavfi",
                    "-i",
                    f"color=size={width}x{height}:rate={fps}",
                    "-frames:v",
                    "2",
                    *candidate.args(),
                    *([str(target)] if target else ["-f", "null", "-"]),
                ],
                20,
            )
            if target:
                if stop.is_set():
                    raise InterruptedError("Encoder check cancelled")
                info = probe(target)
                if (info.width, info.height, info.codec, info.frames) != (width, height, codec, 2):
                    raise RuntimeError("Unexpected video format or frame count.")
                run([*FFMPEG, "-xerror", *LOCAL, "-i", str(target), "-f", "null", "-"], 20)
            return candidate
        except (RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
            failures.append(f"{candidate.name}: {str(exc)[:240]}")
    hint = (
        "Choose Auto to allow CPU encoding."
        if device in ("nvenc", "qsv", "amf")
        else ("Check your FFmpeg build or choose another codec.")
    )
    raise RuntimeError(
        f"{CODECS[codec]} unavailable at {width} × {height}. {hint} " + " / ".join(failures)
    )
