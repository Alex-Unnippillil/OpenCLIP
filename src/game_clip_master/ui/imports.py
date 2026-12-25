"""Local recording and sidecar import dialogs, shared with the editor."""

import math
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QDialog, QFileDialog, QLineEdit, QListWidget, QListWidgetItem

from ..games import GAMES
from ..media import VIDEO, local_path
from ..moments import highlights, import_events
from ..vision.models import inventory
from .widgets import box, button, choice, row, text

VIDEOS = "Video (*.mkv *.mp4 *.mov *.webm *.avi *.m4v *.ts)"


def dropped_videos(mime):
    """Accept an entire file selection or none of it. Never navigate remote URLs."""
    if not mime.hasUrls():
        return ()
    paths = []
    for url in mime.urls():
        if not url.isLocalFile() or url.host() or url.hasQuery() or url.hasFragment():
            return ()
        path = url.toLocalFile()
        if path.startswith(("//", "\\")) or Path(path).suffix.lower() not in VIDEO:
            return ()
        paths.append(str(Path(path)))
    return tuple(paths)


def parse_marks(value):
    if not value.strip():
        return ()
    times = tuple(float(t) for t in value.split(","))
    if not all(math.isfinite(t) and t >= 0 for t in times):
        raise ValueError("Expected nonnegative times.")
    return times


class RecordingOrder(QDialog):
    """Let the user confirm file order before changing an edit or creating a session."""

    def __init__(self, app, paths, append):
        super().__init__(app)
        self.setWindowTitle("Arrange recordings")
        self.resize(580, 438)
        form = box(self, pad=18, gap=10)
        text(form, "Arrange recordings", "headline")
        text(
            form, "One cut per file, in the order below. The originals stay in place.", "sub", True
        )
        self.items = QListWidget()
        self.items.setAccessibleName("Recordings in timeline order")
        self.items.setAccessibleDescription(
            "Ctrl+Up or Ctrl+Down moves a file. Delete removes it from this list."
        )
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.items.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        form.addWidget(self.items, 1)
        for path in paths:
            item = QListWidgetItem(Path(path).name)
            item.setToolTip(str(path))
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            item.setData(Qt.ItemDataRole.AccessibleTextRole, str(path))
            self.items.addItem(item)
        self.location = text(form, "", "small", True)
        self.location.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByKeyboard)
        bar = row(form)
        self.up = button(bar, "Move up", lambda: self.move(-1), "compact")
        self.down = button(bar, "Move down", lambda: self.move(1), "compact")
        self.remove = button(bar, "Remove", lambda: self.move(0), "compact")
        bar.addStretch()
        self.position = text(bar, "", "mint")
        for key, step in (("Ctrl+Up", -1), ("Ctrl+Down", 1), ("Delete", 0)):
            shortcut = QShortcut(QKeySequence(key), self.items)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(lambda step=step: self.move(step))
        modes = {"new": "Start a new edit"}
        if app.library.timeline:
            modes["append"] = "Append to the current edit"
        self.destination = choice(
            form, modes, "append" if append else "new", name="Import destination"
        )
        self.destination.setVisible(len(modes) > 1)
        self.items.currentRowChanged.connect(self.selected)
        self.items.setCurrentRow(0)
        self.items.setFocus()
        bar = row(form)
        bar.addStretch()
        button(bar, "Cancel", self.reject, "compact")
        button(bar, "Import recordings", self.accept, "primary").setDefault(True)

    def selected(self, index):
        n = self.items.count()
        self.up.setEnabled(index > 0)
        self.down.setEnabled(0 <= index < n - 1)
        self.remove.setEnabled(n > 1)
        if index >= 0:
            self.position.setText(f"{index + 1} of {n}")
            self.location.setText(self.items.item(index).toolTip())

    def move(self, delta):
        i, n = self.items.currentRow(), self.items.count()
        if i < 0 or n < 2 or not 0 <= i + delta < n:
            return
        item = self.items.takeItem(i)
        if delta:
            self.items.insertItem(i + delta, item)
        self.items.setCurrentRow(min(i + delta, self.items.count() - 1))
        self.selected(self.items.currentRow())
        self.items.setFocus()

    def paths(self):
        return tuple(
            self.items.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.items.count())
        )


def choose_recordings(app, paths, *, append=False):
    if not paths or app.busy:
        return
    if len(paths) == 1 and Path(paths[0]).suffix.lower() == ".json" and not append:
        legion_dialog(app, paths[0])
        return
    try:
        if any(local_path(path).suffix.lower() not in VIDEO for path in paths):
            raise ValueError("Select only local videos, or import one Legion JSON file separately.")
    except ValueError as exc:
        app.status.setText(str(exc))
        return
    app.library.transport.pause()
    if len(paths) > 1:
        dialog = RecordingOrder(app, paths, append)
        if dialog.exec():
            app.library.import_recordings(
                dialog.paths(), dialog.destination.currentData() == "append"
            )
        dialog.deleteLater()
    elif append:
        app.library.import_recordings(paths, True)
    else:
        import_dialog(app, paths[0])


def import_dialog(app, path):
    dialog = QDialog(app)
    dialog.setWindowTitle("Import video")
    form = box(dialog, pad=20, gap=12)
    dialog.setMinimumWidth(480)
    text(form, Path(path).name, "headline", True)
    modes = {"full": "Edit full recording"}
    if app.library.timeline:
        modes["append"] = "Append to the current edit"
    modes.update(
        {
            "auto": "Auto highlights · build a timeline",
            "rank": "Find highlights · activity or AI search",
            "motion": "Look for motion",
            **{k: g.name for k, g in GAMES.items()},
        }
    )
    mode = choice(form, modes, "full", name="Import mode")
    explanation = text(form, "", "sub", True)
    marks = QLineEdit()
    marks.setAccessibleName("Optional marks in seconds, separated by commas")
    marks.setPlaceholderText("Optional marks in seconds, e.g. 15, 56.5")
    form.addWidget(marks)
    message = text(form, "", "watch", True)
    bar = row(form)
    bar.addStretch()
    button(bar, "Cancel", dialog.reject)
    submit = button(bar, "Import", dialog.accept, "primary")
    submit.setDefault(True)

    def update():
        key = mode.currentData()
        explanation.setText(
            {
                "full": "Start a new timeline with the entire recording. Trim or export immediately.",
                "append": "Add this video after the last cut. Undo with Ctrl+Z.",
                "auto": "Suggest cuts from motion and audio changes. Review them before exporting.",
                "rank": "Rank moments by activity or search with a locally installed model.",
                "motion": "Mark movement peaks. This scan can also include menus and transitions.",
            }.get(key, "Scan the file for events from the selected game profile.")
        )
        use_marks = key not in ("full", "append", "rank")
        marks.setVisible(use_marks)
        try:
            if use_marks:
                parse_marks(marks.text())
            message.hide()
            submit.setEnabled(True)
        except ValueError:
            message.setText("Enter seconds from zero, separated by commas. For example, 12, 34.5")
            message.show()
            submit.setEnabled(False)

    mode.currentIndexChanged.connect(update)
    marks.textChanged.connect(update)
    update()
    if dialog.exec():
        key = mode.currentData()
        if key == "rank":
            find_highlights(app, path)
        elif key == "append":
            app.library.import_recordings([path], True)
        else:
            app.import_video(path, key, () if key == "full" else parse_marks(marks.text()))
    dialog.deleteLater()


def find_highlights(app, source):
    dialog = QDialog(app)
    dialog.setWindowTitle("Find highlights")
    dialog.setFixedWidth(510)
    form = box(dialog, pad=23, gap=14)
    text(form, "Find highlights", "headline")
    text(form, Path(source).name, "sub", True)
    models = inventory(app.pref.home)
    engines = {"activity": "Motion + audio"}
    for key, label in (("openclip", "OpenCLIP"), ("mobileclip2", "MobileCLIP2")):
        if models[key]["status"] == "present":
            engines[key] = label
    bar = row(form)
    text(bar, "Rank by", "sub")
    bar.addStretch()
    preferred = {"MobileCLIP2": "mobileclip2", "OpenCLIP": "openclip"}.get(app.values["detector"])
    selected = (
        preferred
        if preferred in engines
        else next((k for k in engines if k != "activity"), "activity")
    )
    engine = choice(bar, engines, selected, name="Rank highlights by")
    query = QLineEdit()
    query.setAccessibleName("Scene description")
    query.setMaxLength(200)
    query.setPlaceholderText("Describe a moment, e.g. a dramatic finish")
    form.addWidget(query)
    note = text(form, "", "sub", True)

    def describe():
        ai = engine.currentData() != "activity"
        query.setEnabled(ai)
        note.setText(
            "Search frames with a local vision model. Leave this blank to look for battles, victories and objectives."
            if ai
            else "Ranks movement and audio changes. For text search, see Settings → Search models."
        )

    engine.currentIndexChanged.connect(describe)
    describe()
    bar = row(form)
    text(bar, "Up to", "sub")
    count = choice(bar, {i: f"{i} cuts" for i in (1, 2, 3, 5, 8, 10, 15, 20, 30)}, 5)
    count.setAccessibleName("Maximum number of cuts")
    bar.addStretch()
    text(bar, "Each", "sub")
    length = choice(bar, {i: f"{i} seconds" for i in (3, 5, 8, 10, 15, 20, 30, 60)}, 8)
    length.setAccessibleName("Seconds per highlight")
    text(
        form,
        "Overlapping suggestions are skipped. Results open in recording order as a new edit.",
        "small",
        True,
    )
    bar = row(form)
    bar.addStretch()
    button(bar, "Cancel", dialog.reject)
    button(bar, "Find highlights", dialog.accept, "primary", "bolt")
    if dialog.exec():
        options = dict(
            engine=engine.currentData(),
            query=query.text() if query.isEnabled() else "",
            count=count.currentData(),
            seconds=length.currentData(),
            device=app.values["device"],
            model_home=app.pref.home,
            index_mb=app.values["index_mb"],
        )
        home = app.values["folder"]
        app.run(
            "Search", lambda: highlights(source, home, controls=app.controls, **options), app.ready
        )


def legion_dialog(app, path):
    dialog = QDialog(app)
    dialog.setWindowTitle("Import Legion highlights")
    dialog.setFixedWidth(510)
    form = box(dialog, pad=23, gap=14)
    text(form, "Legion highlights", "headline")
    text(
        form,
        "Choose the folder holding the video files listed in this JSON. Embedded folder paths are ignored.",
        "sub",
        True,
    )
    bar = row(form)
    folder = QLineEdit(str(Path(path).parent))
    folder.setAccessibleName("Folder containing recordings")
    folder.setReadOnly(True)
    bar.addWidget(folder, 1)

    def browse():
        selected = QFileDialog.getExistingDirectory(
            dialog, "Choose recordings folder", folder.text()
        )
        if selected:
            folder.setText(selected)

    button(bar, "Browse", browse)
    bar = row(form)
    text(bar, "Timestamps", "sub")
    unit = choice(bar, {None: "Select units", "ms": "Milliseconds", "s": "Seconds"}, None)
    unit.setAccessibleName("Event timestamp units")
    bar.addStretch()
    text(bar, "Length", "sub")
    length = choice(bar, {i: f"{i} s" for i in (3, 5, 8, 10, 15, 20, 30, 60)}, 10)
    length.setAccessibleName("Seconds per event")
    text(
        form,
        "Times start at the beginning of each file. Check the highlighted frame before exporting. Nearby events may repeat footage.",
        "small",
        True,
    )
    bar = row(form)
    bar.addStretch()
    button(bar, "Cancel", dialog.reject)
    confirm = button(bar, "Import events", dialog.accept, "primary")
    confirm.setEnabled(False)
    unit.currentIndexChanged.connect(lambda: confirm.setEnabled(bool(unit.currentData())))
    if dialog.exec():
        args = (path, folder.text(), app.values["folder"])
        options = dict(unit=unit.currentData(), seconds=length.currentData())
        app.run("Import", lambda: import_events(*args, **options, controls=app.controls), app.ready)
