"""Select one encoder for the whole montage. Never silently change the video codec."""

import subprocess
from dataclasses import dataclass
from functools import lru_cache

from ..media import FFMPEG, run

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


@lru_cache(maxsize=24)
def select_encoder(codec, device, size, fps):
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
    failures = []
    width, height = size
    for candidate in candidates:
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
                    "-f",
                    "null",
                    "-",
                ],
                20,
            )
            return candidate
        except (RuntimeError, subprocess.TimeoutExpired) as exc:
            failures.append(f"{candidate.name}: {str(exc)[:240]}")
    hint = (
        "Choose Auto to allow CPU encoding."
        if device in ("nvenc", "qsv", "amf")
        else ("Check your FFmpeg build or choose another codec.")
    )
    raise RuntimeError(
        f"{CODECS[codec]} unavailable at {width} × {height}. {hint} " + " / ".join(failures)
    )
