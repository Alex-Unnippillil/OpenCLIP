"""Editable shot directions. Rendering through a local model is always explicit."""

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QSizePolicy,
    QSpinBox,
)

from .. import cinema
from ..editor.timeline import preview
from .model_picker import ModelPicker
from .widgets import box, button, choice, panel, row, text


def file_field(dialog, form, title, value, image=False):
    bar = row(form, 7)
    text(bar, title, "sub").setFixedWidth(100)
    edit = QLineEdit(value)
    edit.setReadOnly(True)
    edit.setPlaceholderText("Optional" if image else "Select a folder")
    bar.addWidget(edit, 1)

    def browse():
        if image:
            path, _ = QFileDialog.getOpenFileName(
                dialog, "Reference image", "", "Image (*.png *.jpg *.jpeg)"
            )
        else:
            path = QFileDialog.getExistingDirectory(
                dialog, "Choose ComfyUI " + title.lower(), edit.text()
            )
        if path:
            edit.setText(path)

    button(bar, "Browse", browse, "compact")
    if image:
        button(bar, "Clear", edit.clear, "compact")
    return edit


class FilmSetup(QDialog):
    def __init__(self, parent, settings, frames):
        super().__init__(parent)
        self.setWindowTitle("Local generation")
        self.setFixedWidth(640)
        self.frames = frames
        form = box(self, pad=19, gap=9)
        text(form, "Generate with Wan VACE", "headline")
        text(
            form,
            f"ComfyUI on 127.0.0.1  ·  {frames} frames per shot  ·  832 × 480  ·  16 fps",
            "mint",
        )
        self.fields = {}
        for key, title in [
            ("input_dir", "Input folder"),
            ("output_dir", "Output folder"),
            ("reference", "Reference"),
        ]:
            self.fields[key] = file_field(
                self, form, title, settings.get(key, ""), key == "reference"
            )
        for k, label in [
            ("unet", "VACE model"),
            ("encoder", "Text encoder"),
            ("vae", "VAE"),
            ("lora", "LoRA"),
        ]:
            bar = row(form, 7)
            text(bar, label, "sub").setFixedWidth(100)
            field = QLineEdit(settings.get(k, cinema.MODELS.get(k, "")))
            field.setPlaceholderText("Optional model-only LoRA filename")
            bar.addWidget(field, 1)
            self.fields[k] = field
        bar = row(form, 6)
        text(bar, "Control", "sub")
        self.control = choice(
            bar, {"canny": "Edges", "source": "Source"}, settings.get("control", "canny")
        )
        text(bar, "Steps", "sub")
        self.steps = choice(bar, [20, 25, 30], settings.get("steps", 20))
        text(bar, "Seed", "sub")
        self.seed = QSpinBox()
        self.seed.setRange(0, 2147483647)
        self.seed.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.seed.setValue(settings.get("seed", 42))
        bar.addWidget(self.seed)
        text(
            form,
            "Use a trusted local ComfyUI installation. Studio retains a short source copy, prompts, reference and job history. Stop gameplay first.",
            "small",
            True,
        )
        self.note = text(form, "", "watch", True)
        bar = row(form)
        bar.addStretch()
        button(bar, "Back", self.reject, "compact")
        button(bar, "Generate locally", self.start, "primary", "bolt")

    def start(self):
        try:
            self.options = {key: field.text().strip() for key, field in self.fields.items()}
            self.options.update(
                frames=self.frames,
                steps=self.steps.currentData(),
                control=self.control.currentData(),
                seed=self.seed.value(),
            )
            cinema.validate_setup(self.options)
        except (OSError, ValueError) as exc:
            self.note.setText(str(exc)[:110])
            return
        self.accept()


class Director(QDialog):
    def __init__(self, editor):
        super().__init__(editor.app)
        self.editor = editor
        self.app = editor.app
        self.setWindowTitle("AI director")
        self.resize(855, 548)
        self.directions = {}
        self.thumbs = {}
        self.request = None
        self.action = None
        self.timer = QTimer(self, interval=80)
        self.timer.timeout.connect(self.poll)
        form = box(self, pad=20, gap=12)
        bar = row(form)
        text(bar, "Storyboard", "headline")
        bar.addStretch()
        text(bar, "Look", "sub")
        self.look = choice(bar, list(cinema.LOOKS), "Anime")
        self.length = choice(bar, {49: "3 s shots", 81: "5 s shots"}, 49)
        self.count = choice(
            bar,
            {
                n: f"{n} cuts" if n > 1 else "1 cut"
                for n in range(1, min(10, len(editor.timeline.clips)) + 1)
            },
            min(3, len(editor.timeline.clips)),
        )
        self.subtitle = text(form, "", "sub", True)
        group = row(form, 12)
        self.list = QListWidget()
        self.list.setMinimumWidth(200)
        self.list.setIconSize(QSize(69, 40))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        group.addWidget(self.list, 2)
        detail = panel(group, 12, 8)
        group.setStretch(1, 3)
        self.still = text(detail, "", "poster")
        self.still.setFixedHeight(136)
        self.still.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.still.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        bar = row(detail)
        self.title = text(bar, "", "mint")
        bar.addStretch()
        button(bar, "Reset prompt", self.reset, "ghost")
        self.prompt = QPlainTextEdit()
        self.prompt.setAccessibleName("Shot direction")
        self.prompt.setMinimumHeight(88)
        self.prompt.setMaximumHeight(119)
        detail.addWidget(self.prompt)
        bar = row(detail)
        self.model = QLineEdit(self.app.values.get("ollama_vision", ""))
        self.model.setPlaceholderText("Local Ollama vision model")
        self.model.setMaxLength(130)
        self.model.setToolTip("Use the installed vision model name from ollama list.")
        bar.addWidget(self.model, 1)
        self.picker = ModelPicker(self, bar)
        self.ask = button(bar, "Suggest from frame", self.suggest, "compact", "bolt")
        self.ask.setToolTip("Send this shot’s middle frame and prompt to local Ollama")
        self.note = text(
            form,
            "Models lists local Ollama models. Only Suggest sends a shot to Ollama.",
            "small",
            True,
        )
        bar = row(form, 7)
        button(bar, "Cancel", self.reject, "compact")
        self.jobs = cinema.incomplete()
        if self.jobs:
            self.job = choice(bar, {key: "Job " + key[:8] for key in self.jobs}, self.jobs[0])
            button(bar, "Resume", self.resume, "compact")
        bar.addStretch()
        self.apply = button(bar, "Use cuts", self.use, "compact")
        self.apply.setToolTip(
            "Replace the current sequence with these short cuts. Undo restores the full edit."
        )
        self.generate = button(bar, "Generate film", self.setup, "primary", "bolt")
        self.list.currentRowChanged.connect(self.select)
        self.prompt.textChanged.connect(self.edit)
        for field in (self.look, self.length, self.count):
            field.currentIndexChanged.connect(self.build)
        self.build()

    def build(self):
        old = self.list.currentRow()
        n = self.count.currentData()
        clips = self.editor.timeline.clips[:n]
        try:
            shots = cinema.storyboard(clips, self.length.currentData(), self.look.currentText())
        except ValueError as exc:
            self.note.setText(str(exc))
            self.count.blockSignals(True)
            self.count.setCurrentIndex(len(getattr(self, "shots", [])) - 1)
            self.count.blockSignals(False)
            if not hasattr(self, "shots"):
                raise
            return
        for task in self.thumbs.values():
            task.cancel()
        self.thumbs.clear()
        self.shots = shots
        self.list.blockSignals(True)
        self.list.clear()
        for i, shot in enumerate(shots):
            name = shot.get("label", Path(shot["source"]).name)
            item = QListWidgetItem(
                f"{i + 1:02}   {name[:18]}\n       {shot['start']:.2f} – {shot['end']:.2f} s"
            )
            item.setToolTip(f"{name}\n{shot['source']}")
            self.list.addItem(item)
            clip = shot | {"start": (shot["start"] + shot["end"]) / 2}
            if i not in self.thumbs:
                self.thumbs[i] = self.editor.workers.submit(preview, clip)
        self.list.blockSignals(False)
        self.subtitle.setText(
            f"First {n} of {len(self.editor.timeline.clips)} cuts in sequence order. Each shot centers on the event or midpoint. Review each prompt before generating."
        )
        self.list.setCurrentRow(min(max(old, 0), n - 1))
        self.timer.start()

    def select(self, i):
        if i < 0:
            return
        self.title.setText(f"SHOT  {i + 1:02}   /   {len(self.shots):02}")
        self.prompt.blockSignals(True)
        self.prompt.setPlainText(self.directions.get(i, self.shots[i]["direction"]))
        self.prompt.blockSignals(False)
        self.still.setText("Loading frame…")
        self.picture(i)

    def picture(self, i):
        task = self.thumbs[i]
        if not task.done():
            return
        try:
            pix = QPixmap()
            if not pix.loadFromData(task.result()):
                raise ValueError
            self.list.item(i).setIcon(QIcon(pix))
            if i == self.list.currentRow():
                self.still.setPixmap(
                    pix.scaledToHeight(136, Qt.TransformationMode.SmoothTransformation)
                )
        except Exception:
            if i == self.list.currentRow():
                self.still.setText("Preview unavailable")

    def edit(self):
        self.directions[self.list.currentRow()] = self.prompt.toPlainText().strip()

    def reset(self):
        i = self.list.currentRow()
        c = self.editor.timeline.clips[i].copy()
        c.pop("direction", None)
        clips = self.editor.timeline.clips[: len(self.shots)]
        clips[i] = c
        self.prompt.setPlainText(
            cinema.storyboard(clips, self.length.currentData(), self.look.currentText())[i][
                "direction"
            ]
        )

    def board(self):
        result = []
        for i, shot in enumerate(self.shots):
            direction = self.directions.get(i, shot["direction"])
            if not 1 <= len(direction) <= 1200:
                self.list.setCurrentRow(i)
                self.note.setText("Write a direction between 1 and 1,200 characters.")
                return
            result.append(shot | {"direction": direction})
        return result

    def suggest(self):
        shots = self.board()
        if not shots or self.request:
            return
        model = self.model.text().strip()
        i = self.list.currentRow()
        self.app.update_pref("ollama_vision", model)
        self.request = (
            i,
            shots[i]["direction"],
            self.editor.workers.submit(cinema.suggest, shots[i], model),
        )
        self.note.setText("Waiting for local Ollama. You can continue to edit other shots.")
        self.ask.setEnabled(False)
        self.timer.start()

    def poll(self):
        pending = False
        for i in range(len(self.shots)):
            if self.thumbs[i].done():
                if self.list.item(i).icon().isNull():
                    self.picture(i)
            else:
                pending = True
        if self.request:
            i, original, task = self.request
            if not task.done():
                return
            self.request = None
            self.ask.setEnabled(True)
            try:
                answer = task.result()
                if i >= len(self.shots) or original != self.directions.get(
                    i, self.shots[i]["direction"]
                ):
                    self.note.setText("The shot changed during analysis. Your edits are preserved.")
                else:
                    self.directions[i] = answer
                    self.list.setCurrentRow(i)
                    self.select(i)
                    self.note.setText(
                        "Ollama suggested this direction from one frame. Review the description."
                    )
            except Exception as exc:
                self.note.setText(str(exc)[:170])
        if not pending:
            self.timer.stop()

    def use(self):
        if shots := self.board():
            self.action = ("apply", shots)
            self.accept()

    def setup(self):
        if not (shots := self.board()):
            return
        dialog = FilmSetup(self, self.app.values.get("film", {}), self.length.currentData())
        if dialog.exec():
            settings = dialog.options.copy()
            settings.pop("reference", None)
            if self.app.update_pref("film", settings):
                self.action = ("generate", dict(shots=shots, options=dialog.options))
                self.accept()

    def resume(self):
        self.action = ("generate", dict(resume=self.job.currentData()))
        self.accept()

    def run(self):
        accepted = self.exec()
        self.timer.stop()
        for task in self.thumbs.values():
            task.cancel()
        if self.request:
            self.request[-1].cancel()
        self.deleteLater()
        if not accepted:
            return
        mode, data = self.action
        if mode == "apply":
            tl = self.editor.timeline
            tl.record(self.editor.list.currentRow())
            tl.plan["clips"] = data
            self.editor.rebuild(0)
            self.app.status.setText(
                "Short cuts applied. Save a copy to keep prompts, or undo to restore the original cuts."
            )
            return
        if "shots" in data:
            # Retain reviewed directions even if service validation or generation fails.
            tl = self.editor.timeline
            tl.record(self.editor.list.currentRow())
            for i, shot in enumerate(data["shots"]):
                tl.clips[i] = tl.clips[i] | {"direction": shot["direction"]}
            self.editor.controls()
            if not self.editor.flush_draft():
                return
        app = self.app
        home = self.editor.folder

        def report(msg):
            app.messages.put(("cinema", msg))

        def done(result):
            if app.ready(result):
                app.status.setText("AI film saved in Clip library. Play it here or export a copy.")

        app.run("Film", lambda: cinema.film(home, app.controls, report, **data), done)
