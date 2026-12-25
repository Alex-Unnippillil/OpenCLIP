"""Game Clip Master. The UI thread only owns widgets and lightweight preferences."""

import copy
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Empty, SimpleQueue
from time import perf_counter

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QBoxLayout,
    QDialog,
    QFileDialog,
    QFrame,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QStackedWidget,
    QWidget,
)

from .. import cli
from ..capture.audio import check_input, input_devices
from ..capture.windows import DXCam, WindowsCapture
from ..controls import Controls
from ..games import GAMES
from ..highlights import COUNTS, LENGTHS, LEVELS, scan
from ..processes import start_tool
from ..recording import add_media, record
from ..storage import Store
from ..styles import STYLES
from ..workbench import (
    DETECTORS,
    DURATIONS,
    LIMITS,
    QUALITY,
    Preferences,
    auto_quality,
    check_window,
    replay_session,
    scan_game,
    session_review,
    watch,
)
from .appearance import COLORS, Customize, apply_workspace
from .art import MINT, Hero, StyleTile, icon
from .background import CAPTURES, CaptureTray
from .diagnostics import DebugPanel, Diagnostics
from .imports import VIDEOS, choose_recordings, dropped_videos
from .library import Library
from .obs import ObsPanel
from .widgets import box, button, check, choice, glyph, page, panel, row, text

PAGES = {
    "Capture": "Save the play or record the full session.",
    "Game events": "Choose the games to watch and the events to keep.",
    "Clip library": "Browse local clips and recordings. Original files stay in place.",
    "Editor": "Trim, arrange and export a new video without changing the original.",
    "Settings": "Choose your local devices and highlight detector.",
    "System": "Check your hardware, media tools and optional models.",
}


SCREEN_SOURCES = {"dxcam": "DXCam", "windows": "Windows Capture"}


def screen_source(values, fps):
    backend = WindowsCapture if values["screen_source"] == "windows" else DXCam
    return backend(fps, values["monitor"])


def clock(seconds):
    seconds = int(seconds)
    return f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}"


class Window(QMainWindow):
    version = "0.13.1a1"

    def __init__(self, home, *, safe=False):
        super().__init__()
        self.setAcceptDrops(True)
        self.pref = Preferences(home)
        if safe:
            self.pref.data.update(
                screen_source="windows",
                capture_encoder="libx264",
                manual_quality="720p · 30 fps",
                quality="720p · 30 fps",
                preview_fps=15,
                show_thumbs=False,
                startup="Capture",
                input_id=None,
                input_label="",
                device="cpu",
            )
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gcm")
        self.task = None
        self.messages = SimpleQueue()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.busy = ""
        self.locked = []
        self.setWindowTitle("Game Clip Master")
        self.setWindowIcon(icon("brand", size=40))
        self.setMinimumSize(984, 630)
        self.resize(1230, 776)
        self.setFont(QFont("Segoe UI" if sys.platform == "win32" else "DejaVu Sans"))
        self.accent = COLORS[self.values["accent"]]
        self.diagnostics = Diagnostics(self)
        self.debug_panel = None
        self.stats_timer = QTimer(self, interval=1000)
        self.stats_timer.timeout.connect(self.show_stats)
        self.debug_shortcut = QShortcut(QKeySequence("Ctrl+Shift+D"), self)
        self.debug_shortcut.activated.connect(self.debug)
        self.pending_review = None
        self.tray = CaptureTray(self)
        root = QWidget()
        self.setCentralWidget(root)
        full = box(root, horizontal=True, gap=0)
        self.strip = strip = QFrame()
        strip.setObjectName("rail")
        strip.setFixedWidth(202)
        full.addWidget(strip)
        rail = box(strip, pad=16, gap=6)
        rail.setContentsMargins(15, 25, 15, 18)
        logo = row(rail, 9)
        glyph(logo, "brand", size=29)
        self.rail_labels = [text(logo, "Clip Master", "headline")]
        logo.addStretch()
        rail.addSpacing(25)
        self.rail_labels.append(text(rail, "   WORKSPACE", "section"))
        rail.addSpacing(4)
        self.nav = {}
        for name in PAGES:
            if name == "Settings":
                rail.addStretch()
            b = button(rail, "  " + name, lambda n=name: self.show_page(n), "nav", name)
            b.setIconSize(QSize(20, 20))
            b.setCheckable(True)
            self.nav[name] = b
        rail.addSpacing(10)
        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFixedHeight(1)
        rail.addWidget(divider)
        rail.addSpacing(8)
        bar = row(rail)
        bar.addSpacing(4)
        glyph(bar, "shield", size=16)
        self.rail_labels.append(text(bar, "Local media", "small"))
        bar.addStretch()
        self.rail_labels.append(text(bar, "v" + self.version, "small"))
        right = box(gap=19)
        right.setContentsMargins(28, 24, 21, 15)
        full.addLayout(right, 1)
        top = row(right)
        captions = box(gap=4)
        top.addLayout(captions, 1)
        self.heading = text(captions, "Capture", "display")
        self.subtitle = text(captions, PAGES["Capture"], "sub", True)
        self.customize_button = button(top, "Customize", self.customize, "compact", "Settings")
        self.customize_button.setToolTip("Change appearance, layout, timeline and playback")
        self.locked.append(self.customize_button)
        self.import_button = button(top, " Import video", self.import_file, "", "import")
        self.import_button.setShortcut(QKeySequence("Ctrl+I"))
        self.import_button.setToolTip(
            "Choose one or more videos, or a single Legion events file (Ctrl+I)"
        )
        self.locked.append(self.import_button)
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        self.task_progress = QProgressBar()
        self.task_progress.setTextVisible(False)
        self.task_progress.setFixedHeight(7)
        self.task_progress.hide()
        right.addWidget(self.task_progress)
        self.stats = text(right, "", "small", True)
        footer = row(right)
        glyph(footer, "dot", size=16)
        self.status = text(footer, self.pref.warning or "Ready to capture", "sub", True)
        self.status.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByKeyboard
            | Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.status.setAccessibleDescription("Latest task status. Use Ctrl+C to copy.")
        self.status_shortcut = QShortcut(QKeySequence("F6"), self)
        self.status_shortcut.activated.connect(self.status.setFocus)
        footer.setStretchFactor(self.status, 1)
        self.play_export = button(
            footer,
            "Play export",
            lambda: self.library.open_media({"path": self.library.last_export}),
            "compact",
            "play",
        )
        self.locate_export = button(
            footer,
            "Show folder",
            lambda: self.library.open_folder(Path(self.library.last_export).parent),
            "compact",
            "folder",
        )
        self.play_export.hide()
        self.locate_export.hide()
        self.save_replay = button(footer, "Save moment", self.mark_replay, "primary")
        self.save_replay.hide()
        self.finish_button = button(footer, "Stop", self.stop, "record")
        self.finish_button.hide()
        self.views = {}
        self.library = Library(self)
        for name, builder in zip(
            PAGES,
            [
                self.capture_page,
                self.events_page,
                self.library.build,
                self.library.editor,
                self.settings_page,
                self.system_page,
            ],
            strict=True,
        ):
            scroll, layout = page()
            self.stack.addWidget(scroll)
            self.views[name] = scroll
            builder(layout)
            if name != "Editor":
                layout.addStretch()
        apply_workspace(self, initialize=True)
        self.show_page(self.values["startup"])
        if not self.pref.warning and self.values["startup"] != "Capture":
            self.status.setText("Ready")
        self.describe()

    def customize(self):
        Customize(self).exec()

    def show_stats(self):
        data = self.diagnostics.snapshot()
        metrics = [data["task"]]
        if "app_cpu_percent" in data:
            metrics.append(f"App CPU {data['app_cpu_percent']}%")
        if "app_ram_mib" in data:
            metrics.append(f"{data['app_ram_mib']} MiB")
        if "encoder" in data:
            metrics.append(data["encoder"])
            if failed := data.get("fallback_from"):
                metrics.append(f"CPU retry after {failed}")
            for key, label in (
                ("repeated_frames", "repeated frames"),
                ("skipped_samples", "skipped samples"),
                ("audio_warnings", "audio warnings"),
            ):
                if key in data:
                    metrics.append(f"{data[key]} {label}")
        else:
            metrics.extend(
                [
                    f"{data['cache_hits']} preview hits",
                    f"{data['preview_pending']} pending",
                    f"{data['preview_frames_limited']} preview frames limited",
                ]
            )
        self.stats.setText("     ·     ".join(metrics))

    def debug(self):
        if self.debug_panel is None:
            self.debug_panel = DebugPanel(self)
        self.debug_panel.refresh()
        self.debug_panel.show()
        self.debug_panel.raise_()
        self.debug_panel.activateWindow()

    @property
    def values(self):
        return self.pref.data

    def show_page(self, name):
        if name != "Editor":
            self.library.transport.pause()
        else:
            self.library.reload_thumbs.start()
        self.play_export.hide()
        self.locate_export.hide()
        self.heading.setText(name)
        if name == "Editor":
            self.library.fit_editor(self.stack.width() - 28)
        self.subtitle.setText(PAGES[name])
        for key, b in self.nav.items():
            b.setChecked(key == name)
            b.setIcon(icon(key, self.accent if key == name else "#9eacc4"))
        self.stack.setCurrentWidget(self.views[name])
        if name == "Clip library":
            self.library.refresh()

    def update_pref(self, key, value, **related):
        try:
            self.pref.save({key: value, **related})
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))
            return False
        if key in {"manual_quality", "screen_source", "monitor", "capture_encoder"}:
            self.capture_result.setText(
                "Recording settings changed. Test the new setup before recording."
            )
        self.describe()
        return True

    def describe(self):
        games = [
            GAMES[k].name for k, v in self.values["games"].items() if v["enabled"] and v["events"]
        ]
        self.target = games[0] if len(games) == 1 else f"{len(games)} enabled games"
        self.game_target.setText(self.target if games else "Select a game in Game events")
        self.score_button.setVisible(self.values["games"]["league"]["enabled"])
        self.score_button.setText(
            "Disable League scores" if self.values["league_root"] else "Enable League scores"
        )
        self.score_button.setToolTip(
            "Stop reading the local scoreboard. Keep visual detection."
            if self.values["league_root"]
            else "Download Riot’s public certificate once. Read your score locally during League matches. No login."
        )
        self.quality_label.setText(
            "Replay quality" if self.values["auto_light"] else "Auto + replay"
        )
        self.quality_combo.setAccessibleName(self.quality_label.text())
        self.game_target.setToolTip(", ".join(games))
        if not self.busy:
            self.state.setText("READY")
            self.capture_title.setText("Capture highlights")
            self.summary.setText(
                f"{self.target}    ·    {auto_quality(self.values)}    ·    {self.values['seconds']} sec clips"
                if games
                else "Choose a game in Game events to start auto capture."
            )
        audio = self.values["input_id"]
        self.device_line.setText(
            f"{SCREEN_SOURCES[self.values['screen_source']]}    ·    Monitor {self.values['monitor']}    ·    "
            + ("Audio off" if audio is None else f"Input {audio} · {self.values['input_label']}")
        )
        shortcut = self.values["hotkey"] and self.values["auto_moments"]
        self.mark_hint.setText("Ctrl+Alt+F8 to mark" if shortcut else "Shortcut off")
        name = Path(self.values["folder"]).name or self.values["folder"]
        self.folder.setText(name if len(name) <= 18 else name[:16] + "…")
        self.folder.setToolTip(self.values["folder"])
        if hasattr(self, "setup_command"):
            self.setup_command.setText(
                r".\tools\Enable-SearchAI.ps1 -Device " + self.values["device"]
            )

    def play_style(self, name):
        if self.update_pref("style", name):
            for key, tile in self.tiles.items():
                tile.setChecked(key == name)
            self.library.sync_style(name)

    def option(self, layout, label, key, choices):
        bar = row(layout)
        title = text(bar, label, "sub")
        if key == "quality":
            self.quality_label = title
        bar.addStretch()
        name = {"quality": "Replay quality", "manual_quality": "Manual recording quality"}.get(
            key, label
        )
        combo = choice(
            bar, choices, self.values[key], lambda value: self.update_pref(key, value), name=name
        )
        title.setBuddy(combo)
        if key == "quality":
            self.quality_combo = combo
        combo.setFixedWidth(166)
        self.locked.append(combo)
        return combo

    def capture_page(self, layout):
        self.hero = hero = Hero()
        layout.setSpacing(10)
        layout.addWidget(hero)
        hero.setMinimumHeight(155)
        left = box(hero, pad=16, gap=6)
        bar = row(left, 9)
        glyph(bar, "dot", MINT, 16)
        self.state = text(bar, "READY", "mint")
        self.elapsed = text(bar, "00:00:00", "timecode")
        self.elapsed.hide()
        bar.addStretch()
        self.pc_button = button(bar, "Check this PC", self.check_pc, "compact", "System")
        self.resume_button = button(bar, "Resume draft", self.library.resume, "compact")
        self.resume_button.setToolTip("Open the most recent usable autosave from this library")
        self.locked.append(self.resume_button)
        self.pc_button.setToolTip(
            "Test MP4, encoders and available OpenVINO devices without recording"
        )
        self.locked.append(self.pc_button)
        self.stash_button = button(bar, "Run in background", self.tray.stash, "compact", "tray")
        self.stash_button.hide()
        self.capture_title = text(left, "Capture highlights", "hero")
        self.summary = text(left, "", "sub", True)
        self.capture_actions = bar = row(left, 9)
        self.arm = button(bar, " Enable auto capture", self.toggle_auto, "primary", "bolt")
        self.arm.setToolTip(
            "Save highlights from enabled games only while the game window is focused"
        )
        self.replay = button(bar, " Instant replay", self.start_replay, "", "replay")
        self.replay.setToolTip(
            "Keep only marked moments, activity or prompt matches from the selected monitor"
        )
        self.record = button(bar, " Record", self.toggle_manual, "record", "dot")
        self.record.setToolTip("Record the selected monitor until you stop or reach the time limit")
        bar.addStretch()
        self.obs = ObsPanel(self, layout)
        self.local_panels = QWidget()
        layout.addWidget(self.local_panels)
        local = box(self.local_panels, gap=7)
        self.capture_assist = assist = row(local, 14)
        switches = row(assist, 14)
        bar = row(local, 8)
        self.minimize_capture = check(
            bar,
            "Minimize on start",
            self.values["minimize_capture"],
            lambda v: self.update_pref("minimize_capture", v),
        )
        self.minimize_capture.setToolTip(
            "Send capture to the system tray, or minimize to the taskbar when no tray is available"
        )
        bar.addStretch()
        self.obs_button = button(bar, " OBS Replay", lambda: self.obs.setup(), "compact", "play")
        self.obs_button.setToolTip("Use the native OBS Studio encoder and audio tracks")
        self.demo_button = button(bar, "Try demo", self.demo, "compact")
        self.demo_button.setToolTip("Create a 12-second sample with audio without recording.")
        self.locked.extend([self.obs_button, self.replay, self.demo_button, self.minimize_capture])
        self.light_mode = check(
            switches,
            "Game first · 720p30",
            self.values["auto_light"],
            lambda v: self.update_pref("auto_light", v),
        )
        self.light_mode.setToolTip(
            "Limit auto capture to 720p at 30 fps and reduce encoder and detection work. Turn off to use replay quality."
        )
        self.suggestions = check(
            switches,
            "Suggest action clips",
            self.values["activity_backup"],
            lambda v: self.update_pref("activity_backup", v),
        )
        self.suggestions.setToolTip(
            "Keep a strong motion or sound peak even without a game event. Adjust sensitivity in Settings."
        )
        switches.addStretch()
        self.score_button = button(assist, "Enable League scores", self.toggle_scores, "compact")
        self.locked.extend([self.light_mode, self.suggestions, self.score_button])
        self.capture_columns = group = row(local, 14)
        auto = panel(group, pad=12, gap=6)
        head = row(auto)
        glyph(head, "Game events", self.accent)
        text(head, "Auto highlights", "headline")
        head.addStretch()
        self.events_link = button(
            head, "Game events", lambda: self.show_page("Game events"), "ghost"
        )
        self.game_target = text(auto, "", "sub", True)
        self.option(auto, "Quality", "quality", QUALITY.keys())
        self.option(auto, "Clip length", "seconds", {s: f"{s} seconds" for s in DURATIONS})
        self.locked.append(
            check(
                auto,
                "Notify when clips are ready",
                self.values["notify"],
                lambda v: self.update_pref("notify", v),
            )
        )
        bar = row(auto, 5)
        glyph(bar, "folder", "#aab7cf", 17)
        self.folder = text(bar, "", "small")
        self.folder.setMaximumWidth(165)
        bar.addStretch()
        self.locked.append(button(bar, "Change", self.change_folder, "ghost"))
        manual = panel(group, pad=12, gap=6)
        head = row(manual)
        glyph(head, "recording", "#ff8096")
        text(head, "Full recording", "headline")
        head.addStretch()
        self.locked.append(button(head, "Devices", lambda: self.show_page("Settings"), "ghost"))
        self.device_line = text(manual, "", "sub", True)
        self.option(manual, "Quality", "manual_quality", QUALITY.keys())
        self.option(manual, "Time limit", "minutes", {m: f"{m} minutes" for m in LIMITS})
        self.auto_moments = check(
            manual,
            "Select highlights when I stop",
            self.values["auto_moments"],
            lambda v: self.update_pref("auto_moments", v),
        )
        self.auto_moments.setToolTip(
            "Keep the full video and open an editable selection of action, audio bursts and marks. Tune in Settings."
        )
        self.locked.append(self.auto_moments)
        bar = row(manual, 6)
        self.mark_hint = text(bar, "", "small")
        bar.addStretch()
        self.locked.append(button(bar, "Test capture", self.test_capture, "ghost"))
        group.setStretch(0, 1)
        group.setStretch(1, 1)
        styles = panel(layout, pad=12, gap=7)
        self.style_panel = styles.parentWidget()
        bar = row(styles)
        text(bar, "Clip style", "headline")
        bar.addStretch()
        text(bar, "Applied on export", "small")
        bar = row(styles, 8)
        self.tiles = {}
        for name in STYLES:
            tile = StyleTile(name, self.play_style)
            tile.setChecked(name == self.values["style"])
            bar.addWidget(tile, 1)
            self.tiles[name] = tile

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reflow()

    def reflow(self):
        if not hasattr(self, "capture_columns"):
            return
        if hasattr(self.library, "sequence"):
            self.library.fit_editor(self.stack.width() - 28)
            columns = 3 if self.stack.width() >= 1000 else 2
            if self.library.grid_columns != columns:
                self.library.grid_columns = columns
                if self.stack.currentWidget() is self.views["Clip library"]:
                    self.library.draw()
        # Actual minimums depend on platform fonts and Windows text scaling.
        # Stack panels when the available space cannot fit both in one row.
        group = self.capture_columns
        required = sum(group.itemAt(i).minimumSize().width() for i in range(group.count()))
        layout = self.views["Capture"].widget().layout()
        gutter = (
            layout.contentsMargins().right()
            + self.views["Capture"].verticalScrollBar().sizeHint().width()
        )
        width = self.stack.width() - gutter
        direction = QBoxLayout.Direction
        actions = self.capture_actions
        buttons = [actions.itemAt(i) for i in range(actions.count()) if actions.itemAt(i).widget()]
        actions.setDirection(
            direction.TopToBottom
            if sum(b.minimumSize().width() for b in buttons) + 2 * actions.spacing() + 48 > width
            else direction.LeftToRight
        )
        # The Windows offscreen font can have a full em advance for
        # every character. Let the League button occupy its own line.
        assist = self.capture_assist
        switches = assist.itemAt(0).minimumSize().width()
        button_width = self.score_button.minimumSizeHint().width()
        assist.setDirection(
            direction.TopToBottom
            if width < 900 or switches + assist.spacing() + button_width > width
            else direction.LeftToRight
        )
        group.setDirection(
            direction.TopToBottom if required + group.spacing() > width else direction.LeftToRight
        )

    def events_page(self, layout):
        desc = panel(layout, 14, 6)
        heading = row(desc)
        text(heading, "Window matching", "headline")
        heading.addStretch()
        button(heading, " Test game window", self.test_window, "", "System").setToolTip(
            "Switch to your game within 15 seconds to check recognition without recording."
        )
        text(
            desc,
            "Only checked games can start automatic capture. Choose Customize to select an exact game file "
            "or change the phrases to match your language and HUD.",
            "sub",
            True,
        )
        self.game_rows = {}
        self.score_actions = {}
        for key, game in GAMES.items():
            card = panel(layout, 15, 9)
            top = row(card)
            settings = self.values["games"][key]
            enabled = check(top, game.name, settings["enabled"])
            enabled.setStyleSheet("font-weight:600;font-size:15px;")
            top.addStretch()
            path = text(top, "", "small")
            path.setMaximumWidth(245)
            button(
                top, "Customize", lambda k=key: self.edit_game(k), "ghost", "Editor"
            ).setAccessibleName(f"Customize {game.name}")
            bar = row(card, 18)
            bar.addSpacing(22)
            events = {label: check(bar, label, label in settings["events"]) for label in game.cues}
            bar.addStretch()
            self.game_rows[key] = (enabled, events, path)
            enabled.toggled.connect(lambda _checked, k=key: self.store_game(k))
            for label, event in events.items():
                event.setAccessibleName(f"{label} in {game.name}")
                event.toggled.connect(lambda _checked, k=key: self.store_game(k))
            self.restore_game(key)
            if key in ("cs2", "dota"):
                line = row(card)
                label = "Disable local scores" if settings.get("gsi") else "Set up local scores"
                action = button(line, label, lambda k=key: self.setup_gsi(k), "compact")
                self.score_actions[key] = action
                text(line, "Optional game event feed · Windows auto capture", "small", True)
                line.addStretch()

    def setup_gsi(self, key):
        from ..capture.gsi import GAMES as supported
        from ..capture.gsi import NAME, install

        games = copy.deepcopy(self.values["games"])
        if games[key].get("gsi"):
            games[key].pop("gsi")
            if self.update_pref("games", games):
                self.score_actions[key].setText("Set up local scores")
                self.status.setText(
                    f"Listener off. Remove {NAME} from the game’s cfg folder to stop outgoing game updates."
                )
            return
        folder = supported[key][0]
        message = (
            f"Choose game/{folder}/cfg to create {NAME}. Restart {GAMES[key].name} afterward. "
            "The game will send local player information to a port on this PC whenever it runs. Clip Master listens only during focused auto capture. "
            "Remove the file to stop game updates. Existing files stay untouched."
        )
        if key == "dota":
            message += " In Steam launch options also add -gamestateintegration."
        if (
            QMessageBox.question(self, "Set up game scores?", message)
            != QMessageBox.StandardButton.Yes
        ):
            return
        directory = QFileDialog.getExistingDirectory(self, f"Choose {folder}/cfg")
        if not directory:
            return
        try:
            games[key]["gsi"] = install(key, directory)
        except FileExistsError:
            self.status.setText(f"{NAME} already exists. Back it up and move it before setup.")
        except (OSError, ValueError) as exc:
            self.status.setText(str(exc)[:135])
        else:
            if self.update_pref("games", games):
                self.score_actions[key].setText("Disable local scores")
                self.status.setText(
                    "Select your game and events. Restart the game, then enable auto capture."
                )

    def test_window(self):
        settings = self.values["games"]
        self.run("Window check", lambda: check_window(settings, self.controls), self.status.setText)
        self.status.setText(
            "Switch to your game within 15 seconds. This check does not record anything."
        )

    def restore_game(self, key):
        item = self.values["games"][key]
        enabled, events, path = self.game_rows[key]
        for widget, value in [
            (enabled, item["enabled"]),
            *((ev, k in item["events"]) for k, ev in events.items()),
        ]:
            widget.blockSignals(True)
            widget.setChecked(value)
            widget.blockSignals(False)
        path.setText(
            Path(item["path"]).name if item["path"] else GAMES[key].exe or "Select an .exe"
        )
        path.setToolTip(item["path"] or GAMES[key].exe)

    def store_game(self, key):
        enabled, events, _ = self.game_rows[key]
        games = copy.deepcopy(self.values["games"])
        item = games[key]
        item["enabled"] = enabled.isChecked()
        item["events"] = [k for k, ev in events.items() if ev.isChecked()]
        if self.update_pref("games", games):
            self.status.setText("Event settings saved")
        self.restore_game(key)

    def edit_game(self, key):
        from ..games import COOLDOWNS, ZONES

        dialog = QDialog(self)
        dialog.setWindowTitle(GAMES[key].name)
        dialog.setMinimumWidth(590)
        form = box(dialog, pad=16, gap=6)
        games = copy.deepcopy(self.values["games"])
        item = games[key]
        text(form, GAMES[key].name, "headline")
        text(
            form,
            "Choose the game executable to match its full path. The file is never launched.",
            "sub",
            True,
        )
        bar = row(form)
        path = QLineEdit(item["path"])
        path.setAccessibleName("Game executable")
        path.setPlaceholderText(GAMES[key].exe or "Select a game executable")
        bar.addWidget(path)

        def browse():
            file, _ = QFileDialog.getOpenFileName(
                dialog, "Choose the game executable", "", "Applications (*.exe)"
            )
            if file:
                path.setText(file)

        button(bar, "Browse", browse)
        if key == "league":
            text(form, "Local player scores  ·  Optional", "headline")
            text(
                form,
                "Choose Riot’s public root certificate to read your kills, assists and deaths from the game on this PC. Clear it for visual detection only.",
                "sub",
                True,
            )
            bar = row(form)
            root = QLineEdit(self.values["league_root"])
            root.setAccessibleName("League score certificate")
            root.setReadOnly(True)
            root.setPlaceholderText("Off  ·  Visual detection only")
            bar.addWidget(root, 1)

            def choose_root():
                file, _ = QFileDialog.getOpenFileName(
                    dialog,
                    "Select Riot’s public root certificate",
                    "",
                    "Certificates (*.pem *.crt)",
                )
                if file:
                    root.setText(file)

            button(bar, "Choose certificate", choose_root)
            button(bar, "Clear", root.clear, "ghost")
        text(form, "Text cues", "headline")
        text(form, "Enter phrases as they appear in the HUD. Separate alternatives with |.", "sub")
        fields = {}
        for label, cues in item["cues"].items():
            bar = row(form)
            text(bar, label).setMinimumWidth(100)
            fields[label] = QLineEdit(cues)
            fields[label].setAccessibleName(f"Text cues for {label}")
            bar.addWidget(fields[label])
        bar = row(form, 5)
        text(bar, "OCR area")
        zone = choice(bar, list(ZONES), item["zone"], name="HUD detection area")
        confirm = check(bar, "Confirm twice", item["confirm"])
        text(bar, "Cooldown (s)")
        cooldown = choice(
            bar, list(map(str, COOLDOWNS)), str(item["cooldown"]), name="Cooldown in seconds"
        )
        error = text(form, "", "watch", True)

        def save():
            item["path"] = path.text().strip()
            item["cues"] = {k: field.text() for k, field in fields.items()}
            item.update(
                zone=zone.currentText(),
                confirm=confirm.isChecked(),
                cooldown=int(cooldown.currentText()),
            )
            try:
                changes = {"games": games}
                if key == "league":
                    changes["league_root"] = root.text()
                    if root.text():
                        from ..league import LiveClient

                        LiveClient(root.text())
                self.pref.save(changes)
            except (OSError, ValueError) as exc:
                error.setText(str(exc))
            else:
                self.describe()
                self.restore_game(key)
                dialog.accept()

        bar = row(form)
        bar.addStretch()
        button(bar, "Cancel", dialog.reject)
        button(bar, "Save profile", save, "primary")
        dialog.exec()

    def settings_page(self, layout):
        from ..updates import installation

        if root := installation():
            from .updates import UpdateCard

            self.updates = UpdateCard(self, layout, root)
        card = panel(layout)
        text(card, "Recording and automatic highlights", "headline")
        self.option(
            card,
            "Recording encoder",
            "capture_encoder",
            {
                "auto": "Auto",
                "h264_nvenc": "NVIDIA NVENC",
                "h264_qsv": "Intel Quick Sync",
                "h264_amf": "AMD AMF",
                "libx264": "CPU · x264",
            },
        )
        text(
            card,
            "Auto tests hardware encoders first. If a selected encoder is unavailable the recorder falls back to the CPU. OBS uses its own settings.",
            "small",
            True,
        )
        self.option(card, "Activity sensitivity", "sensitivity", list(LEVELS))
        self.option(card, "Seconds per moment", "moment_length", LENGTHS)
        self.option(card, "Target moments", "moment_count", COUNTS)
        text(
            card,
            "Manual recording, Auto highlights imports and selected OBS replays use motion and sound. Your marks take priority. The original stays intact.",
            "sub",
            True,
        )
        card = panel(layout)
        text(card, "Detection", "headline")
        self.option(card, "Game event detector", "detector", DETECTORS.keys())
        self.option(card, "AI inference device", "device", ["cpu", "cuda"])
        text(
            card,
            "On-screen text reads visible HUD banners locally. Adjust phrases in Game events. "
            "AI detectors require a prepared checkpoint. Both methods can miss events or misread another player’s actions.",
            "sub",
            True,
        )
        check(
            card,
            "Ctrl+Alt+F8 marks highlights in auto capture, replay and manual highlight mode",
            self.values["hotkey"],
            lambda v: self.update_pref("hotkey", v),
        )
        card = panel(layout)
        text(card, "Search models", "headline")
        self.option(
            card,
            "Visual search cache",
            "index_mb",
            {0: "Off", 128: "128 MiB", 512: "512 MiB", 2048: "2 GiB"},
        )
        text(
            card,
            "Reuse local frame vectors across prompts. Turning this off stops reuse. Clearing the cache keeps all recordings and edits.",
            "small",
            True,
        )

        def clear_index():
            from ..vision.index import trim

            self.run(
                "Clear search cache",
                lambda: trim(self.pref.home),
                lambda removed: self.status.setText(f"Cleared {removed} cached ranges."),
            )

        line = row(card)
        button(line, "Clear search cache", clear_index, "compact")
        line.addStretch()
        from ..vision.models import inventory

        models = inventory(self.pref.home)
        bar = row(card)
        for key, name in (("mobileclip2", "MobileCLIP2"), ("openclip", "OpenCLIP")):
            ready = models[key]["status"] == "present"
            text(
                bar,
                name + ("  ·  Installed" if ready else "  ·  Not installed"),
                "mint" if ready else "sub",
            )
        bar.addStretch()
        text(
            card,
            "For text search, close Clip Master and run this command in PowerShell from the installation folder. Setup downloads MobileCLIP2 and its dependencies once.",
            "sub",
            True,
        )
        bar = row(card, 6)
        command = QLineEdit()
        command.setReadOnly(True)
        command.setAccessibleName("Online model installation command")
        command.setText(r".\tools\Enable-SearchAI.ps1 -Device " + self.values["device"])
        bar.addWidget(command, 1)

        def copy_command():
            from PySide6.QtWidgets import QApplication

            QApplication.clipboard().setText(command.text())
            self.status.setText(
                "Command copied. Run it from the installation folder after closing the app."
            )

        button(bar, "Copy command", copy_command, "compact")
        self.setup_command = command
        card = panel(layout)
        text(card, "Recording devices", "headline")
        self.option(card, "Manual and replay capture", "screen_source", SCREEN_SOURCES)
        text(
            card,
            "If capture fails or shows a black screen, try the other capture method. Check the monitor number again when switching.",
            "small",
            True,
        )
        self.option(
            card, "Manual and replay monitor", "monitor", {n: f"Monitor {n}" for n in range(10)}
        )
        text(
            card,
            "Monitor indices start at zero. Automatic capture only records the recognized game window.",
            "sub",
            True,
        )
        self.check_capture = button(card, "Test screen capture", self.test_capture, "compact")
        self.locked.append(self.check_capture)
        self.check_capture.setToolTip("Test the selected monitor and encoder for two seconds")
        self.capture_result = text(
            card,
            "Move a nonprivate window during the test so you can check for a changing picture.",
            "sub",
            True,
        )
        self.capture_result.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByKeyboard
            | Qt.TextInteractionFlag.TextSelectableByMouse
        )
        bar = row(card)
        text(bar, "Audio input", "sub")
        self.devices = choice(
            bar,
            {None: "Off · silent recording"}
            if self.values["input_id"] is None
            else {
                None: "Off · silent recording",
                self.values["input_id"]: self.values["input_label"],
            },
            self.values["input_id"],
            self.select_input,
            name="Recording audio input",
        )
        self.devices.setMinimumWidth(240)
        self.devices.setSizeAdjustPolicy(
            self.devices.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.devices.setToolTip(self.values["input_label"])
        button(bar, "Find inputs", self.list_devices)
        bar = row(card)
        self.input_check = button(bar, "Check input", self.test_input, "compact")
        self.input_check.setEnabled(self.values["input_id"] is not None)
        text(
            bar,
            "An input may be a microphone. Check input tests format support without recording sound.",
            "sub",
            True,
        )
        bar = row(card)
        button(
            bar,
            "Open library folder",
            lambda: self.library.open_folder(self.values["folder"]),
            "",
            "folder",
        )
        button(bar, "Change folder", self.change_folder)
        bar.addStretch()

    def test_capture(self):
        from ..recording import check_capture

        if self.task is not None:
            self.status.setText("Finish the current task first.")
            return
        settings = self.values.copy()
        method = SCREEN_SOURCES[settings["screen_source"]]
        if (
            QMessageBox.question(
                self,
                "Test screen capture",
                f"Capture monitor {settings['monitor']} with {method} for two seconds? "
                "Close private windows. Keep a nonprivate animation visible or move a window. "
                "The test runs without audio and deletes the temporary clip.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        width, fps = QUALITY[settings["manual_quality"]]
        self.capture_result.setText("Checking the monitor. Keep something moving on screen.")

        def work():
            return check_capture(
                screen_source(settings, fps), self.controls, width, fps, settings["capture_encoder"]
            )

        def done(result):
            summary = {
                "dark": "The picture stayed nearly black. Check the monitor or try another capture method.",
                "static": "No clear movement. Retry with a moving window before recording a game.",
                "changing": "Video decoded and the picture changed.",
            }[result["picture"]]
            if settings["capture_encoder"] not in ("auto", result["encoder"]):
                summary += " The selected encoder was unavailable. CPU encoding was used."
            detail = (
                f"Monitor {settings['monitor']}  ·  {method}  ·  {result['encoder']}  ·  {result['width']} × {result['height']}  ·  "
                f"{result['captured_seconds']:.1f} s  ·  {result['repeated_frames']} repeated frames"
            )
            if result["repeated_frames"] > fps // 4:
                summary += " Try 720p or change the capture method."
            self.status.setText(summary)
            self.capture_result.setText(summary + "\n" + detail)
            self.log.setPlainText(self.capture_result.text())
            if self.stack.currentWidget() is self.views["Settings"]:
                self.capture_result.setFocus()

        self.run("Capture test", work, done)

    def select_input(self, device):
        label = self.devices.currentText() if device is not None else ""
        if not self.update_pref("input_id", device, input_label=label):
            self.devices.blockSignals(True)
            self.devices.setCurrentIndex(self.devices.findData(self.values["input_id"]))
            self.devices.blockSignals(False)
            return
        self.devices.setToolTip(label)
        self.input_check.setEnabled(device is not None)
        self.status.setText(f"Input {device} · {label}" if label else "Recording audio is off.")

    def test_input(self):
        device, label = self.values["input_id"], self.values["input_label"]
        if device is None:
            return
        self.run(
            "Check input",
            lambda: check_input(device, label),
            lambda _: self.status.setText(f"{label} supports 48 kHz mono. No sound recorded."),
        )

    def list_devices(self):
        def listed(devices):
            current = self.values["input_id"]
            changed = current is not None and devices.get(current) != self.values["input_label"]
            if changed:
                if not self.update_pref("input_id", None, input_label=""):
                    return
                self.input_check.setEnabled(False)
                self.devices.setToolTip("")
                current = None
            self.devices.blockSignals(True)
            self.devices.clear()
            self.devices.addItem("Off · silent recording", None)
            for i, name in devices.items():
                self.devices.addItem(name, i)
            self.devices.setCurrentIndex(max(0, self.devices.findData(current)))
            self.devices.blockSignals(False)
            self.status.setText(
                "Audio input changed. Audio is off until you select an input again."
                if changed
                else f"Found {len(devices)} inputs. Choose one to enable recording audio."
                if devices
                else "No recording inputs found. You can record silently."
            )

        self.run("Find inputs", input_devices, listed)

    def system_page(self, layout):
        card = panel(layout)
        top = row(card)
        text(top, "Local checks", "headline")
        top.addStretch()
        button(top, "Diagnostics   Ctrl+Shift+D", self.debug, "compact", "System")
        checks = row(card)
        button(checks, "Check this PC", self.check_pc, "compact")
        self.media_button = button(checks, "Test MP4 export", self.test_media, "compact")
        checks.addStretch()
        self.media_result = text(
            card,
            "Check this PC tests video encoders, MP4 and available OpenVINO devices. "
            "For a quick test, choose Test MP4 export. Neither test records or downloads.",
            "sub",
            True,
        )
        self.media_result.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByKeyboard
            | Qt.TextInteractionFlag.TextSelectableByMouse
        )
        text(
            card,
            "Inspect task timings, capture warnings and preview performance. Enable the live bar in Customize.",
            "small",
            True,
        )
        bar = row(card)
        button(bar, "Verify models", self.verify_models)
        button(bar, "Advanced tools", self.advanced)
        bar.addStretch()
        card = panel(layout, pad=15, gap=9)
        text(card, "Export performance", "headline")
        text(
            card,
            "Compare the CPU and available GPUs on a four-second synthetic replay. This can briefly increase load. No screen or microphone capture.",
            "small",
            True,
        )
        bar = row(card)
        self.speed_quality = choice(bar, list(QUALITY), "1080p · 60 fps")
        self.speed_quality.setAccessibleName("Export test quality")
        self.speed_button = button(bar, "Test export speed", self.measure_speed, "compact", "bolt")
        self.locked.extend((self.speed_quality, self.speed_button))
        bar.addStretch()
        self.log = QPlainTextEdit()
        self.log.setAccessibleName("Local check results and error details")
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(345)
        self.log.setPlaceholderText(
            "Hardware and model reports appear here. Advanced tools open the classic interface for OpenVINO, DXCam, motion and audio scoring."
        )
        card.addWidget(self.log)

    def verify_models(self):
        opts = cli.parser().parse_args(["models", "--verify", "--home", str(self.pref.home)])
        self.run(
            "Checking",
            lambda: cli.execute(opts),
            lambda d: self.log.setPlainText(json.dumps(d, indent=2)),
        )

    def check_pc(self):
        from ..doctor import describe_pc, pc_check

        self.show_page("System")
        self.media_result.setText("Checking local video and acceleration. This can take a minute.")
        self.log.clear()

        def done(result):
            headline, summary = describe_pc(result)
            self.log.setPlainText(
                summary + "\n\nTechnical details\n" + json.dumps(result, indent=2)
            )
            self.media_result.setText(headline + " Full results are below Export performance.")
            self.status.setText(headline)
            if self.stack.currentWidget() is self.views["System"]:
                self.media_result.setFocus()

        self.run("Checking", pc_check, done)

    def test_media(self):
        from ..doctor import media_check

        def done(result):
            if result["passed"]:
                message = "MP4 check passed. " + result["detail"]
            else:
                message = "MP4 check failed. " + result["action"]
            self.media_result.setText(message)
            self.status.setText(message)
            self.log.setPlainText(message + ("\n" + result["error"] if "error" in result else ""))
            self.media_result.setFocus()

        self.run("Checking", media_check, done)

    def measure_speed(self):
        from ..benchmark import benchmark, describe

        width, fps = QUALITY[self.speed_quality.currentData()]
        self.log.setPlainText("Creating a local test clip with audio…")

        def done(result):
            self.log.setPlainText(describe(result))
            self.status.setText("Speed test complete. Temporary media cleared.")

        self.run(
            "Benchmark", lambda: benchmark(self.controls, short_side=width * 9 // 16, fps=fps), done
        )

    def advanced(self):
        start_tool(
            [
                sys.executable,
                "-m",
                "game_clip_master",
                "desktop",
                "--classic",
                "--home",
                self.values["folder"],
            ]
        )

    def change_folder(self):
        path = QFileDialog.getExistingDirectory(
            self, "Choose library folder", self.values["folder"]
        )
        if path and self.library.preserve_edit():
            try:
                with Store(path):
                    pass
                if self.update_pref("folder", path):
                    self.library.switch_folder()
                    self.status.setText(
                        "Library switched. New drafts save here. Existing recordings stay in place."
                    )
            except Exception as exc:
                self.status.setText(str(exc))

    def demo(self):
        from .sample import create_sample

        folder = self.values["folder"]

        def loaded(result):
            if self.ready(result):
                self.status.setText(
                    "Demo ready. Play the sequence, try AI director or export your own cut."
                )

        self.run("Demo", lambda: create_sample(folder, self.controls), loaded)

    def dragEnterEvent(self, event):
        if (
            not self.busy
            and event.possibleActions() & Qt.DropAction.CopyAction
            and dropped_videos(event.mimeData())
        ):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event):
        paths = dropped_videos(event.mimeData())
        if not paths or self.busy or not event.possibleActions() & Qt.DropAction.CopyAction:
            event.ignore()
            return
        # CopyAction leaves Explorer's original files in place, even on the same drive.
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        QTimer.singleShot(0, lambda: choose_recordings(self, paths))

    def import_file(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Import recordings or Legion metadata",
            "",
            "Recordings and events (*.mp4 *.mkv *.mov *.webm *.avi *.m4v *.ts *.json);;"
            + VIDEOS
            + ";;Legion events (*.json)",
        )
        choose_recordings(self, paths)

    def import_video(self, path, mode="full", marks=()):
        if mode == "full":
            self.library.import_recordings([path])
            return
        data = self.values

        def work():
            if mode == "auto":
                draft = scan([path], data, self.controls, marks)
                with Store(data["folder"]) as store:
                    return add_media(store, path, "Imported") | draft
            if mode == "motion":
                args = cli.parser().parse_args(
                    ["scan-file", "--home", data["folder"], "--", str(path)]
                )
                args.mark_at = marks
                args.pre, args.post = data["seconds"] * 0.7, data["seconds"] * 0.3
                return cli.execute(args, self.controls)
            return scan_game(self.pref.home, data, mode, path, self.controls, marks)

        self.run("Search" if mode == "auto" else "Import", work, self.ready)

    def apply_moments(self, result):
        clips = result["suggestions"]
        if clips:
            self.library.timeline.replace_sequence(0, clips)
            self.library.rebuild(0)
            message = f"{len(clips)} moment{'s' if len(clips) != 1 else ''} selected. Review the timeline. Ctrl+Z restores the full footage."
        else:
            message = "No bursts detected. Full footage ready. Try AI reel or adjust sensitivity in Settings."
        if result.get("shortcut_failed"):
            message += " Ctrl+Alt+F8 was unavailable."
        self.status.setText(message)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and not self.isMinimized():
            QTimer.singleShot(0, self.review_pending)

    def review_pending(self):
        if self.pending_review and self.isVisible() and not self.isMinimized() and not self.busy:
            result, self.pending_review = self.pending_review, None
            self.ready(result)

    def ready(self, result):
        if result.get("edl"):
            if not self.isVisible() or self.isMinimized():
                # Never decode thumbnails or foreground the editor during a game.
                self.pending_review = result
                self.status.setText("Saved locally. Restore the window to review.")
                return False
            count = result["events"]
            prefix = f"{count} clip{'s' if count != 1 else ''} ready for review"
            if "index_hits" in result:
                prefix += (
                    f" · {result['index_hits']} reused frames · {result['index_misses']} analyzed"
                )
                if result.get("index_bypassed"):
                    prefix += " · cache skipped"
            if not self.library.load(result["edl"]):
                return False
            self.status.setText(prefix)
            if "suggestions" in result:
                self.apply_moments(result)
            return True
        self.status.setText(
            "No matching event. Try a manual mark, different text cues or the full recording."
        )
        return False

    def confirm(self, message):
        if self.values["minimize_capture"]:
            message += "\n\nUse the system tray icon to stop or reopen Game Clip Master. If no tray is available, use the taskbar."
        audio = self.values["input_id"]
        message += "\n\n" + (
            "Audio is off."
            if audio is None
            else f"Audio input {audio} will also be recorded.\n{self.values['input_label']}"
        )
        return (
            QMessageBox.question(self, "Confirm recording", message)
            == QMessageBox.StandardButton.Yes
        )

    def toggle_scores(self):
        from ..league import install_root

        if self.values["league_root"]:
            if self.update_pref("league_root", ""):
                self.status.setText("League scores off. Visual detection is available.")
            return

        def enabled(path):
            if self.update_pref("league_root", path):
                self.obs.update()
                self.status.setText("League scores enabled. Start auto capture and enter a match.")

        self.run("League setup", lambda: install_root(self.pref.home), enabled)

    def toggle_auto(self):
        if self.busy == "Auto":
            self.stop()
        elif not any(v["enabled"] and v["events"] for v in self.values["games"].values()):
            self.show_page("Game events")
            self.status.setText("Enable a game and choose at least one event first.")
        elif self.confirm(
            f"Capture {self.target} at {auto_quality(self.values)}?\n\n"
            "Only the focused game window is buffered. Switching away finishes the clip and waits for your return. "
            + (
                "Strong action can also save a suggested clip. "
                if self.values["activity_backup"]
                else ""
            )
            + ("Press Ctrl+Alt+F8 to keep a play. " if self.values["hotkey"] else "")
            + "Stopping opens the saved plays together."
        ):
            values = self.values
            self.auto_result = ""
            self.score_status = ""
            self.visual_error = ""

            def collect():
                sessions = []

                def report(key, result):
                    if key == "saved" and result.get("events"):
                        sessions.append(result)
                    self.messages.put((key, result))

                watch(self.pref.home, values, self.controls, report)
                try:
                    return session_review(values["folder"], sessions)
                except (ValueError, OSError):
                    return sessions[-1] | {"review_error": True}

            def review(result):
                if result:
                    if self.ready(result) and result.get("review_error"):
                        self.status.setText(
                            "Opened latest session. Earlier plays are in Clip library."
                        )
                else:
                    self.status.setText(
                        self.auto_result or "No game detected. Try Game events → Test game window."
                    )

            self.run("Auto", collect, review)

    def mark_replay(self):
        if self.busy in ("Auto", "Replay", "Manual") and not self.controls.stop.is_set():
            self.controls.mark.set()
            self.status.setText("Moment marked")

    def start_replay(self):
        values = self.values
        monitor, seconds = values["monitor"], values["seconds"]
        dialog = QDialog(self)
        dialog.setWindowTitle("Instant replay")
        dialog.setFixedWidth(480)
        form = box(dialog, pad=22, gap=12)
        text(
            form,
            f"{SCREEN_SOURCES[values['screen_source']]}   /   Monitor {monitor}   /   {seconds} seconds",
            "headline",
        )
        text(
            form,
            f"{values['quality']}   ·   "
            + (
                "Audio off"
                if values["input_id"] is None
                else f"Audio input {values['input_id']} · {values['input_label']}"
            ),
            "mint",
            True,
        )
        text(
            form,
            "This buffers the entire monitor on disk until you stop, even when you switch apps. Close private windows first. Only saved moments remain.",
            "sub",
            True,
        )
        mode = choice(
            form,
            {
                "manual": "Only when I mark a moment",
                "motion": "Also save bursts of motion and sound",
                "mobileclip2": "Also match a scene · local MobileCLIP2",
                "openclip": "Also match a scene · local OpenCLIP",
            },
            "manual",
            name="Replay trigger",
        )
        prompt = QLineEdit()
        prompt.setAccessibleName("Optional scene description")
        prompt.setMaxLength(180)
        prompt.setPlaceholderText("Optional scene, e.g. a victory screen")
        form.addWidget(prompt)
        help_text = text(form, "", "sub", True)

        def explain():
            ai = mode.currentData() in ("mobileclip2", "openclip")
            prompt.setVisible(ai)
            help_text.setText(
                (
                    "Press Ctrl+Alt+F8 or click Save moment. "
                    if values["hotkey"]
                    else "Click Save moment. "
                )
                + (
                    "Keep the previous window, including the mark."
                    if mode.currentData() == "manual"
                    else f"Keep 70% before and 30% after each mark. Automatic saves are at least {seconds * 3}s apart."
                )
                + (" Prepare weights in Settings first." if ai else "")
            )

        mode.currentIndexChanged.connect(explain)
        explain()
        bar = row(form)
        bar.addStretch()
        button(bar, "Cancel", dialog.reject)
        button(bar, "Start buffering", dialog.accept, "primary")
        if dialog.exec():
            selected, query = mode.currentData(), prompt.text()
            fps = QUALITY[values["quality"]][1]

            def finished(result):
                if result["edl"]:
                    self.ready(result)
                else:
                    self.status.setText("No moments saved. Replay buffer cleared.")

            self.run(
                "Replay",
                lambda: replay_session(
                    self.pref.home,
                    values,
                    self.controls,
                    screen_source(values, fps),
                    selected,
                    query,
                ),
                finished,
            )
            self.state.setText("INSTANT REPLAY")

    def toggle_manual(self):
        if self.busy == "Manual":
            self.stop()
            return
        data = self.values
        after = ""
        if data["auto_moments"]:
            after = f" Keep the full video and open up to {data['moment_count']} automatic highlights of {data['moment_length']} seconds each. Mark important plays with Mark moment"
            after += " or Ctrl+Alt+F8." if data["hotkey"] else "."
        if not self.confirm(
            f"Use {SCREEN_SOURCES[data['screen_source']]} to record the entire screen on monitor {data['monitor']} for up to {data['minutes']} minutes? Close private windows first.{after}"
        ):
            return
        width, fps = QUALITY[data["manual_quality"]]

        def work():
            with Store(data["folder"]) as store:
                return record(
                    store,
                    screen_source(data, fps),
                    self.controls,
                    width,
                    fps,
                    data["minutes"] * 60,
                    data["input_id"],
                    preferences=data,
                )

        self.run("Manual", work, self.ready)

    def run(self, name, work, done):
        if self.task is not None:
            self.status.setText("Finish the current task first.")
            return
        if name in {"Demo", "Import", "Search", "Film"} and not self.library.preserve_edit():
            return
        self.library.transport.pause()
        self.play_export.hide()
        self.locate_export.hide()
        self.diagnostics.started = perf_counter()
        self.busy = name
        self.controls = Controls(lambda t, s, n: self.messages.put(("progress", (t, s, n))))
        self.status.setText(f"{name} starting…")
        self.callback = done
        if name in CAPTURES and self.values["minimize_capture"]:
            # Hide before the first monitor frame can be acquired.
            self.tray.stash()
        self.task = self.executor.submit(work)
        self.set_busy()
        self.timer.start(90)

    def set_busy(self):
        progress = self.busy in ("Import videos", "Demo", "Export", "Preview", "Draft export")
        self.task_progress.setVisible(progress)
        if progress:
            self.task_progress.setAccessibleName(f"{self.busy} progress")
            self.task_progress.setRange(0, 0)
        for widget in self.locked:
            widget.setDisabled(bool(self.busy))
        self.pc_button.setVisible(not self.busy)
        self.resume_button.setVisible(not self.busy)
        for name in ("Game events", "Settings", "Editor", "System"):
            self.nav[name].setDisabled(bool(self.busy))
            self.views[name].setDisabled(bool(self.busy))
        self.events_link.setDisabled(bool(self.busy))
        self.record.setEnabled(self.busy in ("", "Manual"))
        self.arm.setEnabled(self.busy in ("", "Auto"))
        self.arm.setText(" Stop auto capture" if self.busy == "Auto" else " Enable auto capture")
        self.record.setText(" Stop" if self.busy == "Manual" else " Record")
        self.save_replay.setText("Mark moment" if self.busy == "Manual" else "Save moment")
        self.save_replay.setVisible(
            self.busy == "Replay" or (self.busy == "Manual" and self.values["auto_moments"])
        )
        self.save_replay.setEnabled(True)
        self.finish_button.setVisible(
            self.busy
            in (
                "Manual",
                "Replay",
                "Auto",
                "Import",
                "Import videos",
                "Window check",
                "Capture test",
                "Draft export",
                "Benchmark",
                "Search",
                "Export",
                "Preview",
                "Film",
                "Demo",
            )
        )
        self.finish_button.setText("Pause film" if self.busy == "Film" else "Stop")
        self.finish_button.setEnabled(True)
        self.stash_button.setVisible(self.busy in CAPTURES)
        self.elapsed.setVisible(self.busy in ("Manual", "Replay"))
        self.elapsed.setText("00:00:00")
        if self.busy in CAPTURES:
            title = {"Manual": "Recording", "Replay": "Instant replay", "Auto": "Auto capture"}[
                self.busy
            ]
            self.capture_title.setText(title)
            self.state.setText("STARTING")
            self.summary.setText(self.target if self.busy == "Auto" else self.device_line.text())
            self.tray.refresh(title + " starting", "watch")
        else:
            self.tray.refresh()
            if not self.busy:
                self.describe()
        self.obs.update()

    def stop(self):
        if not self.task:
            return
        self.controls.stop.set()
        if self.busy in CAPTURES:
            self.tray.refresh("Finishing local files", "watch")
            self.state.setText("STOPPING")
            self.record.setEnabled(False)
            self.arm.setEnabled(False)
        self.save_replay.setEnabled(False)
        self.finish_button.setEnabled(False)
        self.status.setText(
            "Stopping…" if self.busy == "Window check" else "Finishing local files…"
        )

    def capture_progress(self, seconds, events):
        metrics = self.controls.metrics
        encoder = metrics.get("encoder", "")
        label = {
            "h264_nvenc": "NVIDIA NVENC",
            "h264_qsv": "Intel QSV",
            "h264_amf": "AMD AMF",
            "libx264": "CPU",
        }.get(encoder, encoder)
        failed = metrics.get("shortcut_failed")
        buffering = self.busy == "Replay"
        mode = "Buffering" if buffering else "Recording"
        self.state.setText(mode.upper())
        elapsed = clock(seconds)
        self.elapsed.show()
        self.elapsed.setText(elapsed)
        quality = self.values["manual_quality" if self.busy == "Manual" else "quality"]
        recent = ""
        if self.busy == "Auto":
            quality = auto_quality(self.values)
            recent = metrics.get("latest_label", "")
            detector = self.values["detector"]
            if metrics.get("visual_delay_ms", 0) >= 1000:
                detector += " (paced)"
            sources = [self.score_status, self.visual_error or detector]
            if self.values["activity_backup"]:
                sources.append("Action")
            mode = " · ".join(s for s in sources if s)
        self.summary.setText(
            f"{quality}    ·    {label}    ·    {events} marked"
            + (f"    ·    {recent}" if recent else "")
        )
        hint = "Ctrl+Alt+F8 to mark" if self.values["hotkey"] else "Shortcut off"
        if self.busy == "Manual" and not self.values["auto_moments"]:
            hint = "Saving the full recording"
        if failed:
            hint = "Ctrl+Alt+F8 unavailable. Use the on-screen button."
        self.status.setText(f"{mode}   ·   {elapsed}   ·   {hint}")
        self.tray.refresh(
            f"{mode}  {elapsed}  ·  {events} marked"
            + (f"  ·  {recent}" if recent else "")
            + ("  ·  Shortcut unavailable" if failed else ""),
            "live",
        )

    def poll(self):
        while True:
            try:
                key, value = self.messages.get_nowait()
            except Empty:
                break
            if key == "progress":
                seconds, total, events = value
                if not self.task_progress.isHidden() and total and total > 0:
                    self.task_progress.setRange(0, 100)
                    self.task_progress.setValue(max(0, min(99, round(100 * seconds / total))))
                if self.busy == "Import videos":
                    if not self.controls.stop.is_set():
                        self.status.setText(f"Checking recording {events} of {total}")
                    continue
                if self.busy == "Benchmark":
                    if not self.controls.stop.is_set():
                        stage = (
                            "Preparing source",
                            "Copying replay",
                            "NVIDIA NVENC",
                            "Intel Quick Sync",
                            "AMD AMF",
                            "CPU",
                        )[int(seconds)]
                        self.status.setText(
                            f"Testing export speed   ·   {stage}   ·   {int(seconds) + 1} of {int(total)}"
                        )
                    continue
                if self.busy == "Demo":
                    self.status.setText(
                        f"Building sample video   ·   {round(100 * seconds / total)}%"
                    )
                    continue
                if self.busy == "Film":
                    continue
                if self.busy in CAPTURES:
                    if not self.controls.stop.is_set():
                        self.capture_progress(seconds, events)
                    continue
                if self.busy == "Draft export" and not self.controls.stop.is_set():
                    self.status.setText(
                        f"Exporting drafts   ·   {min(99, round(100 * seconds / max(total, 0.001)))}%"
                    )
                elif self.busy in ("Export", "Preview") and not self.controls.stop.is_set():
                    operation = "Preparing preview" if self.busy == "Preview" else "Exporting MP4"
                    if failed := self.controls.metrics.get("fallback_from"):
                        operation = f"{failed} failed · restarting on CPU"
                    elif encoder := self.controls.metrics.get("encoder"):
                        operation += f" · {encoder}"
                    self.status.setText(
                        f"{operation}   ·   {min(99, round(100 * seconds / max(total, 0.001)))}%"
                    )
                elif self.busy == "Search" and not self.controls.stop.is_set():
                    self.status.setText(f"Ranking highlights   ·   {clock(seconds)} analyzed")
                elif not self.controls.stop.is_set():
                    self.status.setText(f"{self.busy}   ·   {clock(seconds)}   ·   {events} events")
            elif key == "cinema":
                self.status.setText(value)
            elif key == "paused":
                self.save_replay.hide()
                self.elapsed.hide()
                self.state.setText("PAUSED")
                self.capture_title.setText("Giving the game more time")
                self.summary.setText(value)
                self.status.setText("Capture paused. Try Game first and Auto encoding.")
                self.tray.refresh(value, "warning")
            elif key == "scores":
                self.score_status = value
            elif key == "detector_error":
                self.visual_error = "Visual detector off"
                self.log.setPlainText(
                    f"Visual detector unavailable ({value}). Check the detector in Settings."
                )
            elif key == "saved":
                self.diagnostics.record("Game session", value)
                self.auto_result = (
                    f"Last session · {value['events']} saved"
                    if value["events"]
                    else "No highlights. "
                    + (
                        "Check detector in Settings."
                        if self.visual_error
                        else "Try Sensitive in Settings."
                        if self.values["activity_backup"]
                        else "Try Suggest action clips."
                    )
                )
                if value["events"]:
                    self.status.setText(f"Saved {value['events']} clips")
                    if self.values["notify"]:
                        self.tray.showMessage("Game Clip Master", self.status.text())
                if self.stack.currentWidget() is self.views["Clip library"]:
                    self.library.refresh()
            elif key == "waiting":
                self.save_replay.hide()
                self.state.setText("AUTO CAPTURE")
                self.elapsed.hide()
                self.capture_title.setText("Waiting for game")
                self.score_status = self.visual_error = ""
                self.summary.setText(
                    self.target + "    ·    " + (self.auto_result or "No recording in progress")
                )
                self.status.setText(
                    "Switch to the game window. The launcher and lobby stay private."
                )
                self.tray.refresh(
                    "Waiting for "
                    + self.target
                    + (" · " + self.auto_result if self.auto_result else ""),
                    "watch",
                )
            else:
                self.save_replay.setVisible(self.busy == "Auto" and key == "recording")
                self.state.setText("PREPARING" if key == "loading" else "GAME WINDOW")
                self.capture_title.setText(value)
                self.summary.setText("Preparing game capture…")
                self.tray.refresh(f"Preparing {value}", "watch")
        if not self.task.done():
            return
        self.timer.stop()
        operation = self.busy
        task, self.task = self.task, None
        self.busy = ""
        self.set_busy()
        try:
            self.status.setText("Done")
            result = task.result()
            details = self.controls.metrics if operation in ("Export", "Preview") else result
            self.callback(result)
            self.diagnostics.record(operation, details)
            if operation in CAPTURES:
                self.tray.refresh(
                    "Saved · Open to review" if self.pending_review else "Capture stopped"
                )
        except Exception as exc:
            self.diagnostics.record(operation, self.controls.metrics, error=exc)
            if (
                operation in ("Manual", "Replay", "Capture test")
                and not self.controls.stop.is_set()
            ):
                self.status.setText(
                    f"{str(exc)[:85]} · In Settings, check the monitor and try another capture method."
                )
            else:
                self.status.setText(str(exc)[:175])
            self.log.setPlainText(str(exc))
            if operation == "Capture test":
                self.capture_result.setText(self.status.text())
            if operation in CAPTURES and not isinstance(exc, InterruptedError):
                self.tray.refresh("Capture stopped · Open for details", "warning")

    def closeEvent(self, event):
        if self.task is not None:
            self.stop()
            self.status.setText("Finalizing. Close again when the job finishes.")
            event.ignore()
            return
        if not self.library.preserve_edit():
            response = QMessageBox.question(
                self,
                "Unsaved edit",
                "The latest changes could not be saved. Close and discard those changes? "
                "Choose No to return to the editor and use Save a copy in a writable folder.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if response != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self.tray.hide()
        self.obs.close()
        self.library.close()
        self.executor.shutdown(wait=False)
        event.accept()
