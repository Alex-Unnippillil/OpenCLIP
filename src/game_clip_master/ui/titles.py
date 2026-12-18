"""Review local suggestions before saving share text as MP4 metadata."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QLineEdit, QPlainTextEdit

from ..editor.titles import TONES, generate, outline
from .model_picker import ModelPicker
from .widgets import box, button, check, choice, panel, row, text


class TitleDialog(QDialog):
    def __init__(self, editor):
        super().__init__(editor.app)
        self.editor = editor
        self.setWindowTitle("Highlight details")
        self.resize(675, 538)
        form = box(self, pad=17, gap=9)
        top = row(form)
        text(top, "Title and description", "headline")
        top.addStretch()
        self.previous = None
        self.swap = button(top, "Swap draft", self.swap_draft, "compact")
        self.swap.setEnabled(False)
        self.swap.setToolTip("Compare the current text with your previous draft")
        self.labels = button(top, "Use event labels", self.from_events, "compact")
        options = panel(form, 12, 7)
        self.context = QLineEdit()
        self.context.setMaxLength(220)
        self.context.setPlaceholderText("Game or context, e.g. overtime comeback in a ranked match")
        options.addWidget(self.context)
        bar = row(options, 6)
        self.engine = choice(bar, ["Ollama", "llama.cpp"], "Ollama")
        self.model = QLineEdit(
            editor.app.values.get("ollama_titles", editor.app.values.get("ollama_vision", ""))
        )
        self.model.setPlaceholderText("Installed local model name")
        self.model.setMaxLength(130)
        bar.addWidget(self.model, 1)
        self.picker = ModelPicker(self, bar)
        self.browse = button(bar, "Choose GGUF", self.choose, "compact")
        self.browse.hide()
        self.engine.currentIndexChanged.connect(self.change)
        self.path = None
        self.draft = button(bar, "Generate", self.generate, "compact", "bolt")
        bar = row(options)
        self.tone = choice(bar, list(TONES), "Recap")
        self.tone.setAccessibleName("Writing style")
        self.speech = check(bar, "Use visible captions", False)
        self.frames = check(bar, "Use frames with a vision model", False)
        self.note = text(
            options,
            "Local generation uses event labels and your context. File paths stay out of prompts.",
            "small",
            True,
        )
        self.title = QLineEdit(editor.timeline.plan.get("title", ""))
        self.title.setPlaceholderText("Highlight title")
        self.title.setMaxLength(100)
        form.addWidget(self.title)
        self.description = QPlainTextEdit(editor.timeline.plan.get("description", ""))
        self.description.setPlaceholderText("What happens in the highlight?")
        self.description.setMinimumHeight(80)
        form.addWidget(self.description, 1)
        self.counter = text(form, "", "small", True)
        foot = row(form)
        button(foot, "Copy text", self.copy, "compact")
        foot.addStretch()
        button(foot, "Cancel", self.reject, "compact")
        self.apply = button(foot, "Apply to MP4", self.accept, "primary")
        self.title.textChanged.connect(self.update_count)
        self.description.textChanged.connect(self.update_count)
        self.update_count()
        self.timer = QTimer(self, interval=100)
        self.timer.timeout.connect(self.poll)
        self.finished.connect(self.timer.stop)

    def change(self):
        local = self.engine.currentIndex() == 1
        self.model.setVisible(not local)
        self.picker.button.setVisible(not local)
        self.frames.setEnabled(not local)
        self.browse.setVisible(local)
        self.note.setText(
            "Select a trusted GGUF file. Requires the optional llama-cpp-python package."
            if local
            else "Choose an installed local Ollama model. Frame analysis is optional."
        )

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose local language model", "", "GGUF (*.gguf)"
        )
        if path:
            self.path = path
            self.browse.setText("Change GGUF")
            self.browse.setToolTip(path)

    def result_text(self):
        return dict(
            title=self.title.text().strip(), description=self.description.toPlainText().strip()
        )

    def update_count(self):
        data = self.result_text()
        count = len(data["description"])
        self.counter.setText(
            f"{len(data['title'])}/100   ·   {count}/600    |    Review before export. These fields travel with the MP4."
        )
        self.apply.setEnabled(count <= 600 and "\x00" not in str(data["description"]))

    def swap_draft(self):
        if self.previous is not None:
            self.fill(self.previous)
            self.note.setText("Showing the previous draft. Swap again to compare.")

    def fill(self, data):
        current = self.result_text()
        if current != data:
            self.previous = current
            self.swap.setEnabled(True)
        self.title.setText(data["title"])
        self.description.setPlainText(data["description"])

    def from_events(self):
        self.fill(outline(self.editor.timeline.clips, self.context.text()))
        self.note.setText("Created from the sequence and labels. No AI inference was used.")

    def copy(self):
        QApplication.clipboard().setText("\n\n".join(self.result_text().values()).strip())
        self.note.setText("Copied to the clipboard.")

    def generate(self):
        local = self.engine.currentIndex() == 1
        if local and not self.path:
            self.note.setText("Choose a GGUF model first.")
            return
        self.busy(True)
        self.note.setText("Drafting locally… Cancel closes this review and discards the result.")
        self.task = self.editor.workers.submit(
            generate,
            self.editor.timeline.clips.copy(),
            context=self.context.text(),
            model=self.model.text(),
            tone=self.tone.currentText(),
            gguf=self.path if local else None,
            transcript=self.speech.isChecked(),
            frames=not local and self.frames.isChecked(),
        )
        self.timer.start()

    def busy(self, active):
        for widget in (
            self.draft,
            self.engine,
            self.tone,
            self.model,
            self.browse,
            self.context,
            self.speech,
            self.labels,
        ):
            widget.setEnabled(not active)
        self.swap.setEnabled(not active and self.previous is not None)
        self.picker.button.setEnabled(not active and not self.picker.timer.isActive())
        self.frames.setEnabled(not active and self.engine.currentIndex() == 0)
        self.title.setReadOnly(active)
        self.description.setReadOnly(active)
        if active:
            self.apply.setEnabled(False)
        else:
            self.update_count()

    def poll(self):
        if not self.task.done():
            return
        self.timer.stop()
        self.busy(False)
        try:
            self.fill(self.task.result())
            if self.engine.currentIndex() == 0:
                self.editor.app.update_pref("ollama_titles", self.model.text().strip())
            self.note.setText("AI draft ready. Check names, scores and outcomes before sharing.")
        except Exception as exc:
            self.note.setText(str(exc)[:169])
