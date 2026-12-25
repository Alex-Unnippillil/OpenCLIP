"""Export options shared by the paused preview and saved edit list."""

from threading import Event

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog

from ..editor.encoding import CODECS, DEVICES, PORTRAIT, check_profile, frame_size
from .widgets import box, button, check, choice, panel, row, text


class OutputSettings(QDialog):
    def __init__(self, editor):
        super().__init__(editor.app)
        self.setWindowTitle("MP4 settings")
        self.setMinimumWidth(510)
        form = box(self, pad=16, gap=9)
        text(form, "MP4 settings", "headline")
        plan = editor.timeline.plan
        size = editor.side.currentData()
        fps = editor.fps.currentData()
        self.summary = text(form, "", "mint", True)
        media = panel(form, 14, 8)
        top = row(media)
        text(top, "Video", "strong")
        top.addStretch()
        self.codec = choice(top, CODECS, plan.get("video_codec", "h264"))
        self.codec.setAccessibleName("Video codec")
        self.device = choice(top, DEVICES, plan.get("encode_on", "auto"))
        self.device.setAccessibleName("Encoding device")
        self.help = text(media, "", "sub", True)
        self.device_help = text(media, "", "small", True)
        probe = row(media)
        self.try_profile = button(probe, "Test settings", self.start_check, "compact", "bolt")
        self.try_profile.setToolTip(
            "Encode and decode two synthetic frames. No recording or download."
        )
        self.result = text(probe, "", "sub", True)
        self.result.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByKeyboard
            | Qt.TextInteractionFlag.TextSelectableByMouse
        )
        probe.setStretchFactor(self.result, 1)
        self.worker = editor.workers
        self.size_short, self.rate = size, fps
        self.poll = QTimer(self, interval=90)
        self.poll.timeout.connect(self.check_done)
        self.pending = None
        self.finished.connect(self.cancel_check)
        self.include = check(
            media,
            "Include a selectable caption track when available",
            plan.get("include_captions", True),
        )
        framing = panel(form, 14, 8)
        bar = row(framing)
        text(bar, "Frame", "strong")
        bar.addStretch()
        self.ratio = choice(bar, ["16:9", "9:16"], editor.ratio.currentText())
        self.ratio.setAccessibleName("Aspect ratio")
        self.portrait = choice(framing, PORTRAIT, plan.get("portrait_fit", "crop"))
        self.portrait.setAccessibleName("Vertical framing")
        self.framing_help = text(framing, "", "sub", True)

        def update():
            self.cancel_check()
            self.result.setText("Check the encoder with two test frames.")
            self.result.setToolTip("")
            ratio = self.ratio.currentText()
            width, height = frame_size(ratio, size)
            audio = "Custom audio mix" if "mix" in plan else "Audio from source"
            self.summary.setText(f"{width} × {height}    ·    {fps} fps    ·    {audio}")
            self.help.setText(
                {
                    "h264": "Best starting point for sharing and broad playback support.",
                    "hevc": "Efficient high-resolution video. Check that the player supports HEVC.",
                    "av1": "Efficient video for newer players. CPU encoding can be slow.",
                }[self.codec.currentData()]
            )
            self.device_help.setText(
                {
                    "auto": "Try NVIDIA, Intel and AMD, then CPU. Auto can restart on CPU if a hardware encoder fails.",
                    "qsv": "Use Intel Quick Sync. Requires an enabled compatible Intel GPU.",
                    "amf": "Use the AMD hardware encoder. Requires a compatible AMD GPU.",
                    "nvenc": "Require NVIDIA hardware. Stop if the encoder test fails.",
                    "cpu": "Use a software encoder and leave the GPU free.",
                }[self.device.currentData()]
            )
            self.portrait.setEnabled(ratio == "9:16")
            self.framing_help.setText(
                "Choose 9:16 for vertical framing options."
                if ratio == "16:9"
                else "Keep the entire game and HUD visible above a soft background."
                if self.portrait.currentData() == "fit"
                else "Use Track on each cut to choose a subject. Untracked cuts use the center."
                if self.portrait.currentData() == "track"
                else "Fill the vertical frame. The sides of a wide recording are cropped."
            )

        for field in (self.codec, self.device, self.ratio, self.portrait):
            field.currentIndexChanged.connect(update)
        update()
        foot = row(form)
        foot.addStretch()
        button(foot, "Cancel", self.reject, "compact")
        button(foot, "Apply settings", self.accept, "primary").setDefault(True)

    def cancel_check(self):
        if self.pending is not None:
            self.stop.set()
            self.pending.cancel()
            self.pending = None
            self.poll.stop()
        self.try_profile.setEnabled(True)

    def start_check(self):
        self.try_profile.setEnabled(False)
        self.result.setText("Testing this video format…")
        self.stop = Event()
        self.pending = self.worker.submit(
            check_profile,
            self.codec.currentData(),
            self.device.currentData(),
            frame_size(self.ratio.currentText(), self.size_short),
            self.rate,
            self.stop,
        )
        self.poll.start()

    def check_done(self):
        if self.pending is None or not self.pending.done():
            return
        self.poll.stop()
        self.try_profile.setEnabled(True)
        try:
            encoder = self.pending.result()
            mode = "Hardware" if encoder.hardware else "CPU"
            message = f"{mode} passed · {encoder.name}"
            self.result.setToolTip("A temporary MP4 was encoded, inspected and decoded.")
        except Exception as exc:
            message = (
                "Test failed. Check the media tools in System or try H.264."
                if self.device.currentData() in ("auto", "cpu")
                else "Test failed. Choose Auto or CPU and test again."
            )
            self.result.setToolTip(str(exc)[:450])
        self.pending = None
        self.result.setText(message)
        self.result.setFocus()
