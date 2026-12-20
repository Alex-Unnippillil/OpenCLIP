"""Cut tools share the existing editor worker, progress, cancellation and undo stack."""

from functools import partial
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QWidget,
)

from ..editor.drafts import CORNERS, export
from ..editor.rules import Rules, scan, search
from ..media import local_path
from ..vision.models import inventory
from .widgets import box, button, check, choice, panel, row, text

FORMATS = {
    "copy": (
        "Lossless MKV",
        "Snap outwards to keyframes. Preserve every recorded audio track. Check the extra footage before sharing.",
    ),
    "handoff": (
        "Editor handoff",
        "FCPXML, CSV, chapters, project JSON and available subtitles. CMX EDL at 24, 25 or 30 fps. Keep original media in place.",
    ),
    "stack": (
        "Facecam short",
        "720 × 1280 MP4. Camera on top, gameplay below. Existing Track points guide the action.",
    ),
    "proxy": (
        "Review copy",
        "Small 640 × 360 MP4s for review. The timeline continues to use the originals.",
    ),
}


def number(bar, name, lo, hi, value, step=1, suffix=""):
    w = QDoubleSpinBox()
    w.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
    w.setAccessibleName(name)
    w.setToolTip(name)
    w.setDecimals(2 if step < 1 else 0)
    w.setRange(lo, hi)
    w.setValue(value)
    w.setSuffix(suffix)
    w.setSingleStep(step)
    bar.addWidget(w)
    return w


def field(bar, title):
    w = QLineEdit()
    w.setPlaceholderText(title)
    w.setAccessibleName(title)
    w.setMaxLength(200)
    bar.addWidget(w, 1)
    return w


def review(editor, timeline, results):
    if editor.timeline is not timeline:
        editor.app.status.setText("The open edit changed. Search again.")
        return
    if not results:
        editor.app.status.setText("No matches. Try another phrase or lower a threshold.")
        return
    dialog = QDialog(editor.app)
    dialog.setWindowTitle("Review cuts")
    dialog.resize(610, 420)
    layout = box(dialog, pad=18)
    summary = text(layout, "", "headline")
    items = QListWidget()
    items.setAccessibleName("Suggested cuts")
    items.setStyleSheet(
        "QListWidget::indicator {width:16px;height:16px;border:1px solid #7687a2;} QListWidget::indicator:checked {background:#74e5cf;}"
    )
    for c in results:
        label = c.get("label", Path(c["source"]).name)
        item = QListWidgetItem(f"{c['start']:.2f} – {c['end']:.2f} s      {label}")
        item.setCheckState(Qt.CheckState.Checked)
        item.setToolTip(c["source"])
        items.addItem(item)
    layout.addWidget(items, 1)
    bar = row(layout)
    text(bar, "Replace the sequence. Undo with Ctrl+Z.", "sub")
    bar.addStretch()
    button(bar, "Cancel", dialog.reject)
    apply = button(bar, "Apply selected", dialog.accept, "primary")

    def selected():
        chosen = [
            c for i, c in enumerate(results) if items.item(i).checkState() == Qt.CheckState.Checked
        ]
        length = sum(c["end"] - c["start"] for c in chosen)
        summary.setText(f"{len(chosen)} of {len(results)} selected    /    {length:.1f} s")
        apply.setEnabled(bool(chosen))
        return chosen

    items.itemChanged.connect(selected)
    selected()
    if dialog.exec():
        timeline.replace_sequence(editor.list.currentRow(), selected())
        editor.rebuild(0)
        editor.app.status.setText("Review the new timeline. Ctrl+Z restores the previous edit.")
    dialog.deleteLater()


class CutTools(QDialog):
    def __init__(self, editor):
        super().__init__(editor.app)
        self.editor = editor
        self.setWindowTitle("Cut tools")
        self.resize(812, 480)
        installed = inventory(editor.app.pref.home)
        models = {
            k: v
            for k, v in (("openclip", "OpenCLIP"), ("mobileclip2", "MobileCLIP2"))
            if installed[k]["status"] == "present"
        }
        form = box(self, pad=18, gap=12)
        head = row(form)
        text(head, "Cut tools", "headline")
        head.addStretch()
        clips = editor.timeline.clips
        seconds = sum(c["end"] - c["start"] for c in clips)
        text(head, f"{len(clips)} cuts    /    {seconds:.1f} s    /    Local only", "mint")
        bar = row(form)
        self.pages = QStackedWidget()
        self.nav = []
        layouts = []
        for i, label in enumerate(("Build cuts", "Search", "Export")):
            b = button(bar, label, partial(self.select, i), "nav")
            b.setCheckable(True)
            b.setAutoDefault(False)
            self.nav.append(b)
            page = QWidget()
            self.pages.addWidget(page)
            layouts.append(panel(box(page), 14, 10))
        form.addWidget(self.pages, 1)
        build, find, draft = layouts
        bar = row(build)
        self.invert = choice(bar, {False: "Keep matches", True: "Keep the rest"}, False)
        self.mode = choice(
            bar, {"any": "Any signal", "all": "All signals", "xor": "XOR · odd count"}, "any"
        )
        bar.addStretch()
        text(bar, "Lead-in", "sub")
        self.before = number(bar, "Lead-in", 0, 60, 3, 0.25, " s")
        text(bar, "After", "sub")
        self.after = number(bar, "Reaction time", 0, 60, 1.5, 0.25, " s")
        bar = row(build)
        self.audio = check(bar, "Audio", False)
        self.track = choice(bar, {i: f"Track {i + 1}" for i in range(16)}, 0)
        self.db = number(bar, "Minimum RMS level", -96, 0, -24, 1, " dBFS")
        bar.addStretch()
        self.activity = check(bar, "Motion", True)
        self.motion = number(bar, "Minimum motion", 0, 1, 0.15, 0.05)
        bar = row(build)
        self.caption = field(bar, "Caption contains…")
        self.event = field(bar, "Event label contains…")
        bar = row(build)
        self.query = field(bar, "Visual prompt, e.g. victory screen")
        self.model = choice(bar, models or {"openclip": "No model"}, "openclip")
        self.threshold = number(bar, "Minimum visual score", 0, 1, 0.55, 0.05)
        for w in (self.query, self.model, self.threshold):
            w.setEnabled(bool(models))
        text(
            build,
            "Each filled field counts as a signal. Sample every 0.25 s, then merge overlapping matches. Audio uses only the selected track.",
            "sub",
            True,
        )
        if not models:
            text(
                build,
                "For visual prompts, prepare a model in Settings → Search models.",
                "small",
                True,
            )
        build.addStretch()
        text(find, "Find a callout or a play", "headline")
        bar = row(find)
        self.terms = field(bar, "Search captions and event labels")
        self.engine = choice(
            bar, {"": "Words only", **{k: f"Words + {v}" for k, v in models.items()}}, ""
        )
        text(
            find,
            "Words only skips video decoding. With a local model, search also ranks each cut by its strongest frame. Review up to 20 results in relevance order.",
            "sub",
            True,
        )
        find.addStretch()
        bar = row(draft)
        self.kind = choice(bar, {k: v[0] for k, v in FORMATS.items()}, "copy")
        self.scope = choice(bar, {"all": "All cuts", "one": "Selected cut"}, "all")
        bar.addStretch()
        self.info = text(draft, "", "strong", True)
        self.camera = QWidget()
        bar = row(box(self.camera))
        text(bar, "Facecam", "sub")
        self.corner = choice(bar, CORNERS, "tl")
        text(bar, "Width", "sub")
        self.cam_w = number(bar, "Camera width", 10, 60, 25, 1, "%")
        text(bar, "Height", "sub")
        self.cam_h = number(bar, "Camera height", 10, 60, 25, 1, "%")
        text(bar, "Top panel", "sub")
        self.share = number(bar, "Top panel share", 30, 45, 35, 1, "%")
        draft.addWidget(self.camera)
        text(
            draft,
            "Video drafts save one file per cut and a local commands.json log. Use Export MP4 on the timeline for your final mix, effects and burned captions.",
            "sub",
            True,
        )
        draft.addStretch()
        self.kind.currentIndexChanged.connect(self.describe)
        self.describe()
        bar = row(form)
        self.note = text(bar, "", "sub", True)
        bar.setStretchFactor(self.note, 1)
        button(bar, "Cancel", self.reject, "compact")
        self.action = button(bar, "Find cuts", self.start, "primary")
        self.select(0)

    def describe(self):
        mode = self.kind.currentData()
        self.camera.setVisible(mode == "stack")
        self.info.setText(FORMATS[mode][1])

    def select(self, i):
        self.pages.setCurrentIndex(i)
        for j, b in enumerate(self.nav):
            b.setChecked(i == j)
        self.action.setText(["Find cuts", "Search cuts", "Choose folder"][i])
        self.note.setText(
            "Each export creates a new folder."
            if i == 2
            else "Review matches before changing the timeline."
        )

    def start(self):
        editor = self.editor
        timeline = editor.timeline
        app = editor.app
        clips = timeline.clips.copy()
        i = self.pages.currentIndex()
        fps = editor.fps.currentData()
        if i == 2:
            folder = QFileDialog.getExistingDirectory(self, "Create a new folder inside…")
            if not folder:
                return
            mode = self.kind.currentData()
            try:
                dest = local_path(folder) / f"GCM-{mode}-{uuid4().hex[:8]}"
            except ValueError as exc:
                self.note.setText(str(exc))
                return
            plan = timeline.plan | dict(
                clips=clips if self.scope.currentData() == "all" else [editor.current()],
                output_fps=fps,
                style=editor.style.currentText(),
                aspect_ratio=editor.ratio.currentText(),
            )
            if editor.side.currentData() in (720, 1080, 1440, 2160):
                plan["short_side"] = editor.side.currentData()
            job = partial(
                export,
                plan,
                dest,
                mode,
                corner=self.corner.currentData(),
                width=int(self.cam_w.value()),
                height=int(self.cam_h.value()),
                share=int(self.share.value()),
                device=plan.get("encode_on", "auto"),
            )

            def done(result):
                app.status.setText(f"Saved {result.name}")
                editor.open_folder(result)
        else:
            opts = dict(home=app.pref.home, device=app.values["device"])
            if i == 0:
                rules = Rules(
                    mode=self.mode.currentData(),
                    invert=self.invert.currentData(),
                    before=self.before.value(),
                    after=self.after.value(),
                    db=self.db.value() if self.audio.isChecked() else None,
                    stream=self.track.currentData(),
                    motion=self.motion.value() if self.activity.isChecked() else None,
                    caption=self.caption.text(),
                    event=self.event.text(),
                    query=self.query.text(),
                    model=self.model.currentData(),
                    threshold=self.threshold.value(),
                )
                try:
                    rules.validate()
                except ValueError as exc:
                    self.note.setText(str(exc))
                    return
                job = partial(scan, clips, rules, fps, **opts)
            else:
                job = partial(
                    search,
                    clips,
                    self.terms.text(),
                    model=self.engine.currentData(),
                    index_mb=app.values["index_mb"],
                    **opts,
                )
            done = partial(review, editor, timeline)
        self.accept()
        app.run("Draft export" if i == 2 else "Search", lambda: job(controls=app.controls), done)
