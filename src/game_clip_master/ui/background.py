"""Explicit tray controls. Capture callbacks never activate the desktop."""

from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from .art import icon

CAPTURES = {"Auto", "Manual", "Replay"}


class CaptureTray(QSystemTrayIcon):
    def __init__(self, window):
        super().__init__(window.windowIcon(), window)
        self.window = window
        self.menu = QMenu(window)
        self.note = self.menu.addAction("Game Clip Master")
        self.note.setEnabled(False)
        self.menu.addSeparator()
        self.open_action = self.menu.addAction("Open Game Clip Master", self.restore)
        self.mark_action = self.menu.addAction("Save moment", window.mark_replay)
        self.obs_stop = self.menu.addAction("Stop OBS auto-save", lambda: self.stop_obs())
        self.stop_action = self.menu.addAction("Stop capture", window.stop)
        self.menu.addSeparator()
        self.quit_action = self.menu.addAction("Quit", window.close)
        self.setContextMenu(self.menu)
        self.activated.connect(self.on_activate)
        self.messageClicked.connect(self.restore)
        self.icons = {
            "idle": window.windowIcon(),
            "watch": icon("Game events", "#76edd0", 32),
            "live": icon("recording", "#ff657d", 32),
            "warning": icon("System", "#ffd078", 32),
        }
        self.phase = None
        self.refresh()
        if self.isSystemTrayAvailable():
            self.show()

    def on_activate(self, reason):
        if reason in (self.ActivationReason.Trigger, self.ActivationReason.DoubleClick):
            self.restore()

    def stop_obs(self):
        if self.window.obs.watcher:
            self.window.obs.toggle_auto()

    def restore(self):
        w = self.window
        if w.isMinimized():
            w.showNormal()
        else:
            w.show()
        w.raise_()
        w.activateWindow()
        w.review_pending()

    def stash(self):
        # Always leave a way back when Explorer's notification area is absent.
        if self.isVisible() and self.isSystemTrayAvailable():
            self.window.hide()
        else:
            self.window.showMinimized()

    def refresh(self, message="Ready", phase="idle"):
        w = self.window
        self.obs_stop.setVisible(bool(getattr(getattr(w, "obs", None), "watcher", None)))
        active = w.busy in CAPTURES
        running = active and not w.controls.stop.is_set()
        self.mark_action.setVisible(
            w.busy == "Replay" or (w.busy == "Manual" and w.values["auto_moments"])
        )
        self.mark_action.setText("Mark moment" if w.busy == "Manual" else "Save moment")
        self.mark_action.setEnabled(running)
        self.stop_action.setVisible(active)
        self.stop_action.setEnabled(running)
        self.quit_action.setEnabled(not w.busy)
        if phase != self.phase:
            self.phase = phase
            self.setIcon(self.icons[phase])
        if self.note.text() != message:
            self.note.setText(message)
            self.setToolTip("Game Clip Master\n" + message[:100])
