"""Cut-aware native playback. Paused frames use the same framing and grade as export."""

from bisect import bisect_right
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import QLabel, QSizePolicy, QSlider, QWidget

from ..editor.captions import at, sequence
from ..media import VIDEO, local_path
from .art import MINT
from .widgets import button, row, text


def timecode(ms):
    seconds, part = divmod(ms, 1000)
    return f"{seconds // 60:02}:{seconds % 60:02}.{part:03}"


class Scrubber(QSlider):
    marker = None

    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.setFixedHeight(24)
        self.setAccessibleName("Position within selected cut")
        self.setToolTip("Seek within this cut. The gold tick marks the detected moment.")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSingleStep(50)
        self.setPageStep(500)

    def point(self, value):
        return round(
            7
            + (self.width() - 14)
            * (value - self.minimum())
            / max(1, self.maximum() - self.minimum())
        )

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            x = self.point(self.value())
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#353e55"))
            p.drawRoundedRect(7, 9, self.width() - 14, 6, 3, 3)
            p.setBrush(QColor(MINT))
            p.drawRoundedRect(7, 9, x - 7, 6, 3, 3)
            if self.marker is not None and self.minimum() <= self.marker <= self.maximum():
                p.fillRect(self.point(self.marker) - 1, 3, 3, 18, QColor("#ffbf74"))
            p.setBrush(QColor("#f3fffc"))
            p.drawEllipse(x - 6, 6, 12, 12)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setSliderDown(True)
            self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            f = (event.position().x() - 7) / max(1, self.width() - 14)
            self.setValue(round(self.minimum() + f * (self.maximum() - self.minimum())))

    def mouseReleaseEvent(self, event):
        self.setSliderDown(False)


class Monitor(QLabel):
    resized = Signal()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resized.emit()


class Transport:
    def __init__(self, editor, layout):
        self.editor = editor
        self.app = editor.app
        self.player = QMediaPlayer(self.app)
        self.audio = QAudioOutput(self.app)
        self.player.setAudioOutput(self.audio)
        self.sink = QVideoSink(self.app)
        self.sink.videoFrameChanged.connect(self.frame)
        self.player.setVideoSink(self.sink)
        self.player.positionChanged.connect(self.progress)
        self.player.mediaStatusChanged.connect(self.status)
        self.player.errorOccurred.connect(self.error)
        self.playing = False
        self.last = None
        self.seek_target = None
        self.debounce = QTimer(self.app, singleShot=True, interval=85)
        self.debounce.timeout.connect(editor.request_frame)
        self.poster = Monitor("Open a recording to preview it")
        self.poster.setObjectName("poster")
        self.poster.setTextFormat(Qt.TextFormat.PlainText)
        self.poster.resized.connect(self.resize_frame)
        layout.addWidget(self.poster)
        self.poster.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.poster.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.poster.setMinimumSize(260, 175)
        self.subtitle = QLabel(self.poster)
        self.subtitle.setTextFormat(Qt.TextFormat.PlainText)
        self.subtitle.setWordWrap(True)
        self.subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.subtitle.setStyleSheet(
            "background:rgba(4,8,16,205);color:white;padding:3px 8px;border-radius:5px;font-weight:600;"
        )
        self.subtitle.hide()
        layout.setStretchFactor(self.poster, 1)
        self.scrub = Scrubber()
        layout.addWidget(self.scrub)
        self.scrub.valueChanged.connect(self.seek)
        self.scrub.sliderPressed.connect(self.pause)
        bar = row(layout, 5)
        self.play = button(bar, "Play", self.toggle, "compact", "play")
        self.play.setToolTip("Play from here through the sequence (Space)")
        self.sound = button(bar, "Mute", self.mute, "compact")
        self.time = text(bar, "00:00.000", "strong")
        bar.addStretch()
        self.mode = text(bar, "", "small")
        self.mode.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bar.setStretchFactor(self.mode, 1)
        self.mode.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.jump = button(bar, "Event", self.to_event, "compact")
        self.jump.setToolTip("Jump to the detected moment")
        self.jump.hide()

    def set_clip(self, c, position=None):
        self.pause(False)
        self.player.stop()
        self.player.setSource(QUrl())
        self.last = None
        start, end = round(c["start"] * 1000), round(c["end"] * 1000)
        self.scrub.blockSignals(True)
        self.scrub.setRange(start, max(start, end - 1))
        self.scrub.marker = round(c["moment"] * 1000) if "moment" in c else None
        self.jump.setVisible("moment" in c and c["start"] <= c["moment"] < c["end"])
        self.scrub.blockSignals(False)
        self.display(start if position is None else position)
        self.mode.setText(
            "Graded still" if self.editor.style.currentText() != "Auto" else "Preview"
        )

    def display(self, ms):
        self.scrub.blockSignals(True)
        self.scrub.setValue(ms)
        self.scrub.blockSignals(False)
        self.time.setText(timecode(self.scrub.value()))
        self.show_caption()
        self.editor.sequence.update()

    def show_caption(self):
        clip = self.editor.current()
        line = at(clip, self.scrub.value() / 1000) if clip else ""
        if not line:
            self.subtitle.hide()
            return
        self.subtitle.setText(line)
        width = min(
            int(self.poster.width() * 0.90),
            self.subtitle.fontMetrics().horizontalAdvance(line) + 32,
        )
        height = min(self.poster.height() - 12, max(28, self.subtitle.heightForWidth(width)))
        self.subtitle.setGeometry(
            (self.poster.width() - width) // 2, self.poster.height() - height - 10, width, height
        )
        self.subtitle.show()

    def mute(self):
        self.audio.setMuted(not self.audio.isMuted())
        self.sound.setText("Unmute" if self.audio.isMuted() else "Mute")

    def to_event(self):
        if self.scrub.marker is not None:
            self.scrub.setValue(self.scrub.marker)

    def seek(self, ms):
        self.pause(False)
        self.display(ms)
        self.debounce.start()

    def pause(self, refresh=True):
        was_playing = self.playing
        self.playing = False
        self.seek_target = None
        self.debounce.stop()
        if was_playing:
            self.player.pause()
        self.play.setText("Play")
        self.mode.setText(
            "Graded still" if self.editor.style.currentText() != "Auto" else "Preview"
        )
        if refresh and was_playing:
            self.editor.request_frame()

    def toggle(self):
        c = self.editor.current()
        if not c or self.app.busy:
            return
        if self.playing:
            self.pause()
            return
        try:
            path = local_path(local_path(c["source"]).resolve(strict=True))
            if path.suffix.lower() not in VIDEO or not path.is_file():
                raise ValueError("Choose a local recording.")
        except (OSError, ValueError) as exc:
            self.app.status.setText(str(exc))
            return
        self.debounce.stop()
        self.editor.cancel_still()
        self.playing = True
        self.play.setText("Pause")
        self.mode.setText("Source playback")
        self.seek_target = self.scrub.value()
        if self.seek_target >= self.scrub.maximum() - 20:
            self.seek_target = self.scrub.minimum()
        url = QUrl.fromLocalFile(str(path))
        if self.player.source() != url:
            self.player.setSource(url)
        else:
            self.start()

    def start(self):
        if self.playing and self.seek_target is not None:
            target = self.seek_target
            self.seek_target = None
            self.player.setPosition(target)
            self.player.play()

    def status(self, status):
        if status == QMediaPlayer.MediaStatus.LoadedMedia:
            self.start()
        elif self.playing and status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.advance()

    def error(self, code, description):
        if self.playing:
            self.pause()
            self.app.status.setText("Cannot play this recording. " + description[:115])

    def frame(self, frame):
        if self.playing and frame.isValid() and self.seek_target is None:
            image = frame.toImage()
            if not image.isNull():
                self.show(QPixmap.fromImage(image))

    def resize_frame(self):
        if self.last is not None and not self.playing:
            QTimer.singleShot(0, self.fit)

    def show(self, pix):
        self.last = pix
        self.fit()

    def fit(self):
        pix = self.last
        if pix is None:
            return
        self.poster.setPixmap(
            pix.scaled(
                self.poster.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        self.show_caption()

    def progress(self, ms):
        if self.playing and self.seek_target is None:
            if ms > self.scrub.maximum():
                self.advance()
            else:
                self.display(ms)

    def advance(self):
        self.pause(False)
        self.display(self.scrub.maximum())
        if self.editor.list.currentRow() + 1 < self.editor.list.count():
            self.editor.list.setCurrentRow(self.editor.list.currentRow() + 1)
            self.toggle()
        else:
            self.editor.request_frame()

    def close(self):
        self.pause(False)
        self.player.stop()
        self.player.setSource(QUrl())
        self.last = None


class SequenceMap(QWidget):
    """Seek in export time even when cuts come from different recordings."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setFixedHeight(62)
        self.setAccessibleName("Sequence in export order")
        self.setToolTip(
            "Click anywhere to select a cut and seek to its position in the final video."
        )
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hide()
        self.times = []

    def rebuild(self):
        self.times = [0.0]
        for c in self.editor.timeline.clips:
            self.times.append(self.times[-1] + c["end"] - c["start"])
        self.cues = list(sequence(self.editor.timeline.clips))
        self.show()
        self.update()

    def paintEvent(self, event):
        if not self.times or not (clip := self.editor.current()):
            return
        selected = self.editor.list.currentRow()
        scale = (self.width() - 4) / self.times[-1]
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            font = p.font()
            font.setPixelSize(11)
            p.setFont(font)
            for tick in range(6):
                x = round((self.width() - 4) * tick / 5) + 2
                t = self.times[-1] * tick / 5
                p.setPen(QColor("#a8b3c9"))
                label = f"{int(t // 60):02}:{t % 60:04.1f}"
                p.drawText(
                    min(x, self.width() - p.fontMetrics().horizontalAdvance(label)), 12, label
                )
                p.fillRect(x, 16, 1, 4, QColor("#6c7890"))
            for i, c in enumerate(self.editor.timeline.clips):
                x = round(self.times[i] * scale) + 2
                w = max(1, round(self.times[i + 1] * scale) + 2 - x - 3)
                active = i == selected
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#28665f" if active else ("#313552" if i % 2 else "#26334d")))
                p.drawRoundedRect(x, 23, w, 34, 5, 5)
                p.fillRect(x + 2, 24, max(0, w - 4), 2, QColor(MINT if active else "#9b93dc"))
                if w > 32:
                    p.setPen(QColor("#ddfdf7" if active else "#d7deed"))
                    label = f"{i + 1:02}    " + c.get("label", Path(c["source"]).name)
                    p.drawText(
                        x + 8,
                        45,
                        p.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, w - 16),
                    )
            for cue in self.cues:
                p.fillRect(
                    2 + round(cue.start * scale),
                    58,
                    max(1, round((cue.end - cue.start) * scale) - 1),
                    3,
                    QColor("#ffc56a"),
                )
            time = self.times[selected] + self.editor.transport.scrub.value() / 1000 - clip["start"]
            pos = max(2, min(self.width() - 2, 2 + round(time * scale)))
            p.fillRect(pos - 1, 17, 2, 45, QColor("white"))
            p.fillRect(pos - 4, 17, 8, 4, QColor("white"))

    def mousePressEvent(self, event):
        if not self.times or event.button() != Qt.MouseButton.LeftButton:
            return
        seconds = max(0, (event.position().x() - 2) / (self.width() - 4)) * self.times[-1]
        index = min(len(self.times) - 2, bisect_right(self.times, seconds) - 1)
        self.editor.transport.pause()
        self.editor.list.setCurrentRow(index)
        self.editor.transport.scrub.setValue(
            round(1000 * (self.editor.current()["start"] + seconds - self.times[index]))
        )
