"""Compare local subtitle suggestions against the original lines before accepting."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QFileDialog, QLineEdit, QPlainTextEdit

from ..editor import wording
from .model_picker import ModelPicker
from .playback import timecode
from .widgets import box, button, check, choice, clear, page, panel, row, text


class WordingDialog(QDialog):
    def __init__(self, captions):
        super().__init__(captions)
        self.editor = captions.editor
        self.clips = captions.clips
        self.cues = captions.cues
        self.offset = max(0, captions.lines.currentRow())
        self.inputs = []
        self.cache = {}
        self.gguf = None
        self.job = None
        self.timer = QTimer(self, interval=100)
        self.timer.timeout.connect(self.collect)
        self.finished.connect(self.cancel)
        self.setWindowTitle("AI caption review")
        self.resize(852, 560)
        form = box(self, pad=16, gap=9)
        bar = row(form)
        text(bar, "Review captions", "headline")
        bar.addStretch()
        self.position = text(bar, "", "mint")
        self.previous = button(bar, "Previous", lambda: self.turn(-1), "compact")
        self.next = button(bar, "Next", lambda: self.turn(1), "compact")
        options = panel(form, 10, 8)
        self.options = options.parentWidget()
        bar = row(options)
        self.engine = choice(bar, ["Ollama", "llama.cpp"], "Ollama")
        self.engine.setAccessibleName("Local model engine")
        self.model = QLineEdit(self.editor.app.values.get("ollama_titles", ""))
        self.model.setPlaceholderText("Installed local model")
        self.model.setMaxLength(130)
        bar.addWidget(self.model, 1)
        self.picker = ModelPicker(self, bar)
        self.browse = button(bar, "Choose local GGUF", self.choose, "compact")
        self.gpu = check(bar, "GPU layers", False)
        self.browse.hide()
        self.gpu.hide()
        self.engine.currentIndexChanged.connect(self.change_engine)
        bar = row(options)
        self.mode = choice(bar, list(wording.MODES), "Shorten")
        self.mode.setAccessibleName("Caption task")
        self.language = QLineEdit()
        self.language.setMaxLength(44)
        self.language.setPlaceholderText("Translate to, e.g. French")
        self.language.setEnabled(False)
        self.mode.currentTextChanged.connect(
            lambda name: self.language.setEnabled(name == "Translate")
        )
        bar.addWidget(self.language, 1)
        self.generate = button(bar, "Suggest for checked lines", self.suggest, "compact", "bolt")
        labels = row(form)
        text(labels, "Use", "small").setFixedWidth(100)
        text(labels, "Original", "strong")
        text(labels, "Editable draft", "strong")
        labels.setStretch(1, 1)
        labels.setStretch(2, 1)
        self.scroll, self.entries = page()
        self.entries.setSpacing(7)
        form.addWidget(self.scroll, 1)
        self.note = text(
            form,
            "Only checked text on this page goes to the local model when you choose Suggest. Review names and translations.",
            "small",
            True,
        )
        footer = row(form)
        hint = text(
            footer, "Use checked drafts from all pages. Timing stays unchanged.", "sub", True
        )
        footer.setStretchFactor(hint, 1)
        button(footer, "Cancel", self.reject, "compact")
        self.apply = button(footer, "Use checked drafts", self.confirm, "primary")
        self.show_page()

    def change_engine(self):
        local = self.engine.currentIndex() == 1
        self.model.setVisible(not local)
        self.picker.button.setVisible(not local)
        self.browse.setVisible(local)
        self.gpu.setVisible(local)
        self.note.setText(
            "Choose a trusted GGUF. Requires llama-cpp-python."
            if local
            else "Choose an installed local language model."
        )

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose local model", "", "GGUF (*.gguf)")
        if path:
            self.gguf = path
            self.browse.setToolTip(path)
            self.browse.setText("Change local GGUF")

    def remember(self):
        for cue, enabled, field in self.inputs:
            self.cache[cue] = (enabled.isChecked(), field.toPlainText())

    def turn(self, step):
        self.remember()
        self.offset = max(0, self.offset + step * wording.LIMIT)
        self.show_page()
        self.note.setText(
            "Drafts are kept while you review. Suggest only uses checked lines on this page."
        )

    def show_page(self):
        clear(self.entries)
        self.inputs = []
        batch = self.cues[self.offset : self.offset + wording.LIMIT]
        self.position.setText(
            f"Lines {self.offset + 1} – {self.offset + len(batch)} of {len(self.cues)}"
        )
        for cue in batch:
            enabled, value = self.cache.get(cue, (True, cue.text))
            bar = row(self.entries)
            label = timecode(round(cue.start * 1000))
            include = check(bar, label, enabled)
            include.setFixedWidth(100)
            original = text(bar, cue.text, "sub", True)
            original.setToolTip(cue.text)
            bar.setStretchFactor(original, 1)
            field = QPlainTextEdit()
            field.setPlainText(value)
            field.setAccessibleName(f"Draft at {label}")
            field.setFixedHeight(69)
            field.setEnabled(enabled)
            include.toggled.connect(field.setEnabled)
            bar.addWidget(field, 1)
            self.inputs.append((cue, include, field))
        self.entries.addStretch()
        self.scroll.verticalScrollBar().setValue(0)
        self.busy(False)

    def busy(self, active):
        self.options.setEnabled(not active)
        self.scroll.setEnabled(not active)
        self.apply.setEnabled(not active)
        self.previous.setEnabled(not active and self.offset > 0)
        self.next.setEnabled(not active and self.offset + wording.LIMIT < len(self.cues))

    def suggest(self):
        self.selected = [(cue, field) for cue, box, field in self.inputs if box.isChecked()]
        local = self.engine.currentIndex() == 1
        if not self.selected:
            self.note.setText("Check at least one line on this page.")
            return
        if local and not self.gguf:
            self.note.setText("Choose a GGUF model first.")
            return
        self.busy(True)
        self.note.setText("Drafting locally… Cancel discards changes from this review.")
        self.job = self.editor.workers.submit(
            wording.draft,
            [cue.text for cue, _ in self.selected],
            self.mode.currentText(),
            language=self.language.text(),
            model=self.model.text(),
            gguf=self.gguf if local else None,
            gpu=local and self.gpu.isChecked(),
        )
        self.timer.start()

    def cancel(self):
        self.timer.stop()
        if self.job:
            self.job.cancel()

    def collect(self):
        if not self.job.done():
            return
        self.timer.stop()
        self.busy(False)
        try:
            values = self.job.result()
            changed = 0
            for (cue, field), value in zip(self.selected, values, strict=True):
                field.setPlainText(value)
                changed += value != cue.text
            self.note.setText(
                f"{changed} of {len(values)} lines changed. Check meaning, names and numbers. Uncheck any line to keep the original."
            )
        except Exception as exc:
            self.note.setText(str(exc)[:160])

    def confirm(self):
        if not self.apply.isEnabled():
            return
        self.remember()
        try:
            self.clips = wording.revise(
                self.clips,
                [(cue, value) for cue, (enabled, value) in self.cache.items() if enabled],
            )
        except ValueError as exc:
            self.note.setText(str(exc))
            return
        self.accept()
