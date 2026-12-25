"""Desktop state and game capture shared with headless acceptance tests."""

import copy
import json
import time
from contextlib import ExitStack
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from . import banners
from .buffer.encoder import H264
from .capture.file import VideoFile
from .capture.windows import WindowsCapture
from .games import (
    GAMES,
    Banners,
    EventGate,
    Focus,
    PromptEvents,
    active_window,
    defaults,
    foreground,
    validate_games,
)
from .highlights import COUNTS, LENGTHS, LEVELS, ReplayActivity, Suggestions
from .media import local_path
from .pipeline import Session, Settings
from .storage import Store
from .styles import STYLES
from .vision import Analyzer
from .vision.models import VISION, resolve
from .vision.openclip import OpenCLIP

QUALITY = {
    "720p · 30 fps": (1280, 30),
    "1080p · 30 fps": (1920, 30),
    "1080p · 60 fps": (1920, 60),
    "1440p · 60 fps": (2560, 60),
    "2160p · 30 fps": (3840, 30),
}
DURATIONS = (10, 15, 30, 45, 60, 90, 105, 120)
LIMITS = (5, 15, 30, 60, 90, 120)
DETECTORS = {"On-screen text": "ocr", "OpenCLIP": "openclip", "MobileCLIP2": "mobileclip2"}


WORKSPACE = {
    "theme": ("Midnight", "Graphite", "High contrast"),
    "accent": ("Mint", "Sky", "Orchid", "Amber", "Coral", "Lime"),
    "text_size": (13, 12, 14, 15),
    "density": ("Comfortable", "Compact"),
    "sidebar": ("Labels", "Icons"),
    "startup": ("Capture", "Clip library", "Editor", "Game events", "System"),
    "timeline_view": ("Auto", "Always", "Hidden"),
    "workspace_layout": ("Balanced", "Larger preview", "Wider list"),
    "preview_fps": (30, 15, 24, 60, 0),
    "snap_frames": (True, False),
    "show_thumbs": (True, False),
    "mute_start": (False, True),
    "show_styles": (True, False),
    "show_stats": (False, True),
}


def initial(home):
    return dict(
        **{k: v[0] for k, v in WORKSPACE.items()},
        games=defaults(),
        quality="1080p · 30 fps",
        manual_quality="1080p · 30 fps",
        seconds=30,
        minutes=60,
        auto_moments=True,
        auto_light=True,
        activity_backup=True,
        moment_length=8,
        moment_count=5,
        sensitivity="Balanced",
        capture_encoder="auto",
        screen_source="dxcam",
        style="Auto",
        notify=True,
        minimize_capture=True,
        folder=str(home),
        detector="On-screen text",
        device="cpu",
        monitor=0,
        obs_folder="",
        index_mb=0,
        input_id=None,
        input_label="",
        hotkey=True,
        league_root="",
    )


def validate(values):
    validate_games(values["games"])
    for key, choices in WORKSPACE.items():
        if type(values[key]) is not type(choices[0]) or values[key] not in choices:
            raise ValueError(f"Invalid {key}")
    if not isinstance(values["obs_folder"], str) or (
        values["obs_folder"] and not local_path(values["obs_folder"]).is_absolute()
    ):
        raise ValueError("Use a local OBS recording folder")
    if type(values["index_mb"]) is not int or values["index_mb"] not in (0, 128, 512, 2048):
        raise ValueError("Invalid search cache size")
    if values["league_root"]:
        root = local_path(values["league_root"])
        if not root.is_absolute() or root.suffix.lower() not in (".crt", ".pem"):
            raise ValueError("Choose a local Riot root certificate (.pem or .crt).")
    for key, options in [
        ("quality", QUALITY),
        ("manual_quality", QUALITY),
        ("seconds", DURATIONS),
        ("minutes", LIMITS),
        ("moment_length", LENGTHS),
        ("moment_count", COUNTS),
        ("sensitivity", LEVELS),
        ("capture_encoder", ("auto", *H264)),
        ("screen_source", ("dxcam", "windows")),
        ("style", STYLES),
        ("detector", DETECTORS),
        ("device", ("cpu", "cuda")),
    ]:
        if values[key] not in options:
            raise ValueError(f"Invalid {key}")
    if not local_path(values["folder"]).is_absolute():
        raise ValueError("Use an absolute library folder")
    for key in (
        "hotkey",
        "notify",
        "auto_moments",
        "minimize_capture",
        "auto_light",
        "activity_backup",
    ):
        if type(values[key]) is not bool:
            raise ValueError(f"Check {key}")
    if not isinstance(values["input_label"], str):
        raise ValueError("Invalid audio input label")
    for key in ("monitor", "input_id"):
        value = values[key]
        if key == "input_id" and value is None:
            continue
        if type(value) is not int or not 0 <= value <= 9999:
            raise ValueError("Invalid input or monitor")
    return values


class Preferences:
    def __init__(self, home):
        self.home = local_path(home).resolve()
        self.home.mkdir(parents=True, exist_ok=True)
        self.path = self.home / "preferences.json"
        self.data = initial(self.home)
        self.warning = ""
        if self.path.is_file():
            try:
                saved = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(saved, dict) and isinstance(saved.get("games"), dict):
                    saved["games"] = {
                        k: v
                        | saved["games"].get(k, {})
                        | {"cues": v["cues"] | saved["games"].get(k, {}).get("cues", {})}
                        for k, v in defaults().items()
                    }
                self.data = validate(self.data | saved)
                if self.data["input_id"] is not None and not self.data["input_label"]:
                    self.data["input_id"] = None
                    self.warning = "Audio off. Use Settings → Find inputs to confirm the device after updating."
            except (ValueError, TypeError, KeyError, AttributeError, OSError):
                self.warning = "Settings could not be read. Defaults are active until you save."

    def save(self, changes):
        candidate = validate(copy.deepcopy(self.data | changes))
        with NamedTemporaryFile("w", encoding="utf-8", dir=self.home, delete=False) as tmp:
            json.dump(candidate, tmp, indent=2)
        Path(tmp.name).replace(self.path)
        self.data = candidate


def detector(home, values, key):
    game, settings = GAMES[key], values["games"][key]
    model = DETECTORS[values["detector"]]
    if model == "ocr":
        return Banners(settings, banners.read)
    path = resolve(home, model)["path"]
    return PromptEvents(
        game,
        settings,
        lambda prompts: OpenCLIP(
            values["device"], *VISION[model], checkpoint=path, prompts=prompts
        ),
    )


def auto_quality(values):
    return "720p · 30 fps" if values["auto_light"] else values["quality"]


class LiveVisual:
    """Keep slow model startup and recognition off the capture thread."""

    def __init__(self, load, light, unavailable, metrics=None):
        self.load, self.light, self.unavailable = load, light, unavailable
        self.metrics = metrics or (lambda: {})
        self.last_frames = self.last_time = self.slow_until = 0
        self.delay = 0.48
        self.last_ram_check = -10.0
        self.model = None
        self.next_read = 0
        self.last = (0.0, "no match")

    def pace(self, elapsed, now):
        # Inspect capture progress on the analysis thread. No system checks
        # in the graphics callback, and no throttling of marks or score polls.
        metrics = self.metrics()
        seconds = metrics.get("captured_seconds", 0)
        repeated = metrics.get("repeated_frames", 0)
        span = seconds - self.last_time
        if span >= 1:
            if (repeated - self.last_frames) / span >= 3:
                self.slow_until = now + 5
            self.last_frames, self.last_time = repeated, seconds
        if now - self.last_ram_check >= 5:
            self.last_ram_check = now
            try:
                import psutil

                if psutil.virtual_memory().available < 1024**3:
                    self.slow_until = now + 5
            except (OSError, ImportError):
                pass
        # Keep expensive inferences below roughly one quarter of wall time.
        target = min(2.0, max(1.5 if now < self.slow_until else 0.48, elapsed * 3))
        self.delay = max(self.delay - 0.25, target)
        self.next_read = now + self.delay

    def score(self, rgb):
        if self.load is None or time.monotonic() < self.next_read:
            return self.last
        try:
            if self.model is None:
                self.model = self.load()
            started = time.monotonic()
            self.last = self.model.score(rgb)
            if self.light:
                now = time.monotonic()
                self.pace(now - started, now)
        except Exception as exc:
            # A failed optional detector must not discard pending plays.
            self.model = self.load = None
            self.last = (0.0, "no match")
            self.unavailable(type(exc).__name__)
        return self.last


def game_session(store, controls, values, key, marks=(), *, live=False):
    seconds = values["seconds"]
    fps = QUALITY[auto_quality(values) if live else values["quality"]][1]
    config = Settings(seconds * 0.7, seconds * 0.3, 3, fps, "16:9", tuple(marks))
    profile = values["games"][key]
    gate = EventGate(profile["events"], cooldown=profile["cooldown"])
    return Session(store, gate, config, controls, keep_events=True)


def scan_game(home, values, key, path, controls, marks=()):
    analyzer = Analyzer(detector(home, values, key))
    with Store(values["folder"]) as store:
        session = game_session(store, controls, values, key, marks)
        return session.scan(VideoFile(path, session.config.sample_fps), analyzer)


def check_window(settings, controls, monitor=foreground):
    """Let players check the launcher and game mapping without opening a recorder."""
    if not any(item["enabled"] for item in settings.values()):
        return "Check at least one game before testing."
    focus = Focus(settings)
    for _ in range(43):
        if controls.stop.wait(0.35):
            return "Window check cancelled."
        key = focus.update(monitor())
        if key:
            return f"{GAMES[key].name} matched. No video or audio was recorded."
    return "No match. Check the game is enabled and choose its actual .exe in Customize."


def watch(
    home, values, controls, report, monitor=foreground, active=active_window, backend=WindowsCapture
):
    """Opt-in watch for this process lifetime only. Never substitute a monitor."""
    settings = values["games"]
    if not any(item["enabled"] for item in settings.values()):
        raise ValueError("Enable a game in Game events first.")
    focus = Focus(settings)
    width, fps = QUALITY[auto_quality(values)]
    try:
        report("waiting", None)
        while not controls.stop.wait(0.35):
            target = monitor()
            key = focus.update(target)
            if not key:
                continue
            controls.mark.clear()
            identity = (target.handle, target.pid)
            controls.guard = lambda identity=identity: active() == identity
            report("loading", GAMES[key].name)
            controls.metrics = {}
            visual = LiveVisual(
                lambda game=key: detector(home, values, game),
                values["auto_light"],
                lambda error: report("detector_error", error),
                lambda: controls.metrics,
            )
            vision = visual
            if key == "league" and values["league_root"]:
                from .league import LeagueEvents, LiveClient

                try:
                    client = LiveClient(values["league_root"])
                except (OSError, ValueError):
                    report("scores", "Certificate unavailable")
                else:
                    vision = LeagueEvents(
                        client,
                        vision,
                        settings[key]["events"],
                        lambda mode: report("scores", mode),
                        tag_scores=True,
                    )
            if controls.stop.is_set():
                break
            if not controls.guard() or monitor() != target:
                focus.update(None)
                report("waiting", None)
                continue
            source = backend(fps, window=target.handle, guard=controls.guard)
            source.title = GAMES[key].name
            report("recording", source.title)
            result = None
            with Store(values["folder"]) as store, ExitStack() as feeds:
                if settings[key].get("gsi"):
                    from .capture.gsi import listen
                    from .league import LeagueEvents

                    try:
                        feed = feeds.enter_context(listen(key, settings[key]["gsi"]))
                    except (OSError, ValueError):
                        report("scores", "Score port unavailable")
                    else:
                        vision = LeagueEvents(
                            feed,
                            vision,
                            settings[key]["events"],
                            lambda mode: report("scores", mode),
                            tag_scores=True,
                            retry=1,
                        )
                session = game_session(store, controls, values, key, live=True)
                try:
                    result = session.live(
                        source,
                        Analyzer(vision),
                        fps=fps,
                        encoder=values["capture_encoder"],
                        max_width=width,
                        audio_device=values["input_id"],
                        audio_label=values["input_label"],
                        hotkey=values["hotkey"],
                        replay=True,
                        low_impact=values["auto_light"],
                        visual_delay=(lambda visual=visual: visual.delay)
                        if values["auto_light"]
                        else None,
                        suggestions=Suggestions(values["sensitivity"], values["seconds"])
                        if values["activity_backup"]
                        else None,
                    )
                except InterruptedError:
                    if not controls.stop.is_set():
                        raise
                except RuntimeError as exc:
                    if str(exc) != "No frames captured" or controls.guard():
                        raise
            controls.guard = None
            if result is not None:
                report("saved", result)
                if result.get("overloaded"):
                    # Back off instead of repeatedly starting a saturated encoder.
                    report("paused", "Encoder lag · Retry in 15 seconds")
                    controls.stop.wait(15)
            del vision
            focus.update(None)
            if not controls.stop.is_set():
                report("waiting", None)
    finally:
        controls.guard = None
    return "Automatic highlights off"


def session_review(folder, sessions):
    """Link consecutive focus intervals without re-encoding or duplicating media."""
    from .editor import save
    from .editor.timeline import Timeline

    saved = [s for s in sessions if s.get("events") and s.get("edl")]
    if len(saved) < 2:
        return saved[0] if saved else None
    plan = Timeline(saved[0]["edl"]).plan
    for session in saved[1:]:
        plan["clips"].extend(Timeline(session["edl"]).clips)
    directory = local_path(folder) / "drafts"
    directory.mkdir(exist_ok=True, parents=True)
    project = uuid4().hex
    draft = directory / f"{project}.edl.json"
    save(draft, plan | {"project": project})
    return {"events": len(plan["clips"]), "edl": str(draft), "sessions": len(saved)}


def replay_session(home, values, controls, source, mode="manual", prompt=""):
    """Whole-monitor, explicit replay with optional local automatic saves."""
    from .fusion import Scorer
    from .vision import PROMPTS

    width, fps = QUALITY[values["quality"]]
    seconds = values["seconds"]
    analyzer = None
    gate = Scorer(cooldown=seconds * 3)
    if mode == "motion":
        analyzer = ReplayActivity(values["sensitivity"])
        gate = Scorer(
            threshold=LEVELS[values["sensitivity"]],
            hysteresis=0.08,
            window=0.2,
            cooldown=seconds * 3,
        )
    elif mode in VISION:
        path = resolve(home, mode)["path"]
        prompts = (prompt.strip()[:180], *PROMPTS[-2:]) if prompt.strip() else PROMPTS
        analyzer = Analyzer(
            OpenCLIP(values["device"], *VISION[mode], checkpoint=path, prompts=prompts)
        )
    elif mode != "manual":
        raise ValueError("Select a replay mode")
    # Restrict automatic capture to at most one clip per three windows.
    # Hotkey saves bypass that budget and never require model inference.
    post = seconds * 0.3 if analyzer else 1 / fps
    config = Settings(seconds - post, post, 3, fps)
    if controls.stop.is_set():
        raise InterruptedError("Replay cancelled")
    with Store(values["folder"]) as store:
        session = Session(store, gate, config, controls, keep_events=True)
        return session.live(
            source,
            analyzer,
            fps=fps,
            encoder=values["capture_encoder"],
            max_width=width,
            audio_device=values["input_id"],
            audio_label=values["input_label"],
            hotkey=values["hotkey"],
            replay=True,
        )
