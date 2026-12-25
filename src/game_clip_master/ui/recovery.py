"""Keyboard-navigable local draft search and explicit replacement of missing videos."""

from pathlib import Path
from threading import Event

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
)

from ..editor.recovery import RecordingError, drafts_in, match_folder, verify_recordings
from .imports import VIDEOS
from .playback import timecode
from .widgets import box, button, row, text


class FileList(QListWidget):
    def keyPressEvent(self, event):
        # Qt can propagate the same Enter to the dialog's newly enabled default
        # button after the file picker closes. One press must perform one action.
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            event.accept()
            if not event.isAutoRepeat() and self.currentItem() is not None:
                self.itemActivated.emit(self.currentItem())
            return
        super().keyPressEvent(event)


def file_list(form, label):
    items = FileList()
    items.setAccessibleName(label)
    items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    items.setTextElideMode(Qt.TextElideMode.ElideMiddle)
    form.addWidget(items, 1)
    return items


def path_field(form, title):
    field = QLineEdit()
    field.setReadOnly(True)
    field.setAccessibleName(title)
    form.addWidget(field)
    return field


class LocalDialog(QDialog):
    """Keep disk reads and FFprobe off the Qt thread, including during shutdown."""

    def __init__(self, editor):
        super().__init__(editor.app)
        self.workers = editor.workers
        self.pending = None
        self.timer = QTimer(self, interval=65)
        self.timer.timeout.connect(self.poll)
        self.finished.connect(self.stop)

    def submit(self, work, *args, done):
        self.on_complete = done
        self.cancel = Event()
        self.pending = self.workers.submit(work, *args, self.cancel)
        self.timer.start()

    def stop(self):
        self.timer.stop()
        if self.pending is not None:
            self.cancel.set()
            self.pending.cancel()
            self.pending = None

    def poll(self):
        if self.pending is not None and self.pending.done():
            self.timer.stop()
            task, self.pending = self.pending, None
            self.on_complete(task)


class DraftBrowser(LocalDialog):
    def __init__(self, editor):
        super().__init__(editor)
        self.setWindowTitle("Browse drafts")
        self.resize(660, 488)
        self.drafts = []
        self.path = None
        form = box(self, pad=18, gap=10)
        heading = row(form)
        text(heading, "Browse drafts", "headline")
        heading.addStretch()
        root = Path(editor.folder) / "drafts"
        button(
            heading, "Open folder", lambda: editor.open_folder(root), "compact", "folder"
        ).setEnabled(root.is_dir())
        self.search = QLineEdit()
        self.search.setAccessibleName("Search drafts by title or recording name")
        self.search.setPlaceholderText("Search by title or recording name")
        self.search.setClearButtonEnabled(True)
        form.addWidget(self.search)
        self.status = text(form, "Reading local drafts…", "mint", True)
        self.items = file_list(form, "Saved drafts, newest first")
        self.description = text(form, "", "sub")
        # Unbroken recording names must never set the minimum dialog width.
        self.description.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.location = path_field(form, "Selected draft path")
        bar = row(form)
        bar.addStretch()
        button(bar, "Cancel", self.reject, "compact")
        self.confirm = button(bar, "Open draft", self.open_current, "primary")
        self.confirm.setEnabled(False)
        self.confirm.setDefault(True)
        self.search.textChanged.connect(self.filter)
        for key, step in (("Up", -1), ("Down", 1)):
            shortcut = QShortcut(QKeySequence(key), self.search)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(lambda step=step: self.move_selection(step))
        self.items.currentRowChanged.connect(self.describe)
        self.items.itemActivated.connect(self.open_current)
        self.search.setFocus()
        self.submit(
            lambda folder, stop: list(drafts_in(folder, stop)), editor.folder, done=self.completed
        )

    def completed(self, task):
        try:
            self.drafts = task.result()
        except (OSError, ValueError, RuntimeError):
            self.status.setText("Could not read drafts. Check the library folder in Settings.")
            return
        self.filter()

    def filter(self):
        if self.pending is not None:
            return
        term = self.search.text().strip().casefold()
        self.items.clear()
        self.matches = []
        for draft in self.drafts:
            if term and not any(term in part.casefold() for part in (draft.title, *draft.names)):
                continue
            self.matches.append(draft)
            state = f"{draft.missing} missing" if draft.missing else "Ready"
            stamp = draft.saved.strftime("%d %b %Y   %H:%M")
            duration = timecode(round(draft.seconds * 1000))
            cuts = "1 cut" if draft.cuts == 1 else f"{draft.cuts} cuts"
            item = QListWidgetItem(
                f"{state}    ·    {draft.title}\n{stamp}    ·    {cuts}    ·    {duration}"
            )
            item.setToolTip(str(draft.path))
            self.items.addItem(item)
        count = len(self.matches)
        total = "1 draft" if len(self.drafts) == 1 else f"{count} of {len(self.drafts)} drafts"
        self.status.setText(
            f"{total}    ·    Newest first    ·    ↑ ↓ to select, Enter to open"
            if count
            else "No matches. Try a different name."
            if self.drafts
            else "No readable drafts here. Apply an edit to create one."
        )
        self.items.setCurrentRow(0 if count else -1)
        self.describe(self.items.currentRow())

    def move_selection(self, step):
        index = self.items.currentRow() + step
        if 0 <= index < self.items.count():
            self.items.setCurrentRow(index)

    def describe(self, index):
        self.confirm.setEnabled(index >= 0)
        if index < 0:
            self.description.clear()
            self.description.setAccessibleName("")
            self.description.setToolTip("")
            self.location.clear()
            self.confirm.setText("Open draft")
            return
        draft = self.matches[index]
        self.location.setText(str(draft.path))
        names = ", ".join(draft.names[:3])
        if len(draft.names) > 3:
            names += f" and {len(draft.names) - 3} more"
        self.description.setToolTip(names)
        self.description.setAccessibleName(names)
        self.fit_names()
        self.confirm.setText("Locate recordings" if draft.missing else "Open draft")

    def fit_names(self):
        label = self.description
        label.setText(
            label.fontMetrics().elidedText(
                label.accessibleName(),
                Qt.TextElideMode.ElideMiddle,
                max(0, label.contentsRect().width() - 6),
            )
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_names()

    def open_current(self):
        index = self.items.currentRow()
        if index >= 0:
            self.path = self.matches[index].path
            self.accept()


class LocateRecordings(LocalDialog):
    def __init__(self, editor, missing):
        super().__init__(editor)
        self.setWindowTitle("Locate recordings")
        self.resize(690, 520)
        self.missing = missing
        self.paths = list(missing)
        self.replacements = {}
        self.checked = {}
        form = box(self, pad=18, gap=9)
        text(form, "Locate recordings", "headline")
        text(
            form,
            "Choose the same videos in their new locations. Check each match before opening. Saved edits and source files stay untouched.",
            "sub",
            True,
        )
        self.items = file_list(form, "Missing recordings and proposed files")
        for _ in self.paths:
            self.items.addItem(QListWidgetItem())
        self.items.itemActivated.connect(self.choose)
        self.items.currentRowChanged.connect(self.selected)

        def location(title):
            line = row(form)
            text(line, title, "sub").setMinimumWidth(150)
            return path_field(line, title)

        self.old = location("Original location")
        self.new = location("Proposed location")
        self.new.setPlaceholderText("No video chosen")
        bar = row(form)
        self.choose_button = button(bar, "Choose video", self.choose, "compact", "folder")
        self.match_button = button(bar, "Match folder", self.folder, "compact")
        self.match_button.setToolTip(
            "Match unique filenames in one folder. Review matches before opening."
        )
        bar.addStretch()
        self.count = text(bar, "", "mint")
        self.status = text(
            form,
            "Select a row and choose a video, or match exact filenames in one folder.",
            "sub",
            True,
        )
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByKeyboard)
        bar = row(form)
        bar.addStretch()
        button(bar, "Cancel", self.reject, "compact")
        self.confirm = button(bar, "Check and open", self.check, "primary")
        self.confirm.setDefault(True)
        self.items.setCurrentRow(0)
        self.items.setFocus()
        self.refresh()

    def selected(self, index):
        if index >= 0:
            source = self.paths[index]
            self.old.setText(source)
            self.new.setText(self.replacements.get(source, ""))

    def refresh(self):
        for i, source in enumerate(self.paths):
            item = self.items.item(i)
            path = self.replacements.get(source)
            state = "Chosen" if path else "Missing"
            name = Path(source).name
            item.setText(
                f"{state}    ·    {name}    ·    Used through {self.missing[source]:.3f} s"
            )
            info = source + (f"\nProposed file  {path}" if path else "")
            item.setToolTip(info)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, item.text() + "\n" + info)
        self.selected(self.items.currentRow())
        self.count.setText(f"{len(self.replacements)} of {len(self.paths)} chosen")
        self.confirm.setEnabled(len(self.replacements) == len(self.paths))

    def choose(self):
        if self.pending is not None or self.items.currentRow() < 0:
            return
        source = self.paths[self.items.currentRow()]
        path, _ = QFileDialog.getOpenFileName(self, "Choose the moved video", "", VIDEOS)
        if path:
            self.replacements[source] = path
            self.refresh()
            self.status.setText(
                "Check the proposed paths. Duration alone cannot confirm the video is the same."
            )
            self.items.setCurrentRow(
                next(
                    (i for i, p in enumerate(self.paths) if p not in self.replacements),
                    self.items.currentRow(),
                )
            )

    def folder(self):
        directory = QFileDialog.getExistingDirectory(self, "Choose a folder of moved recordings")
        if directory:
            self.busy("Looking for matching filenames…")
            self.submit(match_folder, self.paths, directory, done=self.matched)

    def matched(self, task):
        self.choose_button.setEnabled(True)
        self.match_button.setEnabled(True)
        try:
            proposals = task.result()
            before = len(self.replacements)
            self.replacements = proposals | self.replacements
            self.status.setText(
                f"Matched {len(self.replacements) - before}. Review the paths and choose unmatched or duplicate names individually."
            )
        except (OSError, ValueError, RuntimeError) as exc:
            self.status.setText(str(exc)[:140])
        self.refresh()

    def busy(self, message):
        self.status.setText(message)
        for button_ in (self.choose_button, self.match_button, self.confirm):
            button_.setEnabled(False)

    def check(self):
        if self.pending is not None or not self.confirm.isEnabled():
            return
        self.busy("Checking video streams and cut lengths…")
        self.submit(verify_recordings, self.missing, self.replacements.copy(), done=self.completed)

    def completed(self, task):
        self.choose_button.setEnabled(True)
        self.match_button.setEnabled(True)
        self.refresh()
        try:
            result = task.result()
        except RecordingError as exc:
            self.items.setCurrentRow(self.paths.index(exc.source))
            self.status.setText(str(exc))
            self.status.setFocus()
        except (OSError, ValueError, RuntimeError) as exc:
            self.status.setText(str(exc)[:140])
        else:
            self.checked = result
            self.accept()
