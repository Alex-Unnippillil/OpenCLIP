"""Local recording and sidecar import dialogs, shared with the editor."""

from pathlib import Path

from PySide6.QtWidgets import QDialog, QFileDialog, QLineEdit

from ..moments import highlights, import_events
from ..vision.models import inventory
from .widgets import box, button, choice, row, text

VIDEOS = "Video (*.mkv *.mp4 *.mov *.webm *.avi *.m4v *.ts)"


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
