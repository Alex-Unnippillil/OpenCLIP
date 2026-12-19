"""Export options shared by the paused preview and saved edit list."""

from PySide6.QtWidgets import QDialog

from ..editor.encoding import CODECS, DEVICES, PORTRAIT, frame_size
from .widgets import box, button, check, choice, panel, row, text


class OutputSettings(QDialog):
    def __init__(self, editor):
        super().__init__(editor.app)
        self.setWindowTitle("MP4 settings")
        self.setFixedWidth(485)
        form = box(self, pad=18, gap=12)
        text(form, "MP4 settings", "headline")
        plan = editor.timeline.plan
        size = editor.side.currentData()
        fps = editor.fps.currentData()
        self.summary = text(form, "", "mint")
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
                    "auto": "Test NVIDIA, Intel and AMD in order, then use the CPU if needed.",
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
