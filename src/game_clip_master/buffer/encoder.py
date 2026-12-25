"""Negotiate the installed encoder and run a real encode before accepting hardware."""

import re
import subprocess
from functools import lru_cache

from ..media import FFMPEG, run

NVENC = ("h264_nvenc", "hevc_nvenc", "av1_nvenc")


H264 = ("h264_nvenc", "h264_qsv", "h264_amf", "libx264")


def encoders():
    listing = run(["ffmpeg", "-hide_banner", "-encoders"], 12)
    return [name for name in (*NVENC, *H264[1:]) if re.search(rf"\b{name}\b", listing)]


def flags(name, fps):
    args = [
        "-c:v",
        name,
        "-pix_fmt",
        "nv12" if name in ("h264_qsv", "h264_amf") else "yuv420p",
        "-g",
        str(fps),
        "-bf",
        "0",
        "-force_key_frames",
        "expr:gte(t,n_forced*1)",
    ]
    if name == "libx264":
        return [*args, "-preset", "veryfast", "-tune", "zerolatency", "-sc_threshold", "0"]
    if name == "h264_qsv":
        return [*args, "-preset", "veryfast", "-global_quality", "22"]
    if name == "h264_amf":
        return [*args, "-quality", "speed", "-rc", "cqp", "-qp_i", "21", "-qp_p", "23"]
    help_text = run(["ffmpeg", "-hide_banner", "-h", f"encoder={name}"], 10)
    options = set(re.findall(r"(?m)^\s+-(\w+)\s", help_text))
    if "preset" in options and re.search(r"(?m)^\s+p4\s", help_text):
        args.extend(["-preset", "p4"])
    if "forced-idr" in help_text:
        args.extend(["-forced-idr", "1"])
    if "cq" in options:
        args.extend(["-cq", "21", "-b:v", "0"])
    return args


def trial(name, width, height, fps):
    """Try this exact encoder. Do not count a software retry as a hardware pass."""
    args = flags(name, fps)
    run(
        [
            *FFMPEG,
            "-f",
            "lavfi",
            "-i",
            f"color=size={width}x{height}:rate={fps}",
            "-frames:v",
            "2",
            *args,
            "-f",
            "null",
            "-",
        ],
        20,
    )
    return tuple(args)


@lru_cache(maxsize=16)
def negotiate(requested, width, height, fps):
    if requested not in (*NVENC, *H264, "auto"):
        raise ValueError("Unknown video encoder")
    available = encoders()
    errors = []
    for name in H264 if requested == "auto" else dict.fromkeys([requested, "libx264"]):
        if name not in available:
            errors.append(f"{name} unavailable")
            continue
        try:
            return name, trial(name, width, height, fps)
        except (RuntimeError, subprocess.TimeoutExpired) as exc:
            errors.append(str(exc))
    raise RuntimeError("Encoder probe failed: " + " / ".join(errors))
