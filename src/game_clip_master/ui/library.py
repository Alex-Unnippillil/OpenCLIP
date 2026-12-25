"""Non-destructive media library with asynchronous thumbnail generation."""

import sqlite3
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QSizePolicy,
    QWidget,
)

from ..editor.encoding import CODECS, DEVICES
from ..editor.recovery import (
    MAX_SECONDS,
    check_duration,
    drafts_in,
    missing_recordings,
    repaired_clips,
)
from ..editor.render import remux, render
from ..editor.timeline import Timeline, preview
from ..media import VIDEO, local_path, probe
from ..recording import inspect_recordings, publish_recordings
from ..storage import Store
from ..styles import STYLES
from .art import Hero
from .imports import VIDEOS, choose_recordings, find_highlights
from .playback import Transport
from .recovery import DraftBrowser, LocateRecordings
from .sequence import SequenceMap
from .widgets import box, button, choice, clear, panel, row, text


def suggested_video(folder, stem="Highlights"):
    candidate = Path(folder) / f"{stem}.mp4"
    number = 1
    while candidate.exists() or candidate.is_symlink():
        number += 1
        candidate = Path(folder) / f"{stem} ({number}).mp4"
    return str(candidate)


def remember_export(folder, project, video, summary):
    """A history write failure must not hide a successfully published file."""
    try:
        with Store(folder) as store:
            store.exported(project, str(video))
    except (OSError, sqlite3.Error, ValueError):
        return f"{summary} · History unavailable. Use Show folder."
    return summary


def still(clip, pos, style, ratio, portrait="crop"):
    # A seek into the final frame interval can land beyond the last packet.
    try:
        return preview(clip | {"start": pos}, style, ratio, portrait)
    except ValueError:
        return preview(clip | {"start": max(clip["start"], pos - 0.15)}, style, ratio, portrait)


class Library:
    def __init__(self, window):
        self.app = window
        self.workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="thumbnails")
        self.pending = {}
        self.timer = QTimer(window)
        self.timer.timeout.connect(self.pictures)
        self.field_row = None
        self.timeline = None
        self.draft = None
        self.draft_failed = False
        self.autosave = QTimer(window, singleShot=True, interval=400)
        self.autosave.timeout.connect(self.flush_draft)
        self.durations = {}
        self.stills = OrderedDict()
        self.cache_hits = self.cache_misses = 0
        self.frame_key = None
        self.grid_columns = 3
        self.items = []
        self.filtered = self.items
        self.search_keys = None
        self.page = 0

    @property
    def folder(self):
        return self.app.values["folder"]

    def build(self, layout):
        bar = row(layout)
        self.search = QLineEdit()
        self.search.setAccessibleName("Search games, events or filenames")
        self.search.setPlaceholderText("Search games, events or files")
        bar.addWidget(self.search, 1)
        self.archive_filter = choice(bar, {0: "All clips", 1: "Archive"}, 0, name="Clip collection")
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
        self.page = max(0, min((len(self.filtered) - 1) // 9, self.page + n))
        self.draw()

    def refresh(self):
        try:
            with Store(self.folder) as store:
                self.items = store.library(bool(self.archive_filter.currentData()))
            self.search_keys = None
            self.filter()
        except Exception as exc:
            self.app.status.setText(str(exc))

    def filter(self):
        self.page = 0
        query = self.search.text().strip().casefold()
        self.filtered = self.items
        if query:
            # Names can be expensive to extract for a long recording history.
            # Build the keys once per collection, only when the user searches.
            if self.search_keys is None:
                self.search_keys = [
                    f"{Path(i['source']).name} {i['label']} {Path(i['path']).name}".casefold()
                    for i in self.items
                ]
            self.filtered = [
                item for item, key in zip(self.items, self.search_keys, strict=True) if query in key
            ]
        self.draw()

    def draw(self):
        for future, target in list(self.pending.items()):
            if target is not self.poster and not isinstance(target, (tuple, Path)):
                future.cancel()
                del self.pending[future]
        clear(self.grid)
        archived = self.archive_filter.currentData()
        query = self.search.text().strip()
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
            self.grid.setColumnStretch(col, int(col < self.grid_columns))
        for n, item in enumerate(self.filtered[first : first + 9]):
            slot = box()
            self.grid.addLayout(slot, n // self.grid_columns, n % self.grid_columns)
            card = panel(slot, 12, 8)
            poster = text(card, "Loading preview…", "poster")
            poster.setFixedHeight(119)
            poster.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            poster.setMinimumWidth(100)
            poster.setAlignment(Qt.AlignmentFlag.AlignCenter)
            clip = dict(source=item["path"], start=item["offset"])
            self.pending[self.workers.submit(preview, clip)] = poster
            name = Path(item["path"] if item["label"] == "Imported" else item["source"]).name
            title = text(card, f"{item['label']}   ·   {item['duration']:.1f} s", "strong")
            title.setToolTip(item["label"] + "  ·  " + item["path"])
            title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            subtitle = text(card, (name[:26] + "…" if len(name) > 27 else name), "sub")
            subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            text(card, item["started"] + " UTC", "small")
            bar = row(card, 4)
            edit = button(
                bar, "Edit", lambda it=item: self.load(it["edl"], it, reconnect=True), "primary"
            )
            play = button(bar, "Open", lambda it=item: self.open_media(it))
            play.setToolTip("Play the source file in your video player")
            more = button(bar, "More", lambda it=item: self.more(it), "ghost")
            for action in (edit, play, more):
                action.setAccessibleName(
                    f"{action.text()} {item['label']}, {name}, {item['offset']:.2f} seconds"
                )
        self.timer.start(75)

    def pictures(self):
        for future, widget in list(self.pending.items()):
            if future.done():
                del self.pending[future]
                try:
                    if isinstance(widget, Path):
                        self.durations[str(widget)] = future.result().duration
                        continue
                    pix = QPixmap()
                    if not pix.loadFromData(future.result()):
                        raise ValueError
                    if widget is self.poster:
                        if self.frame_key:
                            self.stills[self.frame_key] = pix
                            if len(self.stills) > 12:
                                self.stills.popitem(last=False)
                        self.transport.show(pix)
                    elif isinstance(widget, tuple):
                        if len(self.thumbs) >= 60:
                            self.thumbs.pop(next(iter(self.thumbs)))
                        self.thumbs[widget] = QIcon(pix)
                        if self.timeline and self.app.values["show_thumbs"]:
                            for i, c in enumerate(self.timeline.clips):
                                if widget == (c["source"], c["start"], c["end"]):
                                    self.list.item(i).setIcon(self.thumbs[widget])
                    else:
                        widget.setPixmap(
                            pix.scaledToHeight(116, Qt.TransformationMode.SmoothTransformation)
                        )
                except Exception:
                    if not isinstance(widget, (tuple, Path)):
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
        if item["source"] == "OBS Studio" or Path(item["path"]).parent == Path(item["edl"]).parent:
            menu.addAction(
                "Copy original to MP4 · all audio tracks…", lambda: self.copy_original(item)
            )
        menu.addAction("Append to sequence", lambda: self.append_item(item))
        menu.addAction("Edit entire session", lambda: self.load(item["edl"], reconnect=True))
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

    def copy_original(self, item):
        if self.app.busy:
            return
        source = Path(item["path"])
        path, _ = QFileDialog.getSaveFileName(
            self.app,
            "Copy whole original with all audio tracks",
            suggested_video(self.folder, source.stem + "-original"),
            "MP4 (*.mp4)",
        )
        if not path:
            return
        home = self.folder

        def work():
            remux(source, path, self.app.controls)
            return remember_export(home, item["session"], path, f"Original copied · {path}")

        self.app.run("Export", work, lambda message: self.exported(path, message))

    def exported(self, path, message):
        self.app.status.setText(message)
        self.last_export = path
        self.app.play_export.show()
        self.app.locate_export.show()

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
        self.start_panel = QWidget()
        layout.addWidget(self.start_panel)
        start = box(self.start_panel, gap=14)
        hero = Hero()
        start.addWidget(hero)
        welcome = box(hero, pad=22, gap=10)
        text(welcome, "NEW EDIT", "mint")
        text(welcome, "Start with a recording", "hero", True)
        text(welcome, "Drop videos here or pick files from your PC.", "strong", True)
        actions = row(welcome)
        self.pick_videos = button(
            actions, "Choose videos", self.app.import_file, "primary", "import"
        )
        button(actions, "Try demo", self.app.demo, "compact", "play")
        actions.addStretch()
        resume = panel(start)
        text(resume, "Continue editing", "headline")
        text(
            resume,
            "Resume a recent edit or browse drafts to reconnect recordings that moved.",
            "sub",
            True,
        )
        actions = row(resume)
        button(actions, "Resume draft", self.resume, "compact")
        button(actions, "Browse drafts", self.drafts, "compact")
        button(actions, "Open edit", self.pick, "compact", "folder")
        actions.addStretch()
        text(
            start,
            "Ctrl+I  Import videos     ·     Ctrl+O  Open an edit     ·     F6  Read status",
            "sub",
            True,
        )
        start.addStretch()
        self.workspace = QWidget()
        layout.addWidget(self.workspace, 1)
        self.workspace.hide()
        layout = box(self.workspace)
        layout.setSpacing(12)
        self.toolbar = row(layout, 7)
        bar = row(self.toolbar, 7)
        button(bar, "Open edit", self.pick, "compact", "folder")
        self.drafts_button = button(bar, "Drafts", self.drafts, "compact")
        self.drafts_button.setToolTip("Browse autosaves or reconnect recordings (Ctrl+Shift+O)")
        self.save_button = button(bar, "Save a copy", self.save_plan, "compact")
        self.save_button.setToolTip("Save a new edit list (Ctrl+S or Ctrl+Shift+S)")
        self.undo_button = button(bar, "", self.undo, "compact", "undo")
        self.redo_button = button(bar, "", lambda: self.undo(True), "compact", "redo")
        for b in (self.undo_button, self.redo_button):
            b.setFixedWidth(39)
        self.undo_button.setToolTip("Undo edit (Ctrl+Z)")
        self.redo_button.setToolTip("Redo edit (Ctrl+Y)")
        self.undo_button.setAccessibleName("Undo")
        self.redo_button.setAccessibleName("Redo")
        self.timeline_button = button(bar, "Timeline", self.toggle_timeline, "compact")
        self.timeline_button.setCheckable(True)
        self.timeline_button.setToolTip(
            "Show or hide the timeline. Select Auto in Customize to follow window height."
        )
        bar.addStretch()
        self.tool_groups = row(self.toolbar, 7)
        bar = row(self.tool_groups, 7)
        self.find_button = button(bar, "Find highlights", self.search_source, "compact", "bolt")
        self.find_button.setToolTip("Rank the entire recording behind this cut as a new edit")
        self.reel_button = button(bar, "AI reel", self.make_reel, "compact")
        self.reel_button.setToolTip("Choose the best moments across your trimmed cuts")
        self.captions_button = button(bar, "Captions", self.captions, "compact")
        self.captions_button.setToolTip("Edit timed text or save SRT and ASS subtitles")
        self.director_button = button(bar, "AI director", self.director, "compact", "brand")
        bar = row(self.tool_groups, 7)
        self.finish_button = button(bar, "AI finish", self.finish_edit, "compact", "bolt")
        self.finish_button.setToolTip("Build a thumbnail, draft share text and choose transitions")
        self.title_button = button(bar, "Titles", self.titles, "compact")
        self.audio_button = button(bar, "Audio", self.audio, "compact")
        self.audio_button.setToolTip("Mix game, microphone, music and voiceover tracks")
        self.track_button = button(bar, "Track", self.track, "compact")
        self.track_button.setToolTip("Follow a subject in this cut for a vertical video")
        self.title_button.setToolTip("Draft a highlight title and description with a local model")
        area = row(layout, 12)
        self.columns = area
        layout.setStretchFactor(area, 1)
        left = panel(area, 12, 9)
        bar = row(left, 4)
        text(bar, "Sequence", "headline")
        bar.addStretch()
        button(bar, "Add video", self.add_file, "compact", "plus")
        self.cut_button = button(left, "Cut tools", self.cut_tools, "compact")
        self.cut_button.setToolTip(
            "Apply rules, search transcripts, save lossless cuts or export a facecam short"
        )
        self.list = QListWidget()
        self.list.setMinimumHeight(185)
        self.list.setMinimumWidth(180)
        self.list.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list.setSpacing(2)
        self.list.setIconSize(QSize(62, 38))
        self.list.setAccessibleName("Cuts in export order")
        self.list.setAccessibleDescription(
            "Up or Down selects a cut. Ctrl+Up or Ctrl+Down moves it. Space plays or pauses."
        )
        self.list.currentRowChanged.connect(self.selected)
        left.addWidget(self.list, 1)
        self.total = text(left, "Add a video to start an edit.", "sub", True)
        bar = row(left, 5)
        self.up_button = button(bar, "Up", lambda: self.change(-1), "compact")
        self.down_button = button(bar, "Down", lambda: self.change(1), "compact")
        bar.addStretch()
        self.remove_button = button(bar, "Remove", lambda: self.change(0), "compact")
        preview_panel = panel(area, 12, 6)
        self.transport = Transport(self, preview_panel)
        self.poster = self.transport.poster
        self.new_position = None
        self.thumbs = {}
        self.reload_thumbs = QTimer(self.app, singleShot=True, interval=100)
        self.reload_thumbs.timeout.connect(self.thumbnails)
        self.list.verticalScrollBar().valueChanged.connect(lambda: self.reload_thumbs.start())
        bar = row(preview_panel, 6)
        self.fields = []
        for n, title in enumerate(("In", "Out")):
            b = button(bar, title, lambda i=n: self.mark(i), "compact")
            b.setToolTip("Copy playhead to " + title + " (" + title[0] + ")")
            field = QDoubleSpinBox()
            field.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
            field.setAccessibleName(title + " point in seconds")
            field.setDecimals(3)
            field.setRange(0, MAX_SECONDS)
            field.setSingleStep(0.1)
            field.setMinimumWidth(65)
            field.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            bar.addWidget(field, 1)
            field.setToolTip(
                "Apply now or continue editing to keep the trim. Esc resets both points."
            )
            reset = QShortcut(QKeySequence("Esc"), field)
            reset.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            reset.activated.connect(self.reset_trim)
            self.fields.append(field)
        self.apply = button(bar, "Apply", self.trim, "compact")
        self.split_button = button(bar, "Split", self.split, "compact")
        self.split_button.setToolTip("Split the selected cut at the playhead (S)")
        area.setStretch(0, 2)
        area.setStretch(1, 3)
        self.sequence = SequenceMap(self)
        layout.addWidget(self.sequence.panel)
        options = panel(layout, 12, 9)
        self.export_row = row(options, 8)
        self.export_options = row(self.export_row, 8)
        bar = row(self.export_options, 8)
        text(bar, "Style", "sub")
        self.style = choice(
            bar, list(STYLES), self.app.values["style"], self.app.play_style, name="Video style"
        )
        text(bar, "Frame", "sub")
        self.ratio = choice(bar, ["16:9", "9:16"], "16:9", name="Aspect ratio")
        self.ratio.currentIndexChanged.connect(self.refresh_still)
        bar = row(self.export_options, 8)
        text(bar, "FPS", "sub")
        self.fps = choice(bar, [24, 25, 30, 50, 60, 120], 30, name="Output frames per second")
        text(bar, "Size", "sub")
        self.side = choice(bar, [720, 1080, 1440, 2160], 1080, name="Short side in pixels")
        bar.addStretch()
        actions = row(self.export_row, 7)
        self.format_button = button(
            actions, "H.264 · Auto", self.output_settings, "compact", "down"
        )
        self.format_button.setToolTip("MP4 settings · Codec, hardware encoder and vertical framing")
        self.format_button.setAccessibleName("MP4 settings")
        self.preview_button = button(actions, "Preview", self.review, "compact", "play")
        self.preview_button.setToolTip(
            "Watch the assembled edit with framing, color, captions and audio (Ctrl+P)"
        )
        self.export_button = button(actions, "Export MP4", self.export, "primary", "share")
        self.hint = text(
            options, "Choose a local recording or open a saved edit list.", "small", True
        )
        for control in (self.style, self.ratio, self.fps, self.side):
            control.currentIndexChanged.connect(self.schedule_draft)
        self.controls()
        # Leave Space to the focused button or field. Page-wide shortcuts
        # otherwise intercept it before Qt can activate the intended control.
        for widget in (self.list, self.sequence, self.transport.scrub):
            shortcut = QShortcut(QKeySequence("Space"), widget)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(self.transport.toggle)
        for key, action in [
            ("K", self.transport.toggle),
            ("Ctrl+O", self.pick),
            ("Ctrl+Shift+O", self.drafts),
            ("Ctrl+E", self.export),
            ("Ctrl+Up", lambda: self.change(-1)),
            ("Ctrl+Down", lambda: self.change(1)),
            ("S", self.split),
            ("I", lambda: self.mark(0)),
            ("O", lambda: self.mark(1)),
            ("Ctrl+Z", self.undo),
            ("Ctrl+P", self.review),
            ("Ctrl+Y", lambda: self.undo(True)),
            ("Ctrl+Shift+Z", lambda: self.undo(True)),
            ("Ctrl+S", self.save_plan),
            ("Ctrl+Shift+S", self.save_plan),
            ("Ctrl+Left", lambda: self.step(-1)),
            ("Ctrl+Right", lambda: self.step(1)),
        ]:
            shortcut = QShortcut(QKeySequence(key), self.app.views["Editor"])
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.setAutoRepeat(key in ("Ctrl+Left", "Ctrl+Right"))
            shortcut.activated.connect(action)

    def fit_editor(self, width):
        direction = QBoxLayout.Direction
        # Qt on Windows can still report the old font's minimum widths during
        # a stylesheet change. Reserve room per row until native metrics settle.
        scale = self.app.values["text_size"] / 13
        width = min(width, self.app.width() - self.app.strip.width() - 77)
        for group, minimum in (
            (self.tool_groups, 850),
            (self.toolbar, 1190),
            (self.columns, 655),
            (self.export_options, 560),
            (self.export_row, 1030),
        ):
            group.invalidate()
            required = sum(group.itemAt(i).minimumSize().width() for i in range(group.count()))
            reserve = 0 if group is self.columns else 30
            wrap = max(minimum * scale, required + group.spacing() + reserve) > width
            group.setDirection(direction.TopToBottom if wrap else direction.LeftToRight)
        # Propagate nested direction changes to the scroll area immediately.
        content = self.app.views["Editor"].widget()
        content.layout().invalidate()
        content.layout().activate()
        content.updateGeometry()
        self.show_timeline()
        self.transport.resize_frame()

    def toggle_timeline(self):
        self.app.update_pref(
            "timeline_view", "Always" if self.timeline_button.isChecked() else "Hidden"
        )
        self.show_timeline()
        if self.timeline_button.isChecked():
            QTimer.singleShot(0, self.reveal_timeline)

    def reveal_timeline(self):
        self.app.views["Editor"].ensureWidgetVisible(self.sequence, 0, 8)

    def show_timeline(self):
        mode = self.app.values["timeline_view"]
        self.sequence.panel.setVisible(
            bool(self.timeline)
            and (mode == "Always" or (mode == "Auto" and self.app.height() >= 730))
        )

        self.timeline_button.setChecked(not self.sequence.panel.isHidden())
        self.timeline_button.setEnabled(bool(self.timeline))

    def controls(self):
        i = self.list.currentRow()
        for widget in (
            self.save_button,
            self.cut_button,
            self.find_button,
            self.reel_button,
            self.captions_button,
            self.director_button,
            self.title_button,
            self.finish_button,
            self.track_button,
            self.audio_button,
            self.transport.play,
            self.transport.sound,
            self.format_button,
            self.preview_button,
            self.export_button,
            self.apply,
            self.split_button,
            *self.fields,
        ):
            widget.setEnabled(i >= 0)
        self.undo_button.setEnabled(bool(self.timeline and self.timeline.past))
        self.redo_button.setEnabled(bool(self.timeline and self.timeline.future))
        self.up_button.setEnabled(i > 0)
        self.down_button.setEnabled(0 <= i < self.list.count() - 1)
        self.remove_button.setEnabled(self.list.count() > 1)

    def current(self):
        i = self.list.currentRow()
        if self.timeline and 0 <= i < len(self.timeline.clips):
            return self.timeline.clips[i]

    def audio(self):
        from .audio import Mixer

        if self.current() and self.trim():
            self.transport.pause()
            dialog = Mixer(self)
            if dialog.exec():
                self.timeline.plan["mix"] = dialog.mix
                self.reviewed_mix = True
                self.schedule_draft()
                self.app.status.setText("Audio mix saved for export. Use Audio to preview it.")
            dialog.deleteLater()

    def track(self):
        from .tracking import TrackDialog

        if self.trim() and (clip := self.current()):
            self.transport.pause()
            dialog = TrackDialog(self)
            if dialog.exec():
                i = self.list.currentRow()
                updated = clip.copy()
                if dialog.points:
                    updated["track"] = dialog.points
                    self.timeline.plan["portrait_fit"] = "track"
                    self.ratio.setCurrentText("9:16")
                else:
                    updated.pop("track", None)
                if updated != clip:
                    self.timeline.record(i)
                    self.timeline.clips[i] = updated
                self.rebuild(i)
                self.app.status.setText(
                    "Scrub to check the crop or press Ctrl+P for a rendered preview."
                    if dialog.points
                    else "Tracking removed from this cut."
                )
            dialog.deleteLater()

    def cut_tools(self):
        from .cut_tools import CutTools

        if self.current() and self.trim() and not self.app.busy:
            self.transport.pause()
            dialog = CutTools(self)
            dialog.exec()
            dialog.deleteLater()

    def make_reel(self):
        from .reel import ReelDialog

        if self.current() and self.trim() and not self.app.busy:
            self.transport.pause()
            dialog = ReelDialog(self)
            if dialog.exec():
                self.rebuild(0)
                self.app.status.setText(
                    "Reel applied. Preview with Ctrl+P, undo with Ctrl+Z or open AI finish."
                )
            dialog.deleteLater()

    def finish_edit(self):
        from .finishing import FinishDialog

        if self.current() and self.trim():
            self.transport.pause()
            dialog = FinishDialog(self)
            if dialog.exec():
                self.rebuild(self.list.currentRow(), self.transport.scrub.value())
                self.app.status.setText("Edit applied. Preview with Ctrl+P or undo with Ctrl+Z.")
                if dialog.package:
                    folder, cover = dialog.package
                    self.export(folder, cover=cover)
            dialog.deleteLater()

    def titles(self):
        from .titles import TitleDialog

        if self.current() and self.trim():
            self.transport.pause()
            dialog = TitleDialog(self)
            if dialog.exec():
                self.timeline.record(self.list.currentRow(), ("title", "description"))
                self.timeline.plan.update(dialog.result_text())
                self.controls()
                self.schedule_draft()
                self.app.status.setText("Updated the title and description for this MP4.")
            dialog.deleteLater()

    def director(self):
        from .director import Director

        if not self.trim():
            return
        self.transport.pause()
        try:
            Director(self).run()
        except (ValueError, OSError) as exc:
            self.app.status.setText(str(exc))

    def captions(self):
        from .captions import Captions

        if self.current() and self.trim():
            self.transport.pause()
            dialog = Captions(self)
            dialog.exec()
            dialog.deleteLater()

    def search_source(self):
        if self.trim() and (clip := self.current()):
            self.transport.pause()
            find_highlights(self.app, clip["source"])

    def format_label(self):
        plan = self.timeline.plan
        codec = CODECS[plan.get("video_codec", "h264")]
        device = DEVICES[plan.get("encode_on", "auto")]
        self.format_button.setText(f"{codec} · {device}")

    def output_settings(self):
        from .output import OutputSettings

        self.transport.pause()
        dialog = OutputSettings(self)
        if dialog.exec():
            self.timeline.plan.update(
                video_codec=dialog.codec.currentData(),
                encode_on=dialog.device.currentData(),
                portrait_fit=dialog.portrait.currentData(),
                include_captions=dialog.include.isChecked(),
            )
            self.format_label()
            self.ratio.setCurrentText(dialog.ratio.currentText())
            self.refresh_still()
            self.fit_editor(self.app.stack.width() - 28)
            self.schedule_draft()
        dialog.deleteLater()

    def add_file(self):
        self.transport.pause()
        paths, _ = QFileDialog.getOpenFileNames(self.app, "Append local videos", "", VIDEOS)
        choose_recordings(self.app, paths, append=True)

    def import_recordings(self, paths, append=False):
        if self.app.busy or not self.preserve_edit():
            return
        paths = tuple(paths)
        existing = self.timeline.clips.copy() if append and self.timeline else []
        folder = self.folder

        def work():
            clips = inspect_recordings(paths, self.app.controls)
            check_duration(existing + clips)
            if existing:
                return clips, None
            with Store(folder) as store:
                if self.app.controls.stop.is_set():
                    raise InterruptedError("Import cancelled")
                return clips, publish_recordings(store, clips)

        def done(result):
            clips, plan = result
            durations = {c["source"]: c["end"] for c in clips}
            if existing:
                self.timeline.replace_sequence(self.list.currentRow(), existing + clips)
                self.durations.update(durations)
                self.app.show_page("Editor")
                self.rebuild(len(existing))
                self.list.setFocus()
                self.app.status.setText(f"Appended {len(clips)}. Ctrl+Z removes this group.")
            elif not self.app.isVisible() or self.app.isMinimized():
                self.app.ready({"edl": str(plan), "events": len(clips)})
            elif self.load(plan, durations=durations):
                self.schedule_draft()
                self.app.status.setText(
                    "Recording ready. Set In and Out, then preview with Ctrl+P."
                    if len(clips) == 1
                    else f"Opened {len(clips)} recordings. Ctrl+Up or Ctrl+Down reorders a cut."
                )

        self.app.run("Import videos", work, done)

    def append(self, clip):
        if not self.trim():
            return
        check_duration([*self.timeline.clips, clip])
        index = self.timeline.append(self.list.currentRow(), clip)
        self.rebuild(index)
        self.app.show_page("Editor")

    def append_item(self, item):
        if self.app.busy:
            return
        if self.timeline is None:
            self.load(item["edl"], item, reconnect=True)
            return
        try:
            self.append(self.match(Timeline(item["edl"]), item))
        except (OSError, ValueError) as exc:
            self.app.status.setText(str(exc))

    def sync_style(self, name):
        self.style.blockSignals(True)
        self.style.setCurrentText(name)
        self.style.blockSignals(False)
        self.refresh_still()
        self.schedule_draft()

    def refresh_still(self):
        if self.current():
            self.transport.pause(False)
            self.request_frame()

    def schedule_draft(self):
        if self.timeline and self.draft:
            self.autosave.start()

    def switch_folder(self):
        if self.timeline:
            self.draft = Path(self.folder) / "drafts" / f"{uuid4().hex}.edl.json"
            self.drafts_button.setToolTip("Next change saves to the new library")
        self.page = 0
        self.search.clear()
        self.refresh()

    def preserve_edit(self):
        """Retry a failed timed save before switching projects or closing."""
        if not self.trim():
            self.app.show_page("Editor")
            self.fields[1].setFocus()
            return False
        if self.autosave.isActive() or self.draft_failed:
            if not self.flush_draft():
                self.app.show_page("Editor")
                self.save_button.setFocus()
                return False
        return True

    def flush_draft(self):
        self.autosave.stop()
        if not self.draft:
            return True
        temp = self.draft.with_name(uuid4().hex + ".tmp")
        try:
            self.draft.parent.mkdir(parents=True, exist_ok=True)
            self.write(temp)
            try:
                temp.replace(self.draft)
            except OSError:
                with suppress(OSError):
                    temp.unlink(missing_ok=True)
                raise
            self.draft_failed = False
            self.drafts_button.setToolTip("Last autosave " + datetime.now().strftime("%H:%M:%S"))
            return True
        except (OSError, ValueError) as exc:
            self.draft_failed = True
            self.app.status.setText("Autosave failed. Use Save a copy. " + str(exc)[:85])
            return False

    def resume(self):
        if self.app.busy or not self.preserve_edit():
            return
        try:
            draft = next((d for d in drafts_in(self.folder) if not d.missing), None)
            if draft is None:
                self.app.status.setText(
                    "No usable draft in this library. Open Editor → Browse drafts to locate moved recordings."
                )
                return
            if draft.path == self.draft:
                self.app.show_page("Editor")
                self.list.setFocus()
            elif not self.load(draft.path):
                return
            self.app.status.setText(f"Resumed draft · {draft.title}")
        except OSError as exc:
            self.app.status.setText(str(exc))

    def drafts(self):
        self.transport.pause()
        if self.app.busy or not self.preserve_edit():
            return
        browser = DraftBrowser(self)
        if browser.exec() and browser.path:
            self.load(browser.path, reconnect=True)
        browser.deleteLater()

    def pick(self):
        self.transport.pause()
        path, _ = QFileDialog.getOpenFileName(self.app, "Open edit list", "", "Edit lists (*.json)")
        if path:
            self.load(path, reconnect=True)

    def locate(self, missing):
        self.transport.pause()
        dialog = LocateRecordings(self, missing)
        dialog.exec()
        checked = dialog.checked
        dialog.deleteLater()
        if not checked:
            self.app.status.setText("Reconnection cancelled. The current edit is unchanged.")
        return checked

    def save_repair(self):
        if self.flush_draft():
            self.app.status.setText(
                "Recordings reconnected in a new draft. Review the cuts and use Ctrl+S for a named copy."
            )

    @staticmethod
    def match(plan, item):
        for c in plan.clips:
            if (
                c["source"] == item["path"]
                and abs(c["start"] - item["offset"]) < 0.001
                and abs(c["end"] - c["start"] - item["duration"]) < 0.01
                and (
                    # A replay is unique by file. Its edit may be anchored to
                    # any of several triggers sharing this capture window.
                    Path(c["source"]).parent == Path(item.get("edl", "")).parent
                    or (
                        c.get("label", item["label"]) == item["label"]
                        and ("moment" not in c or c["moment"] == item.get("moment", c["moment"]))
                    )
                )
            ):
                return c
        raise ValueError("Source clip no longer matches this edit list")

    def load(self, path, item=None, *, durations=None, reconnect=False):
        if self.app.busy:
            self.app.status.setText("Finish capture before editing.")
            return
        if not self.preserve_edit():
            return False
        try:
            plan = Timeline(path)
            if item:
                plan.clips[:] = [self.match(plan, item)]
            check_duration(plan.clips)
            missing = missing_recordings(plan.clips)
            if missing:
                if not reconnect:
                    raise ValueError(
                        f"Missing recording. Use Open edit to locate {Path(next(iter(missing))).name}."
                    )
                checked = self.locate(missing)
                if not checked:
                    return False
                plan.clips[:] = repaired_clips(plan.clips, checked)
                durations = {str(m.path): m.duration for m in checked.values()}
                if missing_recordings(plan.clips):
                    raise ValueError("A recording moved during the check. Open the edit again.")
            self.draft = None
            self.clear_previews()
            if durations:
                self.durations.update(durations)
            self.transport.close()
            self.sequence.zoom = 1
            self.timeline = plan
            self.start_panel.hide()
            self.workspace.show()
            self.reviewed_mix = False
            self.format_label()
            self.ratio.blockSignals(True)
            self.ratio.setCurrentText(plan.plan["aspect_ratio"])
            self.ratio.blockSignals(False)
            self.style.blockSignals(True)
            self.style.setCurrentText(plan.plan.get("style", self.app.values["style"]))
            self.style.blockSignals(False)
            self.side.setCurrentIndex(self.side.findData(plan.plan.get("short_side", 1080)))
            fps = plan.plan["output_fps"]
            if self.fps.findData(fps) < 0:
                self.fps.addItem(str(fps), fps)
            self.fps.setCurrentIndex(self.fps.findData(fps))
            self.app.show_page("Editor")
            self.rebuild(0)
            self.list.setFocus()
            self.draft = Path(self.folder) / "drafts" / f"{uuid4().hex}.edl.json"
            if missing:
                self.save_repair()
            return True
        except (ValueError, OSError, RuntimeError) as exc:
            self.app.status.setText(str(exc))

    def describe_cut(self, item, n, clip):
        length = clip["end"] - clip["start"]
        name = clip.get("label", Path(clip["source"]).name)
        item.setText(
            f"{n:02}   {name[:22] + ('…' if len(name) > 22 else '')}\n        {length:.2f} s"
        )
        item.setToolTip(f"{name}\n{clip['source']}\n{clip['start']:.3f} – {clip['end']:.3f} s")
        item.setData(
            Qt.ItemDataRole.AccessibleTextRole,
            f"Cut {n} of {len(self.timeline.clips)}, {name}, "
            f"in {clip['start']:.3f}, out {clip['end']:.3f} seconds",
        )
        if n > 1 and clip.get("transition", "cut") != "cut":
            item.setText(item.text() + "   ·   " + clip["transition"].title())
        if clip.get("track"):
            item.setText(item.text() + "   ·   Tracked")

    def update_total(self):
        self.sequence.rebuild()
        count = self.list.count()
        total = self.sequence.times[-1]
        self.total.setText(f"{count} cut{'s' if count != 1 else ''}    /    {total:.2f} seconds")

    def rebuild(self, index, position=None):
        self.transport.pause(False)
        self.field_row = None
        self.list.blockSignals(True)
        self.list.clear()
        for n, clip in enumerate(self.timeline.clips, 1):
            item = QListWidgetItem()
            self.describe_cut(item, n, clip)
            self.list.addItem(item)
        self.list.blockSignals(False)
        self.update_total()
        self.show_timeline()
        self.new_position = position
        self.list.setCurrentRow(index)
        self.reload_thumbs.start()
        self.schedule_draft()

    def thumbnails(self):
        if not self.timeline or not self.list.isVisible() or not self.app.values["show_thumbs"]:
            return
        # Decode only visible rows. Keep icons bounded when browsing long sessions.
        first = max(0, self.list.indexAt(QPoint(2, 6)).row())
        for i in range(first, min(first + 10, self.list.count())):
            item = self.list.item(i)
            clip = self.timeline.clips[i]
            key = (clip["source"], clip["start"], clip["end"])
            if key in self.thumbs:
                item.setIcon(self.thumbs[key])
            elif item.icon().isNull() and key not in self.pending.values():
                self.pending[self.workers.submit(preview, clip)] = key
                self.timer.start(65)

    def selected(self):
        # Commit the previous row without replacing QListWidget items during a Qt selection signal.
        if not self.trim():
            self.list.blockSignals(True)
            self.list.setCurrentRow(self.field_row)
            self.list.blockSignals(False)
            self.new_position = None
            return
        self.field_row = self.list.currentRow()
        clip = self.current()
        self.controls()
        if not clip:
            return
        if (
            clip["source"] not in self.durations
            and Path(clip["source"]) not in self.pending.values()
        ):
            self.pending[self.workers.submit(probe, clip["source"])] = Path(clip["source"])
            self.timer.start(50)
        self.reset_trim()
        self.transport.set_clip(clip, self.new_position)
        self.fit_editor(self.app.stack.width() - 28)
        self.new_position = None
        if not self.transport.advancing:
            self.poster.setText("Loading preview…")
            self.request_frame()
        if "moment" in clip:
            label = clip.get("label", "Event")
            label = label[:65] + ("…" if len(label) > 65 else "")
            score = f"    ·    Rank score {clip['score']:.2f}" if "score" in clip else ""
            where = "" if clip["start"] <= clip["moment"] < clip["end"] else " (outside trim)"
            self.hint.setText(f"{label}    ·    {clip['moment']:.3f} s{where}{score}")
        else:
            self.hint.setText(
                "K plays the sequence   ·   I / O set points   ·   S splits   ·   Ctrl+P previews your edits"
            )

    def cancel_still(self):
        for task, target in list(self.pending.items()):
            if target is self.poster:
                task.cancel()
                del self.pending[task]

    def request_frame(self):
        if not (clip := self.current()) or self.transport.playing:
            return
        self.cancel_still()
        pos = self.transport.scrub.value() / 1000
        try:
            info = Path(clip["source"]).stat()
            self.frame_key = (
                clip["source"],
                info.st_mtime_ns,
                info.st_size,
                clip["start"],
                clip["end"],
                pos,
                self.style.currentText(),
                self.ratio.currentText(),
                self.timeline.plan.get("portrait_fit", "crop"),
                repr(clip.get("track")),
            )
        except OSError:
            self.frame_key = None
        if self.frame_key in self.stills:
            self.cache_hits += 1
            self.stills.move_to_end(self.frame_key)
            self.transport.show(self.stills[self.frame_key])
            return
        self.cache_misses += 1
        self.pending[
            self.workers.submit(
                still,
                clip,
                pos,
                self.style.currentText(),
                self.ratio.currentText(),
                self.timeline.plan.get("portrait_fit", "crop"),
            )
        ] = self.poster
        self.timer.start(50)

    def step(self, delta):
        if self.current():
            self.transport.pause(False)
            bar = self.transport.scrub
            # Round an absolute frame position, so 60 steps at 60 fps cover
            # exactly one second even though the slider uses milliseconds.
            fps = self.fps.currentData()
            offset = bar.value() - bar.minimum()
            frame = round(offset * fps / 1000)
            target = round(frame * 1000 / fps)
            if (target - offset) * delta <= 0:
                target = round((frame + delta) * 1000 / fps)
            bar.setValue(bar.minimum() + target)

    def mark(self, index):
        if self.current():
            self.transport.pause()
            bar = self.transport.scrub
            # End is exclusive. Marking the last playable millisecond should retain it.
            value = (
                self.current()["end"]
                if index and bar.value() == bar.maximum()
                else bar.value() / 1000
            )
            self.fields[index].setValue(value)
            self.app.status.setText(
                "Apply now or keep editing to use these points. Esc in a field resets them."
            )

    def split(self):
        i = self.list.currentRow()
        if i < 0 or not self.trim():
            return
        try:
            index = self.timeline.split(
                i, self.transport.scrub.value() / 1000, self.fps.currentData()
            )
            self.rebuild(index)
        except ValueError as exc:
            self.app.status.setText(str(exc))

    def undo(self, redo=False):
        if self.current() and self.pending_trim():
            self.reset_trim()
            self.app.status.setText("Pending trim reset.")
            return
        if self.current() and (self.timeline.future if redo else self.timeline.past):
            self.rebuild(self.timeline.restore(self.list.currentRow(), redo))

    def change(self, step):
        i = self.list.currentRow()
        if i < 0 or not self.trim():
            return
        try:
            if step:
                i = self.timeline.move(i, step)
            else:
                self.timeline.remove(i)
            self.rebuild(min(i, len(self.timeline.clips) - 1))
        except ValueError as exc:
            self.app.status.setText(str(exc))

    def reset_trim(self):
        if clip := self.current():
            self.fields[0].setValue(clip["start"])
            self.fields[1].setValue(clip["end"])
            self.displayed = tuple(field.value() for field in self.fields)

    def pending_trim(self):
        return (
            self.field_row is not None
            and self.field_row >= 0
            and any(
                field.value() != old for field, old in zip(self.fields, self.displayed, strict=True)
            )
        )

    def trim_cut(self, i, start, end):
        clips = self.timeline.clips
        limit = self.durations.get(clips[i]["source"])
        if limit and end > limit + 0.001:
            raise ValueError(f"This recording ends at {limit:.3f} s. Move Out earlier.")
        if end - start < 1 / self.fps.currentData() - 1e-7:
            raise ValueError("Keep at least one frame between In and Out.")
        proposed = clips.copy()
        proposed[i] = clips[i] | {"start": start, "end": end}
        check_duration(proposed)
        self.timeline.trim(i, start, end)

    def trim(self):
        if not self.pending_trim():
            return True
        i = self.field_row
        clip = self.timeline.clips[i]
        try:
            # Preserve exact sub-millisecond bounds on whichever side was left untouched.
            start, end = (
                field.value() if field.value() != old else clip[key]
                for field, old, key in zip(
                    self.fields, self.displayed, ("start", "end"), strict=True
                )
            )
            self.trim_cut(i, start, end)
        except ValueError as exc:
            self.transport.pause(False)
            self.app.status.setText(f"{exc} Fix the trim or press Esc in a field.")
            self.fields[1].setFocus()
            return False
        if self.list.currentRow() == i:
            self.rebuild(i, self.transport.scrub.value())
        else:
            item = self.list.item(i)
            self.describe_cut(item, i + 1, self.timeline.clips[i])
            item.setIcon(QIcon())
            self.update_total()
            self.reload_thumbs.start()
            self.schedule_draft()
        return True

    def write(self, dest):
        side = self.side.currentData()
        self.timeline.write(
            dest,
            self.ratio.currentText(),
            self.fps.currentData(),
            style=self.style.currentText(),
            size=side if side in (720, 1080, 1440, 2160) else None,
        )

    def save_plan(self):
        if self.timeline and self.trim():
            dest, _ = QFileDialog.getSaveFileName(
                self.app, "Save new edit list", "", "Edit list (*.json)"
            )
            if dest:
                try:
                    if not Path(dest).suffix:
                        dest += ".json"
                    self.write(dest)
                    self.draft_failed = False
                    self.app.status.setText(f"Saved {dest}")
                except (OSError, ValueError) as exc:
                    self.app.status.setText(str(exc))

    def ready_to_render(self):
        if not self.timeline or self.app.busy or not self.trim():
            return False
        try:
            missing = missing_recordings(self.timeline.clips)
        except (OSError, ValueError) as exc:
            self.app.status.setText(f"Cannot check recordings. {exc}")
            return False
        if missing:
            if not self.preserve_edit():
                return False
            checked = self.locate(missing)
            if not checked:
                return False
            index = self.list.currentRow()
            try:
                updated = repaired_clips(self.timeline.clips, checked)
                if missing_recordings(updated):
                    raise ValueError("A recording moved during the check. Try again.")
                self.timeline.replace_sequence(index, updated)
            except (OSError, ValueError) as exc:
                self.app.status.setText(str(exc))
                return False
            self.clear_previews()
            self.durations.update({str(m.path): m.duration for m in checked.values()})
            self.draft = Path(self.folder) / "drafts" / f"{uuid4().hex}.edl.json"
            self.reviewed_mix = False
            self.rebuild(index, self.transport.scrub.value())
            self.save_repair()
            self.list.setFocus()
            return False
        if not self.reviewed_mix and "mix" in self.timeline.plan:
            mix = self.timeline.plan["mix"]
            if any(key in mix and mix[key]["volume"] for key in ("voice", "music", "mic")):
                self.app.status.setText("Review the saved audio mix before rendering.")
                self.audio()
                return self.reviewed_mix
        return True

    def review(self):
        from .review import Review, build_preview

        if not self.ready_to_render():
            return
        plan = self.timeline.plan | dict(
            aspect_ratio=self.ratio.currentText(),
            style=self.style.currentText(),
            output_fps=self.fps.currentData(),
        )

        def show(folder):
            with folder:
                dialog = Review(self, plan, folder)
                if dialog.exec():
                    index, position = dialog.point
                    self.list.setCurrentRow(index)
                    self.transport.scrub.setValue(position)
                dialog.deleteLater()
            self.app.status.setText("Preview closed. Your edit is ready.")

        self.app.run("Preview", lambda: build_preview(plan, self.app.controls), show)

    def export(self, path=None, *, cover=None):
        from ..editor.package import VIDEO_NAME, export_package

        if not self.ready_to_render():
            return
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self.app,
                "Export a new MP4",
                suggested_video(self.folder),
                "MP4 (*.mp4)",
            )
            if path and not Path(path).suffix:
                path += ".mp4"
        if not path:
            return
        try:
            destination = local_path(path)
            if destination.exists() or destination.is_symlink():
                raise ValueError(
                    "That name is already in use. Choose a new name to keep both copies."
                )
            if cover is None and destination.suffix.lower() != ".mp4":
                raise ValueError("Choose a new file ending in .mp4.")
            directory = Path(self.folder) / "edits"
            directory.mkdir(exist_ok=True, parents=True)
            plan = directory / f"{uuid4().hex}.edl.json"
            self.write(plan)
            size, style, home = self.side.currentData(), self.style.currentText(), self.folder

            video = Path(path) / VIDEO_NAME if cover is not None else path

            def work():
                encoders = []
                options = dict(controls=self.app.controls, on_encoder=encoders.append)
                try:
                    if cover is not None:
                        project = export_package(plan, path, cover, **options)
                    else:
                        project = render(plan, path, size, style, **options)
                except Exception:
                    with suppress(OSError):
                        plan.unlink(missing_ok=True)
                    raise
                summary = f"Exported with {encoders[0]}"
                if failed := self.app.controls.metrics.get("fallback_from"):
                    summary += f" after {failed} failed"
                return remember_export(home, project, video, f"{summary} · {path}")

            self.app.run("Export", work, lambda message: self.exported(str(video), message))
        except (ValueError, OSError) as exc:
            self.app.status.setText(str(exc))

    def clear_previews(self):
        # Keep library cards independent from editor jobs. A completed probe
        # or thumbnail for an old project must never update the next one.
        for future, target in list(self.pending.items()):
            if target is self.poster or isinstance(target, (tuple, Path)):
                future.cancel()
                del self.pending[future]
        self.thumbs.clear()
        self.stills.clear()
        self.durations.clear()

    def close(self):
        self.autosave.stop()
        self.timer.stop()
        self.transport.close()
        self.reload_thumbs.stop()
        self.workers.shutdown(wait=False, cancel_futures=True)
