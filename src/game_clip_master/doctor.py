"""Local capability checks. No model loads, driver writes or downloads."""

import importlib.metadata as metadata
import platform
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from packaging.specifiers import SpecifierSet

from .buffer.encoder import H264, NVENC, encoders, negotiate
from .drivers import driver_support, intel_npu_driver
from .media import FFMPEG, LOCAL, probe, run

ORT = ("onnxruntime", "onnxruntime-gpu", "onnxruntime-openvino")


def version(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def runtime_distributions():
    return {name: installed for name in ORT if (installed := version(name))}


def require_single_runtime():
    packages = runtime_distributions()
    if len(packages) > 1:
        raise RuntimeError(f"Conflicting ONNX runtimes {list(packages)}. Recreate a clean venv.")
    return packages


def providers():
    if not require_single_runtime():
        return []
    import onnxruntime as ort

    return ort.get_available_providers()


def check_target(torch):
    driver = driver_support()
    if not driver["supports_13_2"]:
        raise RuntimeError(f"Cannot verify CUDA 13.2 driver support: {driver}")
    if torch.version.cuda != "13.2" or torch.__version__ not in SpecifierSet(">=2.15,<2.16"):
        raise RuntimeError("Install official PyTorch 2.15.x cu132 wheels first")
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable")
    capability = torch.cuda.get_device_capability()
    if capability != (12, 0):
        raise RuntimeError(f"Expected sm_120, found {capability}")
    with torch.inference_mode():
        matrix = torch.ones((256, 256), dtype=torch.float32, device="cuda")
        result = matrix @ matrix
        torch.cuda.synchronize()
        if not result.is_cuda or not bool((result == 256).all().item()):
            raise RuntimeError("CUDA matmul result failed validation")
    return {
        "device": torch.cuda.get_device_name(),
        "architecture": "sm_120",
        "matmul": "passed",
        "cuda": torch.version.cuda,
    }


def cuda():
    import torch

    return check_target(torch)


def version_pair(line):
    match = re.search(r"version n?(\d+)\.(\d+)", line)
    return tuple(map(int, match.groups())) if match else (0, 0)


def ffmpeg():
    line = run(["ffmpeg", "-version"], 10).splitlines()[0]
    probe = run(["ffprobe", "-version"], 10).splitlines()[0]
    number = min(version_pair(line), version_pair(probe))
    return {
        "version": line,
        "target": number >= (9, 1),
        "supported": number >= (8, 1),
        "ffprobe": probe,
        "encoders": encoders(),
    }


def check_media():
    """Test the model-free desktop path even on machines with no GPU or inputs."""
    with TemporaryDirectory(prefix="gcm-check-") as tmp:
        video = Path(tmp) / "media test.mp4"
        run(
            [
                *FFMPEG,
                "-f",
                "lavfi",
                "-i",
                "color=size=160x90:rate=24:duration=0.25",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=48000:cl=stereo:d=0.25",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(video),
            ],
            20,
        )
        media = probe(video)
        if (
            (media.codec, media.width, media.height, media.frames) != ("h264", 160, 90, 6)
            or not media.audio
            or abs(media.duration - 0.25) > 0.001
        ):
            raise RuntimeError("Unexpected streams or duration in the temporary MP4.")
        run([*FFMPEG, "-xerror", *LOCAL, "-i", str(video), "-f", "null", "-"], 20)


def media_check():
    try:
        check_media()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        return {
            "passed": False,
            "error": str(exc),
            "action": (
                "Check that FFmpeg with libx264 and AAC, and ffprobe, are on PATH. "
                "Check the temporary folder is writable. Restart the app or terminal and retry."
            ),
        }
    return {"passed": True, "detail": "Encoded, inspected and decoded an H.264/AAC MP4."}


def encoder_trials():
    result = {}
    for name in (*NVENC, *H264[1:]):
        try:
            selected, _ = negotiate(name, 1920, 1080, 30)
            result[name] = {"passed": selected == name, "selected": selected}
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            result[name] = {"passed": False, "error": str(exc)}
    return result


def report(probe_encoders=False):
    from .vision.openvino import available_devices

    result = {
        "python": platform.python_version(),
        "system": platform.platform(),
        "torch": version("torch"),
        "open_clip": version("open_clip_torch"),
        "openvino": version("openvino"),
        "onnxruntime": runtime_distributions(),
        "nvidia_driver": driver_support(),
        "intel_npu_driver": intel_npu_driver(),
    }
    checks = {"cuda": cuda, "providers": providers, "ffmpeg": ffmpeg}
    if probe_encoders:
        checks["encoder_trials_1080p30"] = encoder_trials
    if result["openvino"]:
        checks["openvino_devices"] = available_devices
    else:
        result["openvino_devices"] = []
    for name, check in checks.items():
        try:
            result[name] = check()
        except Exception as exc:
            result[name] = {"error": f"{type(exc).__name__}: {exc}"}
    result["target_ready"] = bool(
        result["cuda"].get("matmul") == "passed"
        and result["ffmpeg"].get("supported")
        and result["open_clip"]
        and result["open_clip"] in SpecifierSet(">=4.2.1,<5")
        and isinstance(result["providers"], list)
    )
    return result
