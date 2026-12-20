"""Editable event presets. Only an exact foreground executable may arm a window."""

import re
import sys
from dataclasses import dataclass
from pathlib import PureWindowsPath

from .fusion import Decision


@dataclass(frozen=True)
class Game:
    name: str
    exe: str
    cues: dict
    color: str


# English starter vocabulary. Players can replace these with exact local HUD text.
GAMES = {
    "league": Game(
        "League of Legends",
        "League of Legends.exe",
        {
            "Elimination": "you have slain|double kill|triple kill|quadra kill|pentakill",
            "Assist": "assist|assisted",
            "Failure": "you have been slain|defeat",
            "Victory": "victory",
        },
        "#45d8c2",
    ),
    "dota": Game(
        "Dota 2",
        "dota2.exe",
        {
            "Elimination": "you killed|double kill|triple kill|ultra kill|rampage",
            "Assist": "assisted|assist",
            "Failure": "you have been killed|defeat",
        },
        "#ff9370",
    ),
    "pubg": Game(
        "PUBG: Battlegrounds",
        "TslGame.exe",
        {
            "Elimination": "you killed|you eliminated",
            "KO": "you knocked out|you knocked down",
            "Failure": "you were killed|you died|better luck next time",
            "Victory": "winner winner chicken dinner",
        },
        "#ffbe61",
    ),
    "tanks": Game(
        "World of Tanks",
        "WorldOfTanks.exe",
        {
            "Destruction": "enemy vehicle destroyed|destroyed by you",
            "Failure": "defeat|your vehicle was destroyed",
            "Victory": "victory",
        },
        "#accd89",
    ),
    "cs2": Game(
        "Counter-Strike 2",
        "cs2.exe",
        {
            "Elimination": "award for neutralizing|you killed|you eliminated",
            "Assist": "kill assist|assisted",
            "Failure": "defeat|you were killed|round lost",
            "Victory": "victory|round won|match won",
        },
        "#89b6ff",
    ),
    "fortnite": Game(
        "Fortnite",
        "FortniteClient-Win64-Shipping.exe",
        {
            "Elimination": "eliminated|double elimination",
            "KO": "knocked down",
            "Victory": "victory royale",
        },
        "#bd9cfc",
    ),
    # Require the player to select the actual game rather than a launcher.
    "valorant": Game(
        "VALORANT",
        "",
        {
            "Clutch": "clutch",
            "Ace": "ace",
            "Spike": "spike defused|spike planted",
            "Victory": "victory",
        },
        "#fc7989",
    ),
    "apex": Game(
        "Apex Legends",
        "",
        {
            "Elimination": "eliminated|squad eliminated",
            "KO": "knocked down",
            "Victory": "you are the champion|you are the champions",
        },
        "#ff996e",
    ),
    "poe2": Game(
        "Path of Exile 2",
        "",
        {
            "Boss": "boss defeated|boss slain",
            "Failure": "you have died",
            "Level up": "level up|you have reached level",
        },
        "#e9a880",
    ),
    "kcd2": Game(
        "Kingdom Come: Deliverance II",
        "",
        {
            "Quest": "quest completed|objective completed",
            "Failure": "you have died",
            "Victory": "victory|tournament won",
        },
        "#e5cb85",
    ),
}


ZONES = {"Default": (0, 1), "Upper": (0, 0.5), "Center": (0.25, 0.8), "Lower": (0.5, 1)}
COOLDOWNS = (1, 3, 5, 8, 12)


def defaults():
    return {
        key: {
            "enabled": key == "league",
            "path": "",
            "events": list(game.cues),
            "cues": game.cues.copy(),
            "zone": "Default",
            "cooldown": 5,
            "confirm": False,
        }
        for key, game in GAMES.items()
    }


def validate_games(data):
    for key, game in GAMES.items():
        item = data[key]
        if item.get("gsi") is not None:
            from .capture.gsi import validate

            validate(key, item["gsi"])
        if (
            item.get("zone") not in ZONES
            or type(item.get("cooldown")) is not int
            or item["cooldown"] not in COOLDOWNS
            or not isinstance(item.get("confirm"), bool)
        ):
            raise ValueError(f"Check detection settings for {game.name}")
        events = item["events"]
        if (
            not isinstance(item["enabled"], bool)
            or not isinstance(events, list)
            or not set(events) <= game.cues.keys()
        ):
            raise ValueError(f"Invalid events for {game.name}")
        if item["enabled"] and not events:
            raise ValueError(f"Select at least one event for {game.name}")
        path = item["path"]
        if not isinstance(path, str):
            raise ValueError("Use a local game path")
        if path:
            resolved = PureWindowsPath(path)
            if (
                not resolved.is_absolute()
                or len(resolved.drive) != 2
                or resolved.suffix.lower() != ".exe"
            ):
                raise ValueError("Select a local .exe file")
        if item["enabled"] and not (path or game.exe):
            raise ValueError(f"Select the game executable for {game.name}")
        for label in game.cues:
            cue = item["cues"][label]
            if not isinstance(cue, str) or len(cue) > 320 or not words(cue):
                raise ValueError(f"Check the {game.name} {label} text cues")


@dataclass(frozen=True)
class Window:
    handle: int
    pid: int
    path: str


def identify(window, settings):
    if not window or not window.handle or not window.pid or not window.path:
        return None
    target = PureWindowsPath(window.path)
    matches = []
    for key, game in GAMES.items():
        config = settings[key]
        if not config["enabled"] or not config["events"]:
            continue
        if config["path"]:
            match = target == PureWindowsPath(config["path"])
        else:
            match = game.exe and target.name.casefold() == game.exe.casefold()
        if match:
            matches.append(key)
    return matches[0] if len(matches) == 1 else None


def active_window():
    if sys.platform != "win32":
        raise OSError("Automatic game windows require Windows 11")
    import ctypes
    from ctypes import wintypes

    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    hwnd = user.GetForegroundWindow()
    pid = wintypes.DWORD()
    if hwnd and user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) and pid.value:
        return hwnd, pid.value
    return None


def foreground():
    import psutil

    active = active_window()
    if active:
        try:
            return Window(*active, psutil.Process(active[1]).exe())
        except (psutil.Error, OSError):
            pass
    return None


class Focus:
    """Require three consecutive observations of the same handle, process and path."""

    def __init__(self, settings):
        validate_games(settings)
        self.settings = settings
        self.last = None
        self.count = 0

    def update(self, window):
        key = identify(window, self.settings)
        if not key or self.last != window:
            self.count = 0
        self.last = window
        if key:
            self.count += 1
            if self.count >= 3:
                return key
        return None


def words(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


class Banners:
    """Match whole phrases in one line. Never persist OCR output, usernames or chat."""

    def __init__(self, config, read):
        self.read = read
        self.zone = config.get("zone", "Default")
        self.confirm = config.get("confirm", False)
        self.previous = None
        self.patterns = sorted(
            (
                (words(phrase), label)
                for label, phrases in config["cues"].items()
                for phrase in phrases.split("|")
                if words(phrase)
            ),
            key=lambda p: len(p[0]),
            reverse=True,
        )
        self.enabled = set(config["events"])

    def score(self, rgb):
        if self.zone != "Default":
            top, bottom = ZONES[self.zone]
            rgb = rgb[int(len(rgb) * top) : int(len(rgb) * bottom)]
        lines = [" " + words(line) + " " for line in self.read(rgb).splitlines()]
        for phrase, label in self.patterns:
            if label not in self.enabled:
                continue
            if any(
                f" {phrase} " in line
                and not (
                    phrase in {"eliminated", "knocked down"}
                    and re.search(
                        rf" (?:you (?:were|got|have been|are) {phrase}|{phrase} by) ", line
                    )
                )
                for line in lines
            ):
                last, self.previous = self.previous, label
                if self.confirm and last != label:
                    return 0.0, "no match"
                return 1.0, label
        self.previous = None
        return 0.0, "no match"


class PromptEvents:
    def __init__(self, game, config, loader):
        self.enabled = set(config["events"])
        prompts = {
            f"{game.name} gameplay HUD showing {event.lower()}": event for event in game.cues
        }
        self.labels = prompts
        self.model = loader(
            [*prompts, f"{game.name} ordinary gameplay", f"{game.name} menu or loading screen"]
        )

    def score(self, rgb):
        score, prompt = self.model.score(rgb)
        label = self.labels.get(prompt)
        if label not in self.enabled:
            return 0.0, "no match"
        return score, label


class EventGate:
    """A new visible banner can trigger once per appearance and cooldown per label."""

    def __init__(self, events, threshold=0.7, cooldown=5):
        self.enabled = set(events)
        self.threshold, self.cooldown = threshold, cooldown
        self.last = {}
        self.visible = None

    def update(self, sample, label):
        # A verified counter increase represents a new play even during a
        # multikill. Banner cooldowns apply only to persistent visual cues.
        if label.startswith("Score · ") and label.removeprefix("Score · ") in self.enabled:
            return Decision(sample.vision, sample.vision == 1.0)
        valid = sample.vision >= self.threshold and label in self.enabled
        fire = (
            valid
            and self.visible != label
            and sample.time - self.last.get(label, -1e10) >= self.cooldown
        )
        self.visible = label if valid else None
        if fire:
            self.last[label] = sample.time
        return Decision(sample.vision, fire)
