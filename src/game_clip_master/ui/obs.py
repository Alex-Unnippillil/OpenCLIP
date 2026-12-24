"""OBS Replay Buffer controls, independent of the editing and preview workers."""

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QSpinBox,
)

from ..capture.obs import ObsLink, import_replay
from ..capture.score_watch import ReplayQueue, ScoreWatch
from ..editor.timeline import Timeline
from ..games import active_window
from ..highlights import scan
from ..media import local_path
from .art import Hero
from .widgets import box, button, panel, row, text


class ObsPanel:
    def __init__(self, app, layout):
        self.app = app
        self.link = None
        self.latest = None
        self.watcher = self.reading = None
        self.checks = ThreadPoolExecutor(max_workers=1, thread_name_prefix="obs-scores")
        self.watch_timer = QTimer(app, interval=250)
        self.watch_timer.timeout.connect(self.tick)
        self.folder = None
        self.jobs = {}
        self.imports = ThreadPoolExecutor(max_workers=1, thread_name_prefix="replays")
        self.timer = QTimer(app, interval=150)
        self.timer.timeout.connect(self.collect)
        self.widget = Hero()
        layout.addWidget(self.widget)
        area = box(self.widget, pad=22, gap=9)
        self.widget.hide()
        top = row(area)
        self.state = text(top, "Connecting to OBS…", "mint")
        top.addStretch()
        self.disconnect = button(top, "Disconnect", lambda: self.link.close(), "compact")
        text(area, "OBS Replay Buffer", "hero")
        self.metrics = text(area, "Waiting for OBS performance data", "sub", True)
        actions = row(area)
        self.save = button(actions, "Save replay", lambda: self.link.save(), "primary")
        self.toggle = button(actions, "Start replay", lambda: self.link.toggle(), "compact")
        self.edit = button(actions, "Edit latest", self.open, "compact")
        actions.addStretch()
        self.note = text(area, "", "small", True)
        setup = row(area)
        self.auto = button(setup, "Auto-save League", self.toggle_auto, "compact")
        self.auto.setToolTip(
            "Save OBS replays for the selected player score changes during a focused match."
        )
        self.delay = QSpinBox()
        self.delay.setRange(0, 10)
        self.delay.setValue(4)
        self.delay.setSuffix(" s")
        self.delay.setAccessibleName("Seconds after play")
        setup.addWidget(self.delay)
        text(setup, "after play", "small")
        setup.addStretch()
        self.hide = button(setup, "Minimize", app.tray.stash, "compact")
        self.watch_status = text(area, "", "small", True)
        recent = panel(layout, 16, 9)
        self.shelf = recent.parentWidget()
        self.shelf.hide()
        head = row(recent)
        text(head, "Recent replays", "headline")
        head.addStretch()
        self.assemble = button(head, "Edit selected", self.combine, "compact")
        self.pick = button(head, "Auto highlights", lambda: self.combine(True), "compact")
        self.pick.setToolTip("Select action and sound bursts from the selected replays")
        self.recent = QListWidget()
        self.recent.setAccessibleName("Recent OBS replays")
        self.recent.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.recent.setMinimumHeight(116)
        self.recent.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.recent.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.recent.itemSelectionChanged.connect(self.update)
        self.recent.itemDoubleClicked.connect(lambda *_: self.combine())
        recent.addWidget(self.recent)
        text(
            recent,
            "Hold Ctrl or Shift to pick several clips. They open in capture order. Older saves stay in Clip library.",
            "small",
            True,
        )

    def setup(self):
        if self.link or self.app.busy:
            return
        dialog = QDialog(self.app)
        dialog.setWindowTitle("OBS Studio")
        dialog.setFixedWidth(490)
        form = box(dialog, pad=22, gap=12)
        text(form, "Use the OBS Replay Buffer", "headline")
        text(
            form,
            "In OBS, choose your game scene and audio tracks. Under Settings → Output, enable Replay Buffer and set its length. Assign Save Replay in Hotkeys.",
            "sub",
            True,
        )
        text(
            form,
            "Enable the WebSocket server in OBS Tools. This connection stays on this PC. Your password is never written to disk.",
            "sub",
            True,
        )
        bar = row(form)
        text(bar, "127.0.0.1", "mint")
        port = QSpinBox()
        port.setRange(1, 65535)
        port.setValue(4455)
        port.setAccessibleName("OBS WebSocket port")
        bar.addWidget(port)
        password = QLineEdit()
        password.setAccessibleName("OBS server password")
        password.setEchoMode(QLineEdit.EchoMode.Password)
        password.setPlaceholderText("OBS server password")
        bar.addWidget(password, 1)
        text(
            form,
            "Select the OBS recording folder. Only completed replays inside it will be added to your library. Connecting alone leaves capture unchanged.",
            "small",
            True,
        )
        bar = row(form)
        folder = QLineEdit(self.app.values.get("obs_folder", ""))
        folder.setAccessibleName("OBS recording folder")
        folder.setPlaceholderText("OBS recording folder")
        bar.addWidget(folder, 1)

        def choose():
            selected = QFileDialog.getExistingDirectory(
                dialog, "OBS recording folder", folder.text()
            )
            if selected:
                folder.setText(selected)

        button(bar, "Browse", choose, "compact")
        warning = text(form, "", "watch", True)
        bar = row(form)
        bar.addStretch()
        button(bar, "Cancel", dialog.reject)

        def accept():
            try:
                root = local_path(folder.text())
                if not root.is_absolute() or not local_path(root.resolve(strict=True)).is_dir():
                    raise ValueError("Choose a local OBS recording folder.")
            except (OSError, ValueError) as exc:
                warning.setText(str(exc))
                return
            dialog.accept()

        button(bar, "Connect", accept, "primary")
        if dialog.exec():
            self.app.update_pref("obs_folder", folder.text())
            try:
                self.connect(port.value(), password.text(), folder.text())
            except (ValueError, OSError) as exc:
                self.app.status.setText(str(exc))
        password.clear()
        dialog.deleteLater()

    def connect(self, port, password, directory):
        self.folder = local_path(local_path(directory).resolve(strict=True))
        self.link = ObsLink(self.app, port, password)
        self.watch_status.setText("Start replay to enable automatic League saves.")
        self.link.changed.connect(self.update)
        self.link.error.connect(self.note.setText)
        self.link.stats.connect(self.metrics.setText)
        self.link.saved.connect(self.saved)
        self.link.closed.connect(self.closed)
        self.latest = None
        self.recent.clear()
        self.metrics.setText("Waiting for OBS performance data")
        self.note.setText(
            "OBS controls the scene, replay length, encoder and audio. Disconnecting leaves OBS running."
        )
        self.app.hero.hide()
        self.app.local_panels.setVisible(False)
        self.widget.show()
        self.shelf.show()
        self.app.set_busy()

    def update(self):
        if not self.link:
            return
        app = self.app
        for control in (app.arm, app.replay, app.record, app.obs_button):
            control.setEnabled(False)
        active = self.link.active
        if not active and self.watcher:
            self.disarm()
        armed = self.watcher is not None
        setup = not app.values["league_root"]
        self.auto.setText(
            "Stop auto-save" if armed else "Enable League scores" if setup else "Auto-save League"
        )
        self.auto.setEnabled(armed or (not app.busy and (bool(active) or setup)))
        self.delay.setEnabled(not armed)
        if not armed:
            self.watch_status.setText(
                "Uses local score changes. OBS controls the scene and audio."
                if active
                else "Start replay to enable automatic League saves."
            )
        self.state.setText(
            "OBS   /   "
            + (
                "Connecting…"
                if self.link.stage != "ready"
                else "Updating…"
                if active is None
                else "Buffering"
                if active
                else "Ready"
            )
        )
        app.state.setText(self.state.text().upper())
        self.toggle.setEnabled(active is not None and not self.link.saving)
        self.toggle.setText("Stop replay" if active else "Start replay")
        self.save.setVisible(bool(active))
        self.save.setEnabled(bool(active) and not self.link.saving)
        self.save.setText("Saving…" if self.link.saving else "Save replay")
        self.edit.setEnabled(bool(self.latest) and not app.busy)
        self.assemble.setEnabled(bool(self.recent.selectedItems()) and not app.busy)
        self.pick.setEnabled(self.assemble.isEnabled())

    def toggle_auto(self):
        if self.watcher:
            self.disarm()
            self.update()
            return
        if not self.app.values["league_root"]:
            self.app.toggle_scores()
            return
        link = self.link
        if not link or not link.active:
            return
        try:
            watcher = ScoreWatch(self.app.values["games"], self.app.values["league_root"])
        except ValueError as exc:
            self.note.setText(str(exc))
            return
        if (
            QMessageBox.question(
                self.app,
                "Save League replays?",
                "Watch your local League score and ask OBS to save after selected kills, assists or deaths? "
                "Check the OBS scene and audio first. OBS may include footage from before the match or other windows. "
                "Keep the game focused through the delay. Stopping auto-save leaves OBS running.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        if self.link is not link or not link.active or self.app.busy:
            return
        self.watcher = watcher
        self.queue = ReplayQueue(self.delay.value())
        self.watch_timer.start()
        self.watch_status.setText("Waiting for League match")
        self.update()
        self.app.tray.refresh("OBS · Waiting for League", "watch")
        if self.app.values["minimize_capture"]:
            self.app.tray.stash()

    def disarm(self):
        self.watch_timer.stop()
        if self.reading:
            self.reading.cancel()
        self.watcher = self.reading = None
        self.app.tray.refresh()

    def tick(self):
        if not self.link or not self.link.active or self.watcher is None:
            self.disarm()
            return
        try:
            now = time.monotonic()
            active = active_window()
            if self.reading and self.reading.done():
                sample = self.reading.result()
                self.reading = None
                self.queue.observe(sample, active, now)
                self.watch_status.setText(sample.status)
            if self.reading is None:
                self.reading = self.checks.submit(self.watcher.poll)
            if self.queue.dispatch(active, now, self.link.save):
                self.watch_status.setText("Waiting for OBS to finish the replay")
            elif self.queue.counts:
                self.watch_status.setText(
                    f"{self.queue.label()} · Save in {max(0, self.queue.due - now):.1f} s"
                )
            self.app.tray.refresh(
                "OBS · " + self.watch_status.text(), "live" if self.queue.identity else "watch"
            )
        except Exception as exc:
            self.disarm()
            self.update()
            self.note.setText(
                f"Automatic saves stopped. Check League score setup. ({type(exc).__name__})"
            )
            self.app.tray.refresh("OBS auto-save stopped · Check League setup", "warning")

    def saved(self, path):
        if not self.link or path in self.jobs:
            return
        if len(self.jobs) >= 16:
            self.note.setText("Import queue full. The replay is in OBS. Use Import video.")
            return
        self.note.setText("Opening the replay from OBS…")
        self.jobs[path] = (
            self.link,
            self.imports.submit(
                import_replay,
                self.app.values["folder"],
                self.folder,
                path,
                self.link.fps,
                self.link.marker,
            ),
        )
        self.timer.start()

    def collect(self):
        for path, (origin, job) in list(self.jobs.items()):
            if not job.done():
                continue
            del self.jobs[path]
            try:
                result = job.result()
            except Exception as exc:
                message = f"Could not import replay. {str(exc)[:160]}"
                self.app.status.setText(message)
                self.note.setText(message)
                continue
            if origin is self.link:
                self.latest = result["edl"]
                item = QListWidgetItem(result.get("event_label", "") + Path(path).name)
                item.setData(Qt.ItemDataRole.UserRole, self.latest)
                self.recent.insertItem(0, item)
                if self.recent.count() > 50:
                    self.recent.takeItem(50)
                self.note.setText(f"Ready in Clip library   ·   {Path(path).name}")
                self.update()
            if self.app.values["notify"]:
                self.app.tray.showMessage("OBS replay saved", Path(path).name)
            if self.app.stack.currentWidget() is self.app.views["Clip library"]:
                self.app.library.refresh()
        if not self.jobs:
            self.timer.stop()

    def open(self):
        if self.latest:
            self.app.library.load(self.latest)

    def combine(self, auto=False):
        if self.app.busy:
            return
        selected = sorted(self.recent.selectedItems(), key=self.recent.row, reverse=True)
        if not selected:
            return
        paths = [item.data(Qt.ItemDataRole.UserRole) for item in selected]
        try:
            extra = [Timeline(path).clips[0] for path in paths[1:]]
        except (OSError, ValueError) as exc:
            self.note.setText(str(exc))
            return
        library = self.app.library
        if not library.load(paths[0]):
            return
        if extra:
            library.timeline.record(0)
            library.timeline.clips.extend(extra)
            library.rebuild(0)
        if auto:
            sources = [c["source"] for c in library.timeline.clips]
            values = self.app.values
            self.app.run(
                "Search", lambda: scan(sources, values, self.app.controls), self.app.apply_moments
            )

    def closed(self, message):
        self.disarm()
        old, self.link = self.link, None
        self.widget.hide()
        self.shelf.hide()
        self.app.local_panels.show()
        self.app.hero.show()
        old.deleteLater()
        self.app.status.setText(message)
        self.app.set_busy()

    def close(self):
        if self.link:
            self.link.close()
        self.timer.stop()
        self.disarm()
        self.checks.shutdown(wait=False, cancel_futures=True)
        self.imports.shutdown(wait=False)
