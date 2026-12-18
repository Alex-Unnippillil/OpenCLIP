"""Project mixer. Preview the same native filter graph used by the final export."""

from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QBuffer, QIODevice, Qt, QTimer, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import QDialog, QDoubleSpinBox, QFileDialog, QLineEdit, QSlider, QSpinBox

from ..controls import Controls
from ..editor import save, validate
from ..editor.mixer import EXTERNAL, SOUNDS
from ..editor.render import render
from ..media import probe
from .widgets import box, button, check, choice, panel, row, text


def listen(plan, controls):
    clips = []
    left = 10
    fps = plan["output_fps"]
    for clip in plan["clips"]:
        if left < 1 / fps:
            break
        length = min(clip["end"] - clip["start"], left)
        clips.append(clip | dict(end=clip["start"] + length))
        left -= length
    with TemporaryDirectory() as folder:
        path = Path(folder) / "test.json"
        dest = path.with_suffix(".mp4")
        save(path, plan | dict(clips=clips, include_captions=False))
        render(path, dest, 144, codec="h264", device="cpu", controls=controls)
        if not probe(dest).audio:
            raise ValueError("This mix is silent. Raise a level or add an audio file.")
        return dest.read_bytes()


class Mixer(QDialog):
    def __init__(self, editor):
        super().__init__(editor.app)
        self.editor = editor
        self.setWindowTitle("Audio mixer")
        self.setFixedWidth(764)
        form = box(self, pad=16, gap=9)
        header = row(form)
        text(header, "Audio mixer", "headline")
        header.addStretch()
        text(header, "Across the whole sequence   ·   0% mutes a lane", "small")
        mix = editor.timeline.plan.get("mix", {})
        self.levels = {}
        self.faders = {}
        self.tracks = {}
        self.files = {}
        self.delays = {}

        def volume(bar, key, default):
            label = QSpinBox()
            label.setRange(0, 200)
            label.setSuffix(" %")
            label.setValue(mix.get(key, {}).get("volume", default))
            label.setAccessibleName(f"{key} volume")
            label.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            label.setFixedWidth(76)
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setAccessibleName(f"{key} gain")
            slider.setRange(0, 200)
            slider.setValue(label.value())
            slider.setMinimumWidth(76)
            slider.setPageStep(5)
            slider.setToolTip("Drag to adjust volume. The center is 100%.")
            slider.valueChanged.connect(label.setValue)
            label.valueChanged.connect(slider.setValue)
            self.faders[key] = slider
            bar.addWidget(slider, 2 if key not in EXTERNAL else 0)
            bar.addWidget(label)
            self.levels[key] = label

        sources = panel(form, 12, 7)
        text(sources, "Recording tracks", "strong")
        for key, title in (("game", "Game"), ("mic", "Microphone")):
            bar = row(sources)
            text(bar, title).setMinimumWidth(105)
            values = {i: f"Audio track {i + 1}" for i in range(16)}
            if key == "mic":
                values = {-1: "Off"} | values
            self.tracks[key] = choice(bar, values, mix.get(key, {}).get("stream", min(values)))
            self.tracks[key].setAccessibleName(title + " stream")
            self.tracks[key].setMinimumWidth(155)
            volume(bar, key, 100)
        self.summary = text(sources, "Checking audio on this cut…", "small", True)
        overlays = panel(form, 12, 7)
        text(overlays, "Local audio files    ·    Start time in seconds    ·    Volume", "small")
        for key, title in (("music", "Music"), ("voice", "Voiceover")):
            bar = row(overlays, 5)
            text(bar, title, "strong").setMinimumWidth(79)
            path = QLineEdit(mix.get(key, {}).get("source", ""))
            path.setPlaceholderText("No audio file")
            path.setReadOnly(True)
            path.setToolTip(path.text())
            self.files[key] = path
            path.setMinimumWidth(120)
            bar.addWidget(path, 1)
            button(bar, "Browse", lambda k=key: self.browse(k), "compact")
            button(bar, "Clear", lambda k=key: self.set_file(k, ""), "ghost")
            delay = QDoubleSpinBox()
            delay.setRange(0, 86400)
            delay.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
            delay.setMinimumWidth(93)
            delay.setDecimals(3)
            delay.setSuffix(" s")
            delay.setValue(mix.get(key, {}).get("delay_ms", 0) / 1000)
            delay.setAccessibleName(title + " start in seconds")
            delay.setToolTip("Start time on the assembled sequence")
            self.delays[key] = delay
            bar.addWidget(delay)
            volume(bar, key, 25 if key == "music" else 100)
        bar = row(overlays)
        self.loop = check(bar, "Loop music", mix.get("loop", True))
        self.duck = check(bar, "Lower game and music during speech", mix.get("duck", True))
        self.isolate = check(
            form, "Isolate speech on the mic and voiceover", mix.get("isolate", False)
        )
        text(
            form,
            "With no separate voice, isolation uses center audio from the game track. It can retain central effects. A separate mic gives the cleanest result.",
            "small",
            True,
        )
        self.status = text(
            form,
            "Preview the first ten seconds with these settings. Normal playback uses source audio.",
            "mint",
            True,
        )
        bar = row(form)
        self.play = button(bar, "Preview mix", self.preview, "compact")
        button(bar, "Stop", self.stop, "ghost")
        bar.addStretch()
        button(bar, "Cancel", self.reject, "compact")
        button(bar, "Apply mix", self.apply, "primary")
        self.player = QMediaPlayer(self)
        self.speaker = QAudioOutput(self)
        self.speaker.setVolume(0.6)
        self.player.setAudioOutput(self.speaker)
        self.player.errorOccurred.connect(
            lambda: self.status.setText(self.player.errorString()[:130])
        )
        self.buffer = QBuffer(self)
        self.controls = Controls()
        self.task = None
        self.timer = QTimer(self, interval=100)
        self.timer.timeout.connect(self.poll)
        self.finished.connect(self.stop)
        self.finished.connect(self.timer.stop)
        self.info = editor.app.executor.submit(probe, editor.current()["source"])
        self.timer.start()

    def set_file(self, key, value):
        self.files[key].setText(value)
        self.files[key].setToolTip(value)

    def browse(self, key):
        filters = "Audio (" + " ".join("*" + ext for ext in sorted(SOUNDS)) + ")"
        path, _ = QFileDialog.getOpenFileName(self, "Select local audio", "", filters)
        if path:
            self.set_file(key, path)

    def settings(self):
        mix = dict(
            loop=self.loop.isChecked(), duck=self.duck.isChecked(), isolate=self.isolate.isChecked()
        )
        for key, control in self.tracks.items():
            if control.currentData() >= 0:
                mix[key] = dict(stream=control.currentData(), volume=self.levels[key].value())
        for key in EXTERNAL:
            if path := self.files[key].text():
                mix[key] = dict(
                    source=path,
                    delay_ms=round(self.delays[key].value() * 1000),
                    volume=self.levels[key].value(),
                )
        return validate(self.editor.timeline.plan | dict(mix=mix))

    def apply(self):
        try:
            self.mix = self.settings()["mix"]
            self.accept()
        except ValueError as exc:
            self.status.setText(str(exc)[:160])

    def stop(self):
        self.controls.stop.set()
        self.player.stop()
        self.player.setSource(QUrl())
        self.buffer.close()

    def preview(self):
        self.stop()
        try:
            plan = self.settings()
        except ValueError as exc:
            self.status.setText(str(exc)[:160])
            return
        self.controls = Controls()
        self.task = self.editor.app.executor.submit(listen, plan, self.controls)
        self.play.setEnabled(False)
        self.status.setText("Preparing a short local mix…")
        self.timer.start()

    def poll(self):
        if self.info and self.info.done():
            try:
                count = self.info.result().audio_count
                if count:
                    for combo in self.tracks.values():
                        for i in range(combo.count()):
                            if combo.itemData(i) >= count:
                                combo.model().item(i).setEnabled(False)
                    if count == 1 and self.tracks["mic"].currentData() == -1:
                        self.tracks["mic"].setToolTip(
                            "This recording has one stream. Mute Game to use it as your mic."
                        )
                self.summary.setText(
                    f"Selected recording has {count} audio track{'s' if count != 1 else ''}. Stream numbers apply to every cut."
                )
            except Exception:
                self.summary.setText("Could not inspect the selected recording.")
            self.info = None
        if self.task and self.task.done():
            try:
                if self.controls.stop.is_set():
                    self.status.setText("Preview stopped.")
                else:
                    self.buffer.setData(self.task.result())
                    self.buffer.open(QIODevice.OpenModeFlag.ReadOnly)
                    self.player.setSourceDevice(self.buffer, QUrl("preview.mp4"))
                    self.player.play()
                    self.status.setText(
                        "Preview of the first ten seconds. Preview again after changing levels."
                    )
            except Exception as exc:
                self.status.setText(str(exc)[:180])
            self.task = None
            self.play.setEnabled(True)
        if not self.task and not self.info:
            self.timer.stop()
