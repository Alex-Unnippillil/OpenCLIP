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
from .controls import Controls
from .editor.encoding import CODECS, DEVICES, PORTRAIT
from .editor.render import render
from .fusion import Scorer
from .pipeline import Session, Settings
from .storage import Store
from .styles import STYLES
from .vision import Analyzer, Hud, Motion
from .vision.clap import from_record
from .vision.models import MODELS, VISION, inventory, prepare, resolve
from .vision.openclip import OpenCLIP
from .vision.openvino import OpenVINO, export_bundle

HOME = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share")) / "GameClipMaster"


def parser():
    root = argparse.ArgumentParser(prog="gcm", description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)
    health = commands.add_parser("doctor", help="Report capabilities as JSON")
    health.add_argument(
        "--probe-encoders", action="store_true", help="Try each encoder on synthetic 1080p30 frames"
    )
    health.add_argument(
        "--probe-devices",
        action="store_true",
        help="Run a small calculation on each detected OpenVINO device without downloading models",
    )
    health.add_argument(
        "--require-media",
        action="store_true",
        help="Test a temporary H.264/AAC MP4 and fail if encoding, probing or decoding fails",
    )
    desktop = commands.add_parser("desktop", help="Open the local replay and editing window")
    desktop.add_argument("--classic", action="store_true", help="Use the classic Tk controls")
    games = commands.add_parser(
        "games", help="Show the current executable matches and event settings"
    )
    history = commands.add_parser("history", help="List recent local sessions and exports")
    history.add_argument("--limit", type=int, default=50)
    history.add_argument(
        "--session", help="Show trigger labels, scores, clip windows and exports for one session"
    )
    models = commands.add_parser("models", help="List locally prepared models")
    models.add_argument("--verify", action="store_true", help="Recompute checkpoint SHA-256")
    health.add_argument(
        "--require-target", action="store_true", help="Fail if CUDA target checks fail"
    )
    provision = commands.add_parser("prepare-model", help="Explicitly allow one model download")
    provision.add_argument("--model", choices=MODELS, default="openclip")
    provision.add_argument(
        "--checkpoint", type=Path, help="Register a local vision .safetensors file"
    )
    provision.add_argument("--sha256", help="Expected digest from a trusted source")
    export = commands.add_parser("export-openvino", help="Convert the cached OpenAI image encoder")
    export.add_argument("directory", type=Path)
    edit = commands.add_parser("render-edl", help="Render a validated edit list to a new MP4")
    edit.add_argument("edl", type=Path)
    edit.add_argument("output", type=Path)
    edit.add_argument("--short-side", type=int)
    edit.add_argument("--style", choices=STYLES)
    edit.add_argument("--codec", choices=CODECS)
    edit.add_argument("--encode-on", choices=DEVICES)
    edit.add_argument("--portrait-fit", choices=PORTRAIT)
    subtitles = commands.add_parser("subtitles", help="Export timed captions to SRT or ASS")
    subtitles.add_argument("edl", type=Path)
    subtitles.add_argument("output", type=Path)
    speech = commands.add_parser("prepare-speech", help="Download and verify Whisper Tiny English")
    transcript = commands.add_parser(
        "transcribe", help="Fill cuts without captions in a new edit list"
    )
    transcript.add_argument("edl", type=Path)
    transcript.add_argument("output", type=Path)
    legion = commands.add_parser("import-legion", help="Import local videoInfo.json events")
    legion.add_argument("metadata", type=Path)
    legion.add_argument("folder", type=Path)
    legion.add_argument("--unit", choices=("ms", "s"), required=True)
    legion.add_argument("--seconds", type=float, default=10)
    reel = commands.add_parser("highlights", help="Rank, deduplicate and sequence local highlights")
    reel.add_argument("source", type=Path)
    reel.add_argument("--engine", choices=("activity", *VISION), default="activity")
    reel.add_argument("--query", default="")
    reel.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    reel.add_argument("--count", type=int, default=5)
    reel.add_argument("--seconds", type=float, default=8)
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
    live.add_argument("--hotkey", action="store_true", help="Ctrl+Alt+F8 marks the current moment")
    for sub in (
        legion,
        reel,
        file,
        live,
        edit,
        speech,
        transcript,
        desktop,
        history,
        models,
        provision,
        export,
        health,
        games,
    ):
        sub.add_argument("--home", type=Path, default=HOME, help="Session and database directory")
    for sub in (file, live):
        sub.add_argument("--vision", choices=["motion", *VISION, "openvino"], default="motion")
        sub.add_argument(
            "--clap", action="store_true", help="Score input sound with cached NaFlex CLAP"
        )
        sub.add_argument(
            "--hud-region",
            type=float,
            nargs=4,
            metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
            help="Normalized HUD rectangle to track for changes",
        )
        sub.add_argument(
            "--hud-template", type=Path, help="Match the HUD rectangle to a local PNG or JPEG"
        )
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


def execute(args, controls=None):
    if args.command == "prepare-speech":
        from .editor.speech import prepare as prepare_speech

        return prepare_speech(args.home)
    if args.command == "transcribe":
        from .editor import save
        from .editor.speech import transcribe
        from .editor.timeline import Timeline
        from .media import local_path

        path = local_path(args.output)
        if path.suffix.lower() != ".json" or path.exists():
            raise ValueError("Choose a new .json edit list for the captions.")
        timeline = Timeline(args.edl)
        clips, count = transcribe(timeline.clips, args.home, controls)
        save(path, timeline.plan | {"clips": clips})
        return {"added": count, "edl": str(path.resolve())}
    if args.command == "subtitles":
        from .editor import load
        from .editor.captions import write_subtitles

        edl = load(args.edl)
        count = write_subtitles(edl["clips"], args.output, edl["aspect_ratio"])
        return {"captions": count, "output": str(args.output.resolve())}
    if args.command == "import-legion":
        from .moments import import_events

        return import_events(
            args.metadata,
            args.folder,
            args.home,
            unit=args.unit,
            seconds=args.seconds,
            controls=controls,
        )
    if args.command == "highlights":
        from .moments import highlights

        return highlights(
            args.source,
            args.home,
            engine=args.engine,
            query=args.query,
            device=args.device,
            count=args.count,
            seconds=args.seconds,
            controls=controls,
        )
    if args.command == "games":
        from .games import GAMES
        from .workbench import Preferences

        settings = Preferences(args.home).data["games"]
        return {
            key: {
                "name": game.name,
                "exe": settings[key]["path"] or game.exe,
                "enabled": settings[key]["enabled"],
                "events": settings[key]["events"],
            }
            for key, game in GAMES.items()
        }
    if args.command == "doctor":
        checks = {"media_check": doctor.media_check()} if args.require_media else {}
        checks.update(doctor.report(args.probe_encoders))
        if args.probe_devices:
            checks["openvino_trials"] = doctor.device_trials(checks["openvino_devices"])
        return checks | {"models": inventory(args.home)}
    if args.command == "models":
        return inventory(args.home, args.verify)
    if args.command == "history":
        with Store(args.home) as store:
            if args.session:
                return store.details(args.session)
            return store.history(args.limit)
    doctor.require_single_runtime()
    if args.command == "prepare-model":
        return prepare(args.home, args.model, args.checkpoint, args.sha256)
    if args.command == "export-openvino":
        export_bundle(OpenCLIP.prepared(args.home, "openclip", "cpu"), args.directory)
        return {"bundle": str(args.directory)}
    if args.command == "render-edl":
        controls = controls or Controls()
        encoders = []
        project = render(
            args.edl,
            args.output,
            args.short_side,
            args.style,
            controls=controls,
            codec=args.codec,
            device=args.encode_on,
            portrait=args.portrait_fit,
            on_encoder=encoders.append,
        )
        result = {
            "project": project,
            "output": str(args.output.resolve()),
            "encoder": encoders[0],
        }
        if failed := controls.metrics.get("fallback_from"):
            result["fallback_from"] = failed
        try:
            with Store(args.home) as store:
                store.exported(project, args.output)
        except (OSError, sqlite3.Error, ValueError):
            result["warning"] = "Export saved, but the library history could not be updated."
        return result

    config = Settings(
        args.pre, args.post, args.sample_fps, args.output_fps, args.ratio, tuple(args.mark_at)
    )
    if args.hud_template and not args.hud_region:
        raise ValueError("A HUD template requires --hud-region")
    hud = Hud(args.hud_region, args.hud_template) if args.hud_region else None
    if args.command == "run-live" and args.clap and args.audio_device is None:
        raise ValueError("Live CLAP requires an explicit --audio-device")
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
            vision = OpenCLIP.prepared(args.home, args.vision, args.device)
        sound = from_record(resolve(args.home, "clap"), args.device) if args.clap else None
        analyzer = Analyzer(vision, audio_hook=sound, hud_hook=hud)
        session = Session(stack.enter_context(Store(args.home)), scorer, config, controls)
        if args.command == "scan-file":
            source = VideoFile(args.source, args.sample_fps, args.audio or args.clap, args.clap)
            if args.clap and not source.audio:
                raise ValueError("CLAP requires a recording with audio")
            result = session.scan(source, analyzer)
        else:
            if controls and controls.stop.is_set():
                raise InterruptedError("Capture cancelled before opening the display")
            backend = DXCam if args.backend == "dxcam" else WindowsCapture
            result = session.live(
                backend(args.fps, args.monitor),
                analyzer,
                args.fps,
                args.encoder,
                args.duration,
                args.width,
                args.audio_device,
                args.hotkey,
            )
        result["vision"] = args.vision
        result["hud"] = bool(hud)
        result["clap"] = args.clap
        if args.vision in VISION:
            result["device"] = args.device
        if isinstance(vision, OpenVINO):
            result.update(device=vision.device, fallbacks=vision.errors)
        return result


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "desktop":
            if args.classic:
                from .desktop import launch
            else:
                from .ui import launch

            launch(args.home)
            return 0
        answer = execute(args)
        print(json.dumps(answer, indent=2))
        if args.command == "doctor":
            if args.require_media and not answer["media_check"]["passed"]:
                print("gcm: " + answer["media_check"]["action"], file=sys.stderr)
                return 1
            return int(args.require_target and not answer["target_ready"])
        return 0
    except (
        RuntimeError,
        ValueError,
        OSError,
        ImportError,
        LookupError,
        TypeError,
        sqlite3.Error,
        subprocess.SubprocessError,
    ) as exc:
        print(f"gcm: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
