"""Find installed Ollama models only after a user request. Send no project data."""

from PySide6.QtCore import QPoint, QTimer
from PySide6.QtWidgets import QMenu

from .. import cinema
from .widgets import button


class ModelPicker:
    def __init__(self, dialog, layout):
        self.dialog = dialog
        self.field = dialog.model
        self.button = button(layout, "Models", self.discover, "compact", "down")
        self.button.setToolTip("List installed models from Ollama on this computer")
        self.timer = QTimer(dialog, interval=90)
        self.timer.timeout.connect(self.ready)
        dialog.finished.connect(self.timer.stop)
        self.menu = QMenu(dialog)

    def discover(self):
        self.query = self.dialog.editor.workers.submit(cinema.local_models)
        self.button.setEnabled(False)
        self.starting_text = self.field.text()
        self.dialog.note.setText("Checking local Ollama models…")
        self.timer.start()

    def ready(self):
        if not self.query.done():
            return
        self.timer.stop()
        self.button.setEnabled(True)
        if not self.field.isVisible() or not self.field.isEnabled():
            return
        try:
            names = self.query.result()
        except Exception as exc:
            self.dialog.note.setText(str(exc)[:160])
            return
        if not names:
            self.dialog.note.setText(
                "No local models found. Install a model in Ollama and try again."
            )
            return
        if len(names) == 1 and self.field.text() == self.starting_text:
            self.choose(names[0])
            return
        self.menu.clear()
        for name in names:
            self.menu.addAction(
                name.replace("&", "&&"), lambda checked=False, n=name: self.choose(n)
            )
        self.dialog.note.setText("Choose a local model. For frame input, select a vision model.")
        self.menu.popup(self.button.mapToGlobal(QPoint(0, self.button.height())))

    def choose(self, name):
        self.field.setText(name)
        self.dialog.note.setText("Selected a local model. Only vision models can use frames.")
