"""Explicit local speech recognition with a review step before changing the timeline."""

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QApplication, QDialog, QLineEdit, QProgressBar

from ..controls import Controls
from ..editor import speech
from ..editor.captions import sequence
from .widgets import box, button, choice, panel, row, text


class SpeechDialog(QDialog):
    progress = Signal(int)

    def __init__(self, captions):
        super().__init__(captions)
        self.setWindowTitle("Transcribe gameplay")
        self.setFixedWidth(525)
        self.app = captions.editor.app
        self.clips = captions.clips
        self.selected = captions.selected
        self.task = None
        self.home = self.app.pref.home
        layout = box(self, pad=20, gap=12)
        text(layout, "Transcribe gameplay", "headline")
        text(layout, "Whisper Tiny   ·   English   ·   CPU   ·   Local audio only", "mint")
        form = panel(layout, 14, 10)
        if not speech.available(self.home):
            text(form, "Set up speech recognition once", "strong")
            text(
                form,
                "Close Clip Master. From its installation folder, run this command in PowerShell. Setup downloads the speech engine and 78 MB of model files. Then reopen the editor.",
                "sub",
                True,
            )
            bar = row(form)
            path = QLineEdit(speech.SETUP)
            path.setReadOnly(True)
            path.setAccessibleName("Speech setup command")
            bar.addWidget(path, 1)
            button(bar, "Copy", lambda: QApplication.clipboard().setText(path.text()), "compact")
            button(layout, "Back", self.reject, "compact")
            return
        blank = sum(not any(sequence([clip])) for clip in self.clips)
        choices = {"empty": f"Cuts without captions ({blank})"} if blank else {}
        choices["current"] = f"Current cut ({self.selected + 1:02})"
        self.scope = choice(form, choices, "empty")
        self.scope.setAccessibleName("Cuts to transcribe")
        self.info = text(form, "", "sub", True)
        self.scope.currentIndexChanged.connect(self.describe)
        self.describe()
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(7)
        self.bar.setStyleSheet(
            "QProgressBar{background:#253448;border:none;} QProgressBar::chunk{background:#6be5cc;}"
        )
        self.bar.hide()
        self.progress.connect(self.bar.setValue)
        form.addWidget(self.bar)
        self.note = text(
            layout,
            "Review the text and timing before you apply captions. Game audio and overlapping voices can introduce mistakes.",
            "sub",
            True,
        )
        actions = row(layout)
        actions.addStretch()
        self.cancel = button(actions, "Back", self.reject, "compact")
        self.start_button = button(actions, "Transcribe", self.start, "primary", "bolt")
        self.timer = QTimer(self, interval=100)
        self.timer.timeout.connect(self.poll)

    def describe(self):
        if self.scope.currentData() == "empty":
            self.info.setText("Skip cuts with visible captions. Keep the rest of the track intact.")
        else:
            self.info.setText(
                "Replace visible text on this cut only if speech is found. Cancel the caption review to discard the changes."
            )

    def start(self):
        if self.task is not None:
            return
        self.controls = Controls(lambda t, total, _: self.progress.emit(round(100 * t / total)))
        self.note.setText("Verifying model files and listening for speech…")
        self.bar.setValue(0)
        self.bar.show()
        self.start_button.setDisabled(True)
        self.scope.setDisabled(True)
        self.cancel.setText("Stop")
        selected = self.selected if self.scope.currentData() == "current" else None
        self.task = self.app.executor.submit(
            speech.transcribe, self.clips, self.home, self.controls, selected=selected
        )
        self.timer.start()

    def poll(self):
        if not self.task.done():
            return
        self.timer.stop()
        task, self.task = self.task, None
        if self.controls.stop.is_set():
            self.reject()
            return
        try:
            self.clips, self.count = task.result()
        except Exception as exc:
            self.note.setText(str(exc)[:210])
            self.bar.hide()
            self.start_button.setEnabled(True)
            self.scope.setEnabled(True)
            self.cancel.setText("Back")
            return
        self.accept()

    def reject(self):
        if self.task is None:
            super().reject()
        else:
            self.controls.stop.set()
            self.note.setText("Stopping after the current audio segment…")
            self.cancel.setDisabled(True)
