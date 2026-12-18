"""Managed desktop update controls. Leave capture workers free during a network check."""

from queue import Empty, SimpleQueue
from threading import Thread

from PySide6.QtCore import QTimer

from .. import updates
from .widgets import button, check, panel, row, text


class UpdateCard:
    def __init__(self, window, layout, root):
        self.root = root
        self.flag = root / "automatic"
        self.messages = SimpleQueue()
        self.timer = QTimer(window, interval=200)
        self.timer.timeout.connect(self.poll)
        card = panel(layout)
        top = row(card)
        text(top, "Desktop updates", "headline")
        top.addStretch()
        self.action = button(top, "Check and update", self.start, "compact")
        text(
            card,
            "Trust this project's GitHub main branch for code updates after both workflows pass. New code runs the next time you launch from Start. No recordings or credentials are sent.",
            "sub",
            True,
        )
        self.auto = check(card, "Update automatically at launch", self.flag.is_file(), self.toggle)
        self.note = text(card, "", "mint", True)
        try:
            self.note.setText(
                "Selected build  ·  "
                + updates.selected(root)[:8]
                + "    /    Restore original is available from Start."
            )
        except (ValueError, KeyError, OSError):
            self.note.setText("Install an official Windows kit to enable updates.")
            self.action.setEnabled(False)
            self.auto.setEnabled(False)
            return
        if self.auto.isChecked():
            QTimer.singleShot(1500, window, lambda: self.start(True))

    def toggle(self, enabled):
        try:
            if enabled:
                self.flag.touch()
                self.start(True)
            else:
                self.flag.unlink(missing_ok=True)
                self.note.setText(
                    "Automatic updates are off. Staged builds still apply on restart."
                )
        except OSError as exc:
            self.auto.blockSignals(True)
            self.auto.setChecked(self.flag.is_file())
            self.auto.blockSignals(False)
            self.note.setText(str(exc)[:140])

    def start(self, automatic=False):
        if self.timer.isActive() or (automatic and not self.flag.is_file()):
            return
        self.action.setEnabled(False)
        self.note.setText("Checking the latest main build…")

        def worker():
            try:
                result = updates.update(self.root, automatic=automatic)
            except Exception as exc:
                result = f"Update unavailable. {str(exc)[:145]}"
            self.messages.put(result)

        Thread(target=worker, daemon=True, name="gcm-updates").start()
        self.timer.start()

    def poll(self):
        try:
            message = self.messages.get_nowait()
        except Empty:
            return
        self.note.setText(message)
        self.action.setEnabled(True)
        self.timer.stop()
