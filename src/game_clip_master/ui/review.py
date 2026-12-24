"""Temporary full-sequence playback using the exporter's crop, grade and mix."""

from bisect import bisect_right
from itertools import accumulate
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import QDialog, QSizePolicy

from ..editor import save
from ..editor.captions import sequence
from ..editor.render import frame_counts, render
from .playback import Monitor, Scrubber, timecode
from .widgets import box, button, row, text


def build_preview(plan, controls):
    folder = TemporaryDirectory(prefix="gcm-review-", ignore_cleanup_errors=True)
    try:
        source = Path(folder.name) / "preview.json"
        save(source, plan)
        render(
            source, source.with_suffix(".mp4"), 360, codec="h264", device="cpu", controls=controls
        )
        return folder
    except BaseException:
        folder.cleanup()
        raise


def source_point(plan, ms):
    """Map an output frame to a source cut using the exporter's accumulated rounding."""
    clips = plan["clips"]
    fps = plan["output_fps"]
    boundaries = list(accumulate(frame_counts(clips, fps), initial=0))
    frame = max(0, min(boundaries[-1] - 1, ms * fps // 1000))
    index = bisect_right(boundaries, frame) - 1
    source = clips[index]["start"] + (frame - boundaries[index]) / fps
    return index, round(source * 1000)


class Review(QDialog):
    def __init__(self, editor, plan, folder):
        super().__init__(editor.app)
        self.setWindowTitle("Sequence preview")
        self.plan = plan
        self.cues = list(sequence(plan["clips"])) if plan.get("include_captions", True) else []
        self.resize(min(876, editor.app.width() - 60), min(740, editor.app.height() - 72))
        form = box(self, pad=16, gap=8)
        header = row(form)
        title = text(header, plan.get("title") or "Sequence preview", "headline")
        title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        header.setStretchFactor(title, 1)
        title.setToolTip(title.text())
        text(
            header,
            f"{plan['aspect_ratio']}    ·    {plan['output_fps']} fps    ·    360p preview",
            "mint",
        )
        self.screen = Monitor("Opening preview…")
        self.screen.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.screen.setMinimumSize(240, 160)
        self.screen.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.screen.setObjectName("poster")
        form.addWidget(self.screen, 1)
        self.image = None
        self.screen.resized.connect(self.draw)
        self.caption = text(form, "", "strong", True)
        self.caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caption.setVisible(bool(self.cues))
        self.caption.setMinimumHeight(24)
        self.scrub = Scrubber()
        self.scrub.setAccessibleName("Position in exported sequence")
        self.scrub.setToolTip("Seek in the assembled preview")
        self.scrub.setRange(0, 0)
        form.addWidget(self.scrub)
        bar = row(form)
        self.play = button(bar, "Play", self.toggle, "compact")
        self.sound = button(bar, "Mute", self.mute, "compact")
        self.clock = text(bar, "", "sub")
        bar.addStretch()
        button(bar, "Close", self.reject, "compact")
        self.edit = button(bar, "Edit here", self.accept, "primary")
        self.edit.setToolTip("Return to this source frame in the editor")
        self.audio = QAudioOutput(self)
        self.audio.setMuted(editor.transport.muted)
        self.audio.setVolume(0.6)
        self.sound.setText("Unmute" if self.audio.isMuted() else "Mute")
        self.sink = QVideoSink(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoSink(self.sink)
        self.player.durationChanged.connect(self.scrub.setMaximum)
        self.player.positionChanged.connect(self.progress)
        self.player.errorOccurred.connect(self.error)
        self.player.playbackStateChanged.connect(self.play_state)
        self.sink.videoFrameChanged.connect(self.frame)
        self.scrub.sliderPressed.connect(self.player.pause)
        self.scrub.valueChanged.connect(self.player.setPosition)
        play = QShortcut(QKeySequence("Space"), self.scrub, activated=self.toggle)
        play.setContext(Qt.ShortcutContext.WidgetShortcut)
        QShortcut(QKeySequence("K"), self, activated=self.toggle)
        self.scrub.setFocus()
        self.finished.connect(self.release)
        self.player.setSource(QUrl.fromLocalFile(str(Path(folder.name) / "preview.mp4")))
        self.progress(0)
        self.player.play()

    def frame(self, frame):
        if frame.isValid():
            self.image = frame.toImage()
            self.draw()

    def draw(self):
        if self.image and not self.image.isNull():
            self.screen.setPixmap(
                QPixmap.fromImage(self.image).scaled(
                    self.screen.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )

    def error(self, code, description):
        self.screen.setTextFormat(Qt.TextFormat.PlainText)
        self.screen.setText("Preview unavailable. " + description[:130])

    def play_state(self, state):
        self.play.setText("Pause" if state == QMediaPlayer.PlaybackState.PlayingState else "Play")

    def toggle(self):
        if self.player.isPlaying():
            self.player.pause()
        else:
            if self.player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia:
                self.player.setPosition(0)
            self.player.play()

    def mute(self):
        self.audio.setMuted(not self.audio.isMuted())
        self.sound.setText("Unmute" if self.audio.isMuted() else "Mute")

    def progress(self, ms):
        if not self.scrub.isSliderDown():
            self.scrub.blockSignals(True)
            self.scrub.setValue(ms)
            self.scrub.blockSignals(False)
        self.clock.setText(f"{timecode(ms)}  /  {timecode(self.player.duration())}")
        if self.cues:
            second = ms / 1000
            i = bisect_right(self.cues, second, key=lambda cue: cue.start) - 1
            self.caption.setText(self.cues[i].text if i >= 0 and second < self.cues[i].end else "")

    def release(self):
        self.point = source_point(self.plan, self.scrub.value())
        self.player.stop()
        self.player.setSource(QUrl())
