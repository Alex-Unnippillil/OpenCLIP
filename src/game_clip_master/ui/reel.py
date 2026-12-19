"""A non-destructive shortlist with optional, explicit local inference."""

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QDialog, QFileDialog, QLineEdit, QListWidget, QListWidgetItem

from ..controls import Controls
from ..editor import reel
from .model_picker import ModelPicker
from .widgets import box, button, check, choice, panel, row, text


class ReelDialog(QDialog):
    def __init__(self, editor):
        super().__init__(editor.app)
        self.setWindowTitle("AI reel")
        self.resize(867, 562)
        self.editor = editor
        self.clips = editor.timeline.clips.copy()
        self.picks = []
        self.ratings = None
        self.preferred = set()
        self.controls = Controls()
        self.gguf = None
        self.timer = QTimer(self, interval=90)
        self.timer.timeout.connect(self.collect)
        self.finished.connect(self.cancel)
        form = box(self, pad=16, gap=10)
        bar = row(form)
        text(bar, "Build a highlight reel", "headline")
        bar.addStretch()
        duration = sum(c["end"] - c["start"] for c in self.clips)
        text(
            bar,
            f"{len(self.clips)} source cut{'s' if len(self.clips) != 1 else ''}    /    {duration:.1f} s    /    Local only",
            "mint",
        )
        columns = row(form, 12)
        self.columns = columns
        left = panel(columns, 12, 9)
        bar = row(left)
        text(bar, "Limit", "sub")
        self.budget = choice(bar, {n: f"{n} s" for n in (15, 30, 60)}, 15)
        self.budget.setAccessibleName("Maximum reel length")
        text(bar, "Per moment", "sub")
        self.seconds = choice(bar, {n: f"{n} s" for n in (3, 5, 10)}, 5)
        self.seconds.setAccessibleName("Maximum seconds per moment")
        bar.addStretch()
        self.reset = button(bar, "Auto pick", self.populate, "compact")
        self.moments = QListWidget()
        self.moments.setStyleSheet(
            "QListWidget::indicator {width:15px;height:15px;border:1px solid #7687a2;border-radius:4px;}"
            "QListWidget::indicator:checked {background:#74e5cf;border:2px solid #164438;}"
        )
        self.moments.setAccessibleName("Check the moments to include")
        self.moments.setIconSize(QSize(86, 50))
        self.moments.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.moments.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.moments.setSpacing(2)
        self.moments.itemChanged.connect(self.update_selection)
        self.moments.currentRowChanged.connect(self.show_frame)
        left.addWidget(self.moments, 1)
        bar = row(left)
        self.strongest = check(bar, "Strongest first", False, self.update_selection)
        bar.addStretch()
        self.summary = text(bar, "Scanning…", "mint")
        self.budget.currentIndexChanged.connect(self.populate)
        self.seconds.currentIndexChanged.connect(self.change_length)
        right = panel(columns, 12, 8)
        right.parentWidget().setFixedWidth(350)
        self.preview = text(right, "Sampling trimmed cuts…", "poster")
        self.preview.setFixedSize(324, 182)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stamp = text(right, "Select a moment to inspect its frame.", "small", True)
        bar = row(right)
        text(bar, "Local AI", "strong")
        bar.addStretch()
        self.engine = choice(bar, ["Ollama", "llama.cpp"], "Ollama")
        self.engine.setAccessibleName("Local model engine")
        self.rank = button(bar, "Rank", self.request_ratings, "compact", "bolt")
        bar = row(right)
        self.model = QLineEdit(editor.app.values.get("ollama_titles", ""))
        self.model.setPlaceholderText("Installed model")
        self.model.setMaxLength(130)
        bar.addWidget(self.model, 1)
        self.picker = ModelPicker(self, bar)
        self.browse = button(bar, "Choose local GGUF", self.choose_model, "compact")
        self.browse.hide()
        self.context = QLineEdit()
        self.context.setPlaceholderText("Prefer… e.g. team saves in overtime")
        self.context.setMaxLength(150)
        self.context.setToolTip(
            "Auto pick prioritizes exact phrases in labels or enabled captions. Rank also asks your local model."
        )
        right.addWidget(self.context)
        bar = row(right)
        self.speech = check(bar, "Use captions", False)
        self.frames = check(bar, "Vision · use frames", False)
        self.gpu = check(bar, "GPU layers", False)
        self.gpu.hide()
        self.engine.currentIndexChanged.connect(self.change_engine)
        right.addStretch()
        self.note = text(
            form,
            "Checking motion, audio and markers in up to 12 windows. No model runs until you choose Rank.",
            "small",
            True,
        )
        bar = row(form)
        self.message = text(bar, "Apply replaces the sequence. Undo with Ctrl+Z.", "sub", True)
        bar.setStretchFactor(self.message, 1)
        button(bar, "Cancel", self.reject, "compact")
        self.apply = button(bar, "Apply reel", self.confirm, "primary")
        self.busy(True)
        self.phase = "scan"
        self.job = editor.workers.submit(
            reel.scan, self.clips, editor.fps.currentData(), self.controls
        )
        self.timer.start()

    def busy(self, active):
        for i in range(self.columns.count()):
            self.columns.itemAt(i).widget().setEnabled(not active)
        self.apply.setEnabled(not active and bool(self.picks))

    def cancel(self):
        self.controls.stop.set()
        self.timer.stop()
        self.job.cancel()

    def change_engine(self):
        local = self.engine.currentIndex() == 1
        self.model.setVisible(not local)
        self.picker.button.setVisible(not local)
        self.browse.setVisible(local)
        self.frames.setVisible(not local)
        self.gpu.setVisible(local)
        if local:
            self.frames.setChecked(False)
        self.note.setText(
            "Choose a trusted GGUF. Requires llama-cpp-python."
            if local
            else "Only choose frames with an installed vision model."
        )

    def choose_model(self):
        name, _ = QFileDialog.getOpenFileName(self, "Choose a local model", "", "GGUF (*.gguf)")
        if name:
            self.gguf = name
            self.browse.setText("Change local GGUF")
            self.browse.setToolTip(name)

    def request_ratings(self):
        local = self.engine.currentIndex() == 1
        if local and not self.gguf:
            self.note.setText("Choose a GGUF model first.")
            return
        self.phase = "rank"
        self.busy(True)
        self.note.setText("Ranking locally… Cancel closes the review and discards suggestions.")
        self.job = self.editor.workers.submit(
            reel.rate,
            self.clips,
            self.picks,
            self.seconds.currentData(),
            context=self.context.text(),
            model=self.model.text(),
            gguf=self.gguf if local else None,
            transcript=self.speech.isChecked(),
            frames=self.frames.isChecked(),
            gpu=local and self.gpu.isChecked(),
        )
        self.timer.start()

    def collect(self):
        if not self.job.done():
            return
        self.timer.stop()
        try:
            result = self.job.result()
            if self.phase == "scan":
                self.picks = result
                self.note.setText(
                    "Auto pick uses markers, motion and audio. Rank sends event labels, activity and any checked inputs to your local model."
                )
            else:
                self.ratings = result
                self.note.setText(
                    "Auto pick prioritizes exact phrases, then model choices. Check or uncheck any moment to change the reel."
                )
        except Exception as exc:
            self.note.setText(str(exc)[:175])
            if not self.picks:
                self.preview.setText("Scan unavailable")
                self.summary.setText("No moments")
            self.busy(not self.picks)
            if self.picks:
                self.update_selection()
            return
        self.busy(False)
        self.populate()

    def change_length(self):
        if self.ratings is not None:
            self.ratings = None
            self.note.setText(
                "Moment lengths changed. Rank again to include the new caption ranges."
            )
        self.populate()

    def selection(self, include=None):
        return reel.choose(
            self.clips,
            self.picks,
            self.seconds.currentData(),
            self.budget.currentData(),
            self.ratings,
            include,
            self.strongest.isChecked(),
            preferred=self.preferred,
        )

    def populate(self):
        self.preferred = reel.matches(
            self.clips,
            self.picks,
            self.seconds.currentData(),
            self.context.text(),
            self.speech.isChecked(),
        )
        selected = self.selection()
        self.moments.blockSignals(True)
        self.moments.clear()
        for i, pick in enumerate(self.picks):
            pixmap = QPixmap()
            pixmap.loadFromData(pick.jpeg)
            c = reel.trim(self.clips[pick.cut], pick, self.seconds.currentData())
            rating = f"   ·   AI {self.ratings[i]}/9" if self.ratings is not None else ""
            if self.ratings is not None and self.ratings[i] == reel.BEST:
                rating = "   ·   AI pick"
            if i in self.preferred:
                rating += "   ·   Match"
            label = " ".join(pick.label.split())[:25]
            item = QListWidgetItem(
                QIcon(pixmap),
                f"{label}{rating}\nCut {pick.cut + 1}    {c['start']:.2f} – {c['end']:.2f} s",
            )
            item.setCheckState(Qt.CheckState.Checked if i in selected else Qt.CheckState.Unchecked)
            self.moments.addItem(item)
        self.moments.blockSignals(False)
        self.moments.setCurrentRow(next(iter(selected), 0))
        self.update_selection()

    def show_frame(self, index):
        if index < 0:
            return
        pick = self.picks[index]
        pixmap = QPixmap()
        pixmap.loadFromData(pick.jpeg)
        self.preview.setPixmap(
            pixmap.scaled(
                self.preview.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        self.stamp.setText(
            f"Cut {pick.cut + 1}    ·    {pick.peak:.2f} s    ·    Activity {pick.activity:.0%}"
        )

    def update_selection(self):
        include = {
            i
            for i in range(self.moments.count())
            if self.moments.item(i).checkState() == Qt.CheckState.Checked
        }
        self.result_clips = []
        try:
            self.result_clips = list(self.selection(include).values())
            if not self.result_clips:
                raise ValueError("Check at least one moment.")
            self.message.setText("Apply replaces the sequence. Undo with Ctrl+Z.")
        except ValueError as exc:
            self.message.setText(str(exc))
        total = sum(c["end"] - c["start"] for c in self.result_clips)
        self.summary.setText(
            f"{len(include)} of {len(self.picks)} selected"
            + (f"    /    {total:.1f} s" if total else "")
        )
        self.apply.setEnabled(bool(self.result_clips))

    def confirm(self):
        if not self.apply.isEnabled():
            return
        try:
            self.editor.timeline.replace_sequence(self.editor.list.currentRow(), self.result_clips)
        except ValueError as exc:
            self.note.setText(str(exc)[:150])
            return
        self.accept()
