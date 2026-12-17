"""Command-line entry point. A replay scan never starts a display or microphone."""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path

from . import doctor
from .buffer.encoder import NVENC
from .capture.file import VideoFile
from .capture.windows import DXCam, WindowsCapture
from .editor.render import render
from .fusion import Scorer
from .pipeline import Session, Settings
from .storage import Store
from .vision import Analyzer, Motion
from .vision.openclip import OpenCLIP
from .vision.openvino import OpenVINO, export_bundle

HOME = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share")) / "GameClipMaster"
MODELS = {"openclip": ("ViT-B-32", "openai"), "mobileclip2": ("MobileCLIP2-S0", "dfndr2b")}


def parser():
    root = argparse.ArgumentParser(prog="gcm", description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)
    health = commands.add_parser("doctor", help="Report capabilities as JSON")
    health.add_argument(
        "--require-target", action="store_true", help="Fail if CUDA target checks fail"
    )
    provision = commands.add_parser("prepare-model", help="Explicitly allow one model download")
    provision.add_argument("--model", choices=MODELS, default="openclip")
    export = commands.add_parser("export-openvino", help="Convert the cached OpenAI image encoder")
    export.add_argument("directory", type=Path)
    edit = commands.add_parser("render-edl", help="Render a validated edit list to a new MP4")
    edit.add_argument("edl", type=Path)
    edit.add_argument("output", type=Path)
    edit.add_argument("--short-side", type=int, default=1080)
    file = commands.add_parser("scan-file", help="Score an existing recording and write an EDL")
    file.add_argument("source", type=Path)
    file.add_argument("--audio", action="store_true", help="Use synchronized RMS audio energy")
    live = commands.add_parser("run-live", help="Capture the selected Windows display until Ctrl+C")
    live.add_argument("--backend", choices=["dxcam", "windows-capture"], default="dxcam")
    live.add_argument("--monitor", type=int, default=0, help="Zero-based output index")
    live.add_argument("--fps", type=int, default=30)
    live.add_argument("--width", type=int, default=1920, help="Maximum encoded width")
    live.add_argument("--encoder", choices=(*NVENC, "libx264"), default="h264_nvenc")
    live.add_argument("--duration", type=float, help="Stop automatically after this many seconds")
    live.add_argument("--audio-device", type=int, help="Optional explicit sounddevice input index")
    for sub in (file, live, edit):
        sub.add_argument("--home", type=Path, default=HOME, help="Session and database directory")
    for sub in (file, live):
        sub.add_argument("--vision", choices=["motion", *MODELS, "openvino"], default="motion")
        sub.add_argument("--bundle", type=Path, help="OpenVINO bundle directory")
        sub.add_argument(
            "--device", choices=["cpu", "cuda"], default="cuda", help="OpenCLIP device"
        )
        sub.add_argument("--sample-fps", type=int, default=4)
        sub.add_argument("--output-fps", type=int, default=30)
        sub.add_argument("--ratio", choices=["16:9", "9:16"], default="16:9")
        sub.add_argument(
            "--mark-at",
            type=float,
            action="append",
            default=[],
            help="Also keep this timestamp (repeatable)",
        )
        for name, default in [
            ("pre", 8),
            ("post", 4),
            ("threshold", 0.7),
            ("hysteresis", 0.15),
            ("window", 0.6),
            ("cooldown", 6),
            ("dedup", 2),
        ]:
            sub.add_argument("--" + name, type=float, default=default)
        sub.add_argument(
            "--weights",
            type=float,
            nargs=3,
            metavar=("VISION", "AUDIO", "HUD"),
            default=(0.65, 0.2, 0.15),
        )
    return root


def execute(args):
    doctor.require_single_runtime()
    if args.command == "prepare-model":
        name, weights = MODELS[args.model]
        OpenCLIP("cpu", name, weights, download=True)
        return {"cached": name, "weights": weights}
    if args.command == "export-openvino":
        export_bundle(OpenCLIP("cpu"), args.directory)
        return {"bundle": str(args.directory)}
    if args.command == "render-edl":
        with Store(args.home) as store:
            project = render(args.edl, args.output, args.short_side)
            store.exported(project, args.output)
            return {"project": project, "output": str(args.output.resolve())}

    config = Settings(
        args.pre, args.post, args.sample_fps, args.output_fps, args.ratio, tuple(args.mark_at)
    )
    scorer = Scorer(
        args.threshold, args.hysteresis, args.window, args.cooldown, args.dedup, args.weights
    )
    with ExitStack() as stack:
        if args.vision == "openvino":
            if not args.bundle:
                raise ValueError("Supply --bundle for OpenVINO")
            vision = OpenVINO(args.bundle)
            stack.callback(vision.close)
        elif args.vision == "motion":
            vision = Motion()
        else:
            vision = OpenCLIP(args.device, *MODELS[args.vision])
        analyzer = Analyzer(vision)
        session = Session(stack.enter_context(Store(args.home)), scorer, config)
        if args.command == "scan-file":
            result = session.scan(VideoFile(args.source, args.sample_fps, args.audio), analyzer)
        else:
            backend = DXCam if args.backend == "dxcam" else WindowsCapture
            result = session.live(
                backend(args.fps, args.monitor),
                analyzer,
                args.fps,
                args.encoder,
                args.duration,
                args.width,
                args.audio_device,
            )
        result["vision"] = args.vision
        if isinstance(vision, OpenVINO):
            result.update(device=vision.device, fallbacks=vision.errors)
        return result


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "doctor":
            answer = doctor.report()
            print(json.dumps(answer, indent=2))
            return int(args.require_target and not answer["target_ready"])
        print(json.dumps(execute(args), indent=2))
        return 0
    except (
        RuntimeError,
        ValueError,
        OSError,
        ImportError,
        LookupError,
        sqlite3.Error,
        subprocess.SubprocessError,
    ) as exc:
        print(f"gcm: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
