"""Non-destructive media library with asynchronous thumbnail generation."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QLineEdit,
    QListWidget,
    QMessageBox,
)

from ..editor.render import render
from ..editor.timeline import Timeline, preview
from ..media import VIDEO, local_path
from ..storage import Store
from ..styles import STYLES
from .widgets import box, button, choice, clear, panel, row, text


class Library:
    def __init__(self, window):
        self.app = window
        self.workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="thumbnails")
        self.pending = {}
        self.timer = QTimer(window)
        self.timer.timeout.connect(self.pictures)
        self.timeline = None
        self.items = []
        self.page = 0

    @property
    def folder(self):
        return self.app.values["folder"]

    def build(self, layout):
        bar = row(layout)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search games, events or files")
        bar.addWidget(self.search, 1)
        self.archive_filter = choice(bar, {0: "All clips", 1: "Archive"}, 0)
        button(bar, "Refresh", self.refresh)
        button(bar, "Open folder", lambda: self.open_folder(self.folder), "", "folder")
        self.action = button(bar, "Archive all", self.archive_all)
        self.search.textChanged.connect(self.filter)
        self.archive_filter.currentIndexChanged.connect(self.refresh)
        self.info = text(layout, "", "sub")
        self.grid = QGridLayout()
        self.grid.setSpacing(12)
        layout.addLayout(self.grid)
        bar = row(layout)
        self.prev = button(bar, "Previous", lambda: self.turn(-1))
        bar.addStretch()
        self.next = button(bar, "Next", lambda: self.turn(1))

    def turn(self, n):
        self.page = max(0, self.page + n)
        self.draw()

    def refresh(self):
        try:
            with Store(self.folder) as store:
                self.items = store.library(bool(self.archive_filter.currentData()))
            self.filter()
        except Exception as exc:
            self.app.status.setText(str(exc))

    def filter(self):
        self.page = 0
        self.draw()

    def draw(self):
        for future in self.pending:
            future.cancel()
        self.pending.clear()
        self.timer.stop()
        clear(self.grid)
        archived = self.archive_filter.currentData()
        query = self.search.text().strip().casefold()
        self.filtered = [
            item
            for item in self.items
            if query
            in f"{Path(item['source']).name} {item['label']} {Path(item['path']).name}".casefold()
        ]
        total = len(self.filtered)
        self.action.setText("Restore all" if archived else "Archive all")
        self.action.setEnabled(bool(total) and not query)
        first = self.page * 9
        self.info.setText(
            f"{total} clip{'s' if total != 1 else ''}   /   Page {self.page + 1} of {max(1, (total + 8) // 9)}"
        )
        self.prev.setVisible(first > 0)
        self.next.setVisible(first + 9 < total)
        if not total:
            empty = box()
            self.grid.addLayout(empty, 0, 0, 1, 3)
            card = panel(empty, 30)
            text(
                card,
                "No matching clips" if query or archived else "Your first clip starts here",
                "headline",
            )
            text(
                card,
                "Try a different search or collection."
                if query or archived
                else "Import a recording or enable automatic capture. Clips appear here after a session finishes.",
                "sub",
                True,
            )
            return
        for col in range(3):
            self.grid.setColumnStretch(col, 1)
        for n, item in enumerate(self.filtered[first : first + 9]):
            slot = box()
            self.grid.addLayout(slot, n // 3, n % 3)
            card = panel(slot, 12, 8)
            poster = text(card, "Loading preview…", "poster")
            poster.setFixedHeight(119)
            poster.setMinimumWidth(100)
            poster.setAlignment(Qt.AlignmentFlag.AlignCenter)
            clip = dict(source=item["path"], start=item["offset"])
            self.pending[self.workers.submit(preview, clip)] = poster
            name = Path(item["source"]).name
            title = text(card, f"{item['label']}   ·   {item['duration']:.1f} s", "strong")
            title.setToolTip(item["path"])
            text(card, (name[:26] + "…" if len(name) > 27 else name), "sub")
            text(card, item["started"] + " UTC", "small")
            bar = row(card, 4)
            button(bar, "Edit", lambda it=item: self.load(it["edl"], it), "primary")
            button(bar, "Open", lambda it=item: self.open_media(it)).setToolTip(
                "Play the source file in your video player"
            )
            button(bar, "More", lambda it=item: self.more(it), "ghost")
        self.timer.start(75)

    def pictures(self):
        for future, widget in list(self.pending.items()):
            if future.done():
                del self.pending[future]
                try:
                    pix = QPixmap()
                    if not pix.loadFromData(future.result()):
                        raise ValueError
                    widget.setPixmap(
                        pix.scaledToHeight(
                            180 if widget is self.poster else 116,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    )
                except Exception:
                    widget.setText("Preview unavailable")
        if not self.pending:
            self.timer.stop()

    def open_folder(self, path):
        folder = local_path(path)
        if folder.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder.absolute())))

    def open_media(self, item):
        try:
            path = local_path(local_path(item["path"]).resolve(strict=True))
            if path.suffix.lower() not in VIDEO or not path.is_file():
                raise ValueError("Check the original recording")
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                raise ValueError("No local video player was found")
        except (OSError, ValueError) as exc:
            self.app.status.setText(str(exc))

    def more(self, item):
        from PySide6.QtGui import QCursor
        from PySide6.QtWidgets import QMenu

        menu = QMenu(self.app)
        menu.setStyleSheet(
            "QMenu{background:#1c2435;padding:5px;}QMenu::item{padding:7px;}QMenu::item:selected{background:#27504c;}"
        )
        menu.addAction("Export clip to share…", lambda: self.share(item))
        menu.addAction("Edit entire session", lambda: self.load(item["edl"]))
        menu.addAction("Open source folder", lambda: self.open_folder(Path(item["path"]).parent))
        menu.addAction("Copy file path", lambda: self.copy_path(item["path"]))
        if item["latest"]:
            menu.addAction(
                "Open latest export folder", lambda: self.open_folder(Path(item["latest"]).parent)
            )
        menu.addAction(
            "Restore session" if self.archive_filter.currentData() else "Archive session",
            lambda: self.archive([item["session"]]),
        )
        menu.exec(QCursor.pos())
        menu.deleteLater()

    def share(self, item):
        if self.load(item["edl"], item):
            self.export()

    def copy_path(self, path):
        QApplication.clipboard().setText(path)
        self.app.status.setText("Local path copied. No file was uploaded.")

    def archive_all(self):
        self.archive({item["session"] for item in self.filtered})

    def archive(self, ids):
        if self.app.busy:
            self.app.status.setText("Finish the current task before changing collections.")
            return
        archive = not self.archive_filter.currentData()
        message = f"{'Archive' if archive else 'Restore'} {len(ids)} sessions? Files stay on disk."
        if (
            QMessageBox.question(self.app, "Change collection", message)
            == QMessageBox.StandardButton.Yes
        ):
            with Store(self.folder) as store:
                store.archive(ids, archive)
            self.refresh()

    def editor(self, layout):
        bar = row(layout)
        button(bar, "Open edit list", self.pick, "", "folder")
        button(bar, "Save a copy", self.save_plan)
        bar.addStretch()
        self.total = text(bar, "Choose a clip in your library to begin.", "sub")
        area = row(layout, 15)
        list_panel = panel(area, 14)
        text(list_panel, "Sequence", "headline")
        self.list = QListWidget()
        self.list.setMinimumHeight(168)
        self.list.currentRowChanged.connect(self.selected)
        list_panel.addWidget(self.list)
        bar = row(list_panel, 5)
        for label, step in [("Up", -1), ("Down", 1), ("Remove", 0)]:
            button(bar, label, lambda s=step: self.change(s))
        preview_panel = panel(area, 14)
        self.poster = text(preview_panel, "In-point preview", "poster")
        self.poster.setMinimumSize(320, 180)
        self.poster.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bar = row(preview_panel, 6)
        self.fields = []
        for title in ("In", "Out"):
            text(bar, title, "sub")
            field = QDoubleSpinBox()
            field.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
            field.setAccessibleName(title + " point in seconds")
            field.setRange(0, 999999)
            field.setDecimals(3)
            field.setSingleStep(0.1)
            bar.addWidget(field)
            self.fields.append(field)
        button(bar, "Apply", self.trim)
        area.setStretch(0, 2)
        area.setStretch(1, 3)
        options = panel(layout)
        bar = row(options)
        text(bar, "Style", "sub")
        self.style = choice(bar, list(STYLES), self.app.values["style"], self.app.play_style)
        text(bar, "Frame", "sub")
        self.ratio = choice(bar, ["16:9", "9:16"], "16:9")
        text(bar, "FPS", "sub")
        self.fps = choice(bar, [24, 25, 30, 50, 60, 120], 30)
        text(bar, "Size", "sub")
        self.side = choice(bar, [720, 1080, 1440, 2160], 1080)
        bar.addStretch()
        bar = row(options)
        text(bar, "Export a local copy to share. No automatic uploads.", "small", True)
        bar.addStretch()
        button(bar, "Export MP4", self.export, "primary", "share")

    def sync_style(self, name):
        self.style.blockSignals(True)
        self.style.setCurrentText(name)
        self.style.blockSignals(False)
        self.selected()

    def pick(self):
        path, _ = QFileDialog.getOpenFileName(self.app, "Open edit list", "", "Edit lists (*.json)")
        if path:
            self.load(path)

    def load(self, path, item=None):
        if self.app.busy:
            self.app.status.setText("Finish capture before editing.")
            return
        try:
            plan = Timeline(path)
            if item:
                clip = next(
                    (
                        c
                        for c in plan.clips
                        if c["source"] == item["path"]
                        and abs(c["start"] - item["offset"]) < 0.001
                        and abs(c["end"] - c["start"] - item["duration"]) < 0.01
                    ),
                    None,
                )
                if not clip:
                    raise ValueError("Source clip no longer matches this edit list")
                plan.clips[:] = [clip]
            self.timeline = plan
            self.ratio.setCurrentText(plan.plan["aspect_ratio"])
            fps = plan.plan["output_fps"]
            if self.fps.findData(fps) < 0:
                self.fps.addItem(str(fps), fps)
            self.fps.setCurrentIndex(self.fps.findData(fps))
            self.rebuild(0)
            self.app.show_page("Editor")
            return True
        except (ValueError, OSError) as exc:
            self.app.status.setText(str(exc))

    def rebuild(self, index):
        self.list.clear()
        total = 0
        for n, clip in enumerate(self.timeline.clips):
            total += clip["end"] - clip["start"]
            self.list.addItem(
                f"{n + 1:02}    {clip.get('label') or Path(clip['source']).name}\n         {clip['start']:.2f} – {clip['end']:.2f} s"
            )
        count = self.list.count()
        self.total.setText(f"{count} clip{'s' if count != 1 else ''}   /   {total:.2f} seconds")
        self.list.setCurrentRow(index)

    def selected(self):
        index = self.list.currentRow()
        if index < 0:
            return
        clip = self.timeline.clips[index]
        self.fields[0].setValue(clip["start"])
        self.fields[1].setValue(clip["end"])
        for task, target in list(self.pending.items()):
            if target is self.poster:
                task.cancel()
                del self.pending[task]
        self.poster.setText("Loading preview…")
        self.pending[self.workers.submit(preview, clip, self.style.currentText())] = self.poster
        self.timer.start(70)

    def change(self, step):
        i = self.list.currentRow()
        if i < 0:
            return
        try:
            if step:
                i = self.timeline.move(i, step)
            else:
                self.timeline.remove(i)
            self.rebuild(min(i, len(self.timeline.clips) - 1))
        except ValueError as exc:
            self.app.status.setText(str(exc))

    def trim(self):
        i = self.list.currentRow()
        if i < 0:
            return
        try:
            self.timeline.trim(i, *(field.value() for field in self.fields))
            self.rebuild(i)
        except ValueError as exc:
            self.app.status.setText(str(exc))

    def save_plan(self):
        if self.timeline:
            dest, _ = QFileDialog.getSaveFileName(
                self.app, "Save new edit list", "", "Edit list (*.json)"
            )
            if dest:
                try:
                    self.timeline.write(dest, self.ratio.currentText(), self.fps.currentData())
                    self.app.status.setText(f"Saved {dest}")
                except (OSError, ValueError) as exc:
                    self.app.status.setText(str(exc))

    def export(self, path=None):
        if not self.timeline:
            self.app.status.setText("Open a clip before exporting.")
            return
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self.app,
                "Export a new MP4",
                str(Path(self.folder) / "Highlights.mp4"),
                "MP4 (*.mp4)",
            )
        if not path:
            return
        try:
            directory = Path(self.folder) / "edits"
            directory.mkdir(exist_ok=True, parents=True)
            plan = directory / f"{uuid4().hex}.edl.json"
            self.timeline.write(plan, self.ratio.currentText(), self.fps.currentData())
            size, style, home = self.side.currentData(), self.style.currentText(), self.folder

            def work():
                project = render(plan, path, size, style)
                with Store(home) as store:
                    store.exported(project, path)
                return f"Exported {path}"

            self.app.run("Export", work, self.app.status.setText)
        except (ValueError, OSError) as exc:
            self.app.status.setText(str(exc))

    def close(self):
        self.timer.stop()
        self.workers.shutdown(wait=False, cancel_futures=True)
