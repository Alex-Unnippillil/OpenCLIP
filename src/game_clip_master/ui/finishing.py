"""One optional local inference pass, followed by editable decisions."""

from pathlib import Path
from threading import Event
from uuid import uuid4

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import QDialog, QFileDialog, QLineEdit, QPlainTextEdit

from ..editor.finishing import (
    LIMIT,
    LOOKS,
    TRANSITIONS,
    candidates,
    save_thumbnail,
    suggest,
    thumbnail,
)
from ..editor.titles import outline
from .model_picker import ModelPicker
from .widgets import box, button, check, choice, panel, row, text


class FinishDialog(QDialog):
    def __init__(self, editor):
        super().__init__(editor.app)
        self.editor = editor
        self.setWindowTitle("Finish highlights")
        self.resize(900, 565)
        plan = editor.timeline.plan
        self.clips = plan["clips"].copy()
        self.options = []
        self.package = None
        self.selected = 0
        self.buttons = []
        self.joins = [c.get("transition", "cut") for c in self.clips]
        self.gguf = None
        self.stop = Event()
        self.timer = QTimer(self, interval=90)
        self.timer.timeout.connect(self.collect)
        self.redraw = QTimer(self, interval=120, singleShot=True)
        self.redraw.timeout.connect(self.paint_cover)
        self.finished.connect(self.cancel)
        form = box(self, pad=16, gap=10)
        bar = row(form)
        text(bar, "Finish highlights", "headline")
        bar.addStretch()
        text(
            bar,
            f"{len(self.clips)} cut{'s' if len(self.clips) != 1 else ''}    /    {editor.ratio.currentText()}    /    Local only",
            "mint",
        )
        columns = row(form, 12)
        left = panel(columns, 12, 9)
        left.parentWidget().setFixedWidth(400)
        bar = row(left)
        text(bar, "Thumbnail", "strong")
        bar.addStretch()
        self.stamp = text(bar, "", "small")
        self.canvas = text(left, "Finding clear frames…", "poster")
        self.canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.canvas.setFixedSize(374, 210)
        self.strip = row(left, 6)
        self.headline = QLineEdit(plan.get("title") or outline(self.clips)["title"])
        self.headline.setMaxLength(42)
        self.headline.setPlaceholderText("Thumbnail headline")
        self.headline.setAccessibleName("Thumbnail headline")
        left.addWidget(self.headline)
        bar = row(left)
        self.look = choice(bar, LOOKS, "mint")
        self.look.setAccessibleName("Thumbnail style")
        self.headline.textChanged.connect(lambda: self.redraw.start())
        self.look.currentIndexChanged.connect(self.paint_cover)
        bar.addStretch()
        self.save_image = button(bar, "Save thumbnail", self.export, "compact")
        self.save_image.setEnabled(False)
        left.addStretch()
        right = panel(columns, 12, 8)
        bar = row(right)
        text(bar, "Local model", "strong")
        bar.addStretch()
        self.engine = choice(bar, ["Ollama", "llama.cpp"], "Ollama")
        self.generate = button(bar, "Suggest", self.draft, "compact", "bolt")
        self.generate.setEnabled(False)
        bar = row(right)
        self.model = QLineEdit(editor.app.values.get("ollama_titles", ""))
        self.model.setPlaceholderText("Installed model")
        self.model.setMaxLength(130)
        bar.addWidget(self.model, 1)
        self.picker = ModelPicker(self, bar)
        self.browse = button(bar, "Choose local GGUF", self.choose, "compact")
        self.browse.hide()
        self.engine.currentIndexChanged.connect(self.change_engine)
        self.context = QLineEdit()
        self.context.setPlaceholderText("Game or moment, e.g. overtime comeback")
        self.context.setMaxLength(220)
        right.addWidget(self.context)
        bar = row(right, 8)
        self.speech = check(bar, "Use captions", False)
        self.frames = check(bar, "Vision model · use frames", False)
        self.gpu = check(bar, "GPU layers", False)
        self.gpu.setToolTip("Request full model offload with a GPU-enabled llama.cpp build.")
        self.gpu.hide()
        text(right, "MP4 title and description", "strong")
        self.title = QLineEdit(plan.get("title", ""))
        self.title.setMaxLength(100)
        self.title.setPlaceholderText("Title")
        right.addWidget(self.title)
        self.description = QPlainTextEdit(plan.get("description", ""))
        self.description.setPlaceholderText("Description")
        self.description.setMinimumHeight(62)
        self.description.setMaximumHeight(94)
        right.addWidget(self.description, 1)
        text(right, "Transitions", "strong")
        if len(self.clips) > 1:
            bar = row(right, 6)
            self.join = choice(
                bar,
                {i: f"{i}  →  {i + 1}" for i in range(1, len(self.clips))},
                max(1, editor.list.currentRow()),
            )
            self.join.setAccessibleName("Cut boundary")
            self.effect = choice(
                bar, TRANSITIONS, self.joins[self.join.currentData()], self.set_effect
            )
            self.effect.setAccessibleName("Transition type")
            self.join.currentIndexChanged.connect(self.show_effect)
            button(bar, "Set all", self.all_effects, "compact")
        else:
            text(right, "Split or add a cut to use transitions.", "small", True)
        self.note = text(
            form,
            "Reading at most six frames. No model runs until you choose Suggest.",
            "small",
            True,
        )
        bar = row(form)
        hint = text(
            bar,
            "Package includes MP4, cover, available post text and enabled captions.",
            "sub",
            True,
        )
        bar.setStretchFactor(hint, 1)
        button(bar, "Cancel", self.reject, "compact")
        self.apply = button(bar, "Apply edit", self.confirm, "compact")
        self.bundle = button(bar, "Apply + export package", self.pack, "primary", "share")
        self.bundle.setEnabled(False)
        self.bundle.setToolTip(
            "Choose a parent folder. Save to a new subfolder. Nothing is uploaded."
        )
        self.inputs = right.parentWidget()
        self.phase = "frames"
        self.job = editor.workers.submit(
            candidates,
            self.clips,
            editor.style.currentText(),
            editor.ratio.currentText(),
            plan.get("portrait_fit", "crop"),
            editor.list.currentRow(),
            editor.transport.scrub.value() / 1000,
            self.stop,
        )
        self.timer.start()

    def cancel(self):
        self.stop.set()
        self.timer.stop()
        self.redraw.stop()
        self.job.cancel()

    def show_effect(self):
        self.effect.setCurrentIndex(self.effect.findData(self.joins[self.join.currentData()]))

    def set_effect(self, value):
        self.joins[self.join.currentData()] = value

    def all_effects(self):
        self.joins[1:] = [self.effect.currentData()] * (len(self.clips) - 1)
        self.note.setText(f"{self.effect.currentText()} applied to all boundaries in this draft.")

    def change_engine(self):
        gguf = self.engine.currentIndex() == 1
        self.model.setVisible(not gguf)
        self.picker.button.setVisible(not gguf)
        self.browse.setVisible(gguf)
        self.frames.setVisible(not gguf)
        self.gpu.setVisible(gguf)
        self.frames.setEnabled(not gguf and bool(self.options))
        if gguf:
            self.frames.setChecked(False)
        self.note.setText(
            "Choose a trusted local GGUF. Requires llama-cpp-python."
            if gguf
            else "Choose a local Ollama model. Only a vision model can see frames."
        )

    def choose(self):
        name, _ = QFileDialog.getOpenFileName(self, "Choose local model", "", "GGUF (*.gguf)")
        if name:
            self.gguf = name
            self.browse.setText("Change local GGUF")
            self.browse.setToolTip(name)

    def select(self, index):
        self.selected = index
        for i, b in enumerate(self.buttons):
            b.setChecked(i == index)
        self.paint_cover()

    def image(self):
        return thumbnail(self.options[self.selected], self.headline.text(), self.look.currentData())

    def paint_cover(self):
        if not self.options:
            return
        frame = self.options[self.selected]
        self.stamp.setText(f"Cut {frame.cut + 1}    ·    {frame.time:.2f} s")
        image = self.image()
        rgb = image.tobytes()
        pixmap = QPixmap.fromImage(
            QImage(rgb, image.width, image.height, image.width * 3, QImage.Format.Format_RGB888)
        )
        self.canvas.setPixmap(
            pixmap.scaled(
                self.canvas.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def export(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save new thumbnail", "Highlight.png", "PNG (*.png);;JPEG (*.jpg *.jpeg)"
        )
        if path:
            try:
                save_thumbnail(path, self.image())
                self.note.setText("Thumbnail saved. Your video is unchanged.")
            except (ValueError, OSError) as exc:
                self.note.setText(str(exc)[:150])

    def draft(self):
        local = self.engine.currentIndex() == 1
        if local and not self.gguf:
            self.note.setText("Choose a GGUF model first.")
            return
        self.phase = "draft"
        self.inputs.setEnabled(False)
        self.headline.setEnabled(False)
        self.apply.setEnabled(False)
        self.bundle.setEnabled(False)
        self.save_image.setEnabled(False)
        self.note.setText("Drafting locally… Cancel closes the review and discards suggestions.")
        self.job = self.editor.workers.submit(
            suggest,
            self.clips,
            self.options,
            context=self.context.text(),
            model=self.model.text(),
            gguf=self.gguf if local else None,
            frames=self.frames.isChecked(),
            transcript=self.speech.isChecked(),
            gpu=local and self.gpu.isChecked(),
        )
        self.timer.start()

    def collect(self):
        if not self.job.done():
            return
        self.timer.stop()
        self.inputs.setEnabled(True)
        self.headline.setEnabled(True)
        self.apply.setEnabled(True)
        self.generate.setEnabled(True)
        try:
            result = self.job.result()
            if self.phase == "frames":
                self.options = result
                for i, frame in enumerate(self.options):
                    b = button(self.strip, "", lambda n=i: self.select(n), "compact")
                    b.setCheckable(True)
                    b.setFixedSize(88, 54)
                    b.setStyleSheet(
                        "QPushButton {padding:2px;} QPushButton:checked {border:2px solid #74e5cf;}"
                    )
                    pix = QPixmap()
                    pix.loadFromData(frame.png)
                    b.setIcon(QIcon(pix))
                    b.setIconSize(QSize(80, 46))
                    b.setToolTip(f"Cut {frame.cut + 1} at {frame.time:.2f} seconds")
                    b.setAccessibleName(b.toolTip())
                    self.buttons.append(b)
                if not self.options:
                    raise ValueError("No readable thumbnail frame. Check the source and trim.")
                self.frames.setEnabled(self.engine.currentIndex() == 0)
                self.select(max(range(len(result)), key=lambda i: result[i].score))
                self.note.setText(
                    "Ranked by sharpness, contrast and markers. Suggest uses local AI and optional captions or frames."
                )
            else:
                self.title.setText(result["title"])
                self.description.setPlainText(result["description"])
                self.headline.setText(result["headline"])
                self.joins[1 : LIMIT + 1] = result["transitions"][1 : LIMIT + 1]
                if len(self.clips) > 1:
                    self.show_effect()
                if result["cover"] is not None:
                    self.select(result["cover"])
                self.note.setText(
                    "AI draft ready. Check the wording and each transition. "
                    + (
                        "Only the first 12 boundaries were suggested."
                        if len(self.clips) > LIMIT + 1
                        else ""
                    )
                )
        except Exception as exc:
            self.note.setText(str(exc)[:185])
            if not self.options:
                self.canvas.setText("Frame unavailable")
                self.frames.setChecked(False)
                self.frames.setEnabled(False)
        self.save_image.setEnabled(bool(self.options))
        self.bundle.setEnabled(bool(self.options))

    def pack(self):
        if not self.bundle.isEnabled():
            return
        directory = QFileDialog.getExistingDirectory(
            self, "Save a new highlight package inside…", str(self.editor.folder)
        )
        if not directory:
            return
        self.confirm((Path(directory) / f"Highlights-{uuid4().hex[:10]}", self.image()))

    def confirm(self, package=None):
        if not self.apply.isEnabled():
            return
        try:
            self.editor.timeline.finish_edit(
                self.editor.list.currentRow(),
                self.joins,
                self.title.text().strip(),
                self.description.toPlainText().strip(),
            )
        except ValueError as exc:
            self.note.setText(str(exc)[:165])
            return
        self.package = package
        self.accept()
