import os
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from game_clip_master import recording
from game_clip_master.capture import Frame
from game_clip_master.controls import Controls
from game_clip_master.editor.render import render
from game_clip_master.editor.timeline import Timeline, preview
from game_clip_master.media import probe
from game_clip_master.storage import Store
from game_clip_master.styles import STYLES, grade
from game_clip_master.workbench import Preferences


@pytest.mark.parametrize("with_audio", [False, True])
def test_bounded_manual_recording_and_reversible_archive(tmp_path, monkeypatch, with_audio):
    class Input:
        rate = 48000
        count = 48000
        overflows = 0

        def __init__(self, device, history):
            assert device == 2 and history == 6

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def samples(self, first, last):
            return bytes(2 * (last - first))

    def frames():
        for i in range(12):
            if i != 3:
                yield Frame(i / 10, np.full((48, 64, 3), i, np.uint8))
        pytest.fail("Time limit was ignored")

    monkeypatch.setattr(recording, "AudioTrack", Input)
    with Store(tmp_path) as store:
        result = recording.record(
            store, SimpleNamespace(frames=frames), Controls(), 48, 10, 1, 2 if with_audio else None
        )
    assert result["captured_seconds"] == 1
    media = probe(result["output"])
    assert media.duration == pytest.approx(1, abs=0.09)
    assert (media.width, media.height, media.audio) == (48, 36, with_audio)
    assert not (media.path.parent / "input.wav").exists()
    with Store(tmp_path) as store:
        (item,) = store.library()
        assert item["offset"] == 0 and item["label"] == "Recording"
        assert Timeline(item["edl"]).clips[0]["source"] == str(media.path)
        assert Timeline(item["edl"]).plan["output_fps"] == 10
        store.archive([item["session"]])
        assert store.library() == [] and store.library(True) == [item]
        assert media.path.is_file()
        store.archive([item["session"]], False)
        assert store.library() == [item]


def test_all_grades_export_distinct_frames(sample, tmp_path):
    source = sample(audio=False)
    original = source.read_bytes()
    with Store(tmp_path) as store:
        result = recording.add_media(store, source, "Imported")
    plan = Timeline(result["edl"])
    plan.trim(0, 0, 0.5)
    edl = tmp_path / "edit.json"
    plan.write(edl, "16:9", 24)
    frames = set()
    for style in STYLES:
        path = tmp_path / (style + ".mp4")
        render(edl, path, 72, style)
        assert probe(path).duration == pytest.approx(0.5, abs=0.05)
        frames.add(preview({"source": str(path), "start": 0}))
    assert len(frames) == 8
    assert source.read_bytes() == original
    with pytest.raises(ValueError, match="style"):
        grade("noise=1")


def test_desktop_saves_games_imports_edits_and_renders(tmp_path, sample, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6")
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QBoxLayout

    from game_clip_master.ui.main import Window

    app = QApplication.instance() or QApplication([])
    window = Window(tmp_path)
    library = window.library

    def wait():
        deadline = time.monotonic() + 40
        while window.task is not None or library.pending:
            app.processEvents()
            assert time.monotonic() < deadline, window.status.text()
            time.sleep(0.025)
        app.processEvents()

    try:
        window.show()
        window.resize(1000, 650)
        QTest.qWait(150)
        assert not window.busy and window.arm.isEnabled()
        page = window.views["Capture"]
        assert page.horizontalScrollBar().maximum() == 0, (
            window.size(),
            page.size(),
            page.viewport().size(),
            page.widget().minimumSizeHint(),
            [
                page.widget().layout().itemAt(i).minimumSize()
                for i in range(page.widget().layout().count())
            ],
            [
                window.local_panels.layout().itemAt(i).minimumSize()
                for i in range(window.local_panels.layout().count())
            ],
        )
        # Exercise wrapping even on platforms with compact default font metrics.
        first_panel = window.capture_columns.itemAt(0).widget()
        window.score_button.setMinimumWidth(470)
        first_panel.setMinimumWidth(530)
        window.resize(984, 650)
        QTest.qWait(70)
        assert window.capture_columns.direction() == QBoxLayout.Direction.TopToBottom
        assert page.horizontalScrollBar().maximum() == 0
        assert window.capture_assist.direction() == QBoxLayout.Direction.TopToBottom
        window.score_button.setMinimumWidth(0)
        first_panel.setMinimumWidth(0)
        window.resize(1230, 776)
        QTest.qWait(70)
        assert window.capture_columns.direction() == QBoxLayout.Direction.LeftToRight
        window.events_link.click()
        enabled, events, _ = window.game_rows["pubg"]
        enabled.click()
        events["KO"].click()
        data = Preferences(tmp_path).data["games"]["pubg"]
        assert data["enabled"] and "KO" not in data["events"]
        source = sample()
        window.import_video(source, "motion", (1.5,))
        assert not window.record.isEnabled()
        wait()
        assert window.heading.text() == "Editor", window.status.text()
        assert library.poster.pixmap() and not library.poster.pixmap().isNull()
        window.show_page("Clip library")
        wait()
        library.search.setText("manual")
        assert len(library.filtered) == 1
        clip = library.filtered[0]
        library.load(clip["edl"], clip)
        assert library.list.count() == 1
        window.tiles["Retro"].click()
        assert library.style.currentText() == "Retro"
        library.fields[0].setValue(0.5)
        library.fields[1].setValue(1.5)
        library.trim()
        library.side.addItem("72", 72)
        library.side.setCurrentIndex(library.side.findData(72))
        library.ratio.setCurrentText("9:16")
        dest = tmp_path / "cut.mp4"
        library.export(dest)
        wait()
        assert dest.exists(), window.status.text()
        media = probe(dest)
        assert media.duration == pytest.approx(1, abs=0.09)
        assert (media.width, media.height, media.audio) == (72, 128, True)
        assert Timeline(clip["edl"]).clips[0]["start"] == 0
        assert Preferences(tmp_path).data["style"] == "Retro"
        assert len(list((tmp_path / "edits").glob("*.json"))) == 1
        with Store(tmp_path) as store:
            assert Path(store.library()[0]["latest"]) == dest
        window.import_video(source)
        wait()
        assert library.timeline.clips[0]["end"] == pytest.approx(3, abs=0.1)
    finally:
        window.close()
        app.processEvents()


def test_desktop_recovery_dialogs_fit_large_text_and_allow_keyboard_exit(tmp_path, monkeypatch):
    """Also runs with the native Windows Qt platform and system font metrics."""
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6")
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit, QListWidget

    from game_clip_master.editor import save
    from game_clip_master.ui.appearance import apply_workspace
    from game_clip_master.ui.main import Window
    from game_clip_master.ui.recovery import DraftBrowser, LocateRecordings

    app = QApplication.instance() or QApplication([])
    window = Window(tmp_path)
    try:
        window.pref.save(dict(theme="High contrast", text_size=15))
        apply_workspace(window)
        window.resize(984, 630)
        window.show()
        library = window.library
        folder = Path(library.folder) / "drafts"
        folder.mkdir(parents=True, exist_ok=True)
        # Wide glyphs reproduce the oversized Windows label on Linux too.
        source = str(tmp_path / ("Practice-" + "W" * 95 + ".mp4"))
        save(
            folder / "game.edl.json",
            dict(
                project="Review",
                output_fps=60,
                aspect_ratio="16:9",
                clips=[dict(source=source, start=0, end=7)],
            ),
        )
        for dialog in (DraftBrowser(library), LocateRecordings(library, {source: 7})):
            dialog.show()
            end = time.monotonic() + 15
            while dialog.pending is not None:
                QTest.qWait(20)
                assert time.monotonic() < end
            QTest.qWait(70)
            assert dialog.width() <= 984 and dialog.height() <= 630
            assert dialog.items.count() == 1 and "missing" in dialog.items.item(0).text().lower()
            for kind in (QListWidget, QLineEdit):
                assert all(control.accessibleName() for control in dialog.findChildren(kind))
            assert dialog.confirm.isEnabled() == isinstance(dialog, DraftBrowser)
            if isinstance(dialog, DraftBrowser):
                label = dialog.description
                assert label.accessibleName() == label.toolTip() == Path(source).name
                assert label.text().endswith(".mp4")
                assert label.fontMetrics().horizontalAdvance(label.text()) <= label.width() + 1
            else:
                calls = []

                def pick(*args, calls=calls):
                    calls.append(1)
                    return str(tmp_path / "replacement.mp4"), ""

                monkeypatch.setattr(QFileDialog, "getOpenFileName", pick)
                dialog.items.setFocus()
                for count, key in enumerate((Qt.Key.Key_Return, Qt.Key.Key_Enter), 1):
                    QTest.keyClick(dialog.items, key)
                    assert len(calls) == count
                    assert dialog.pending is None and dialog.confirm.isEnabled()
                    assert not dialog.checked and dialog.isVisible()
            QTest.keyClick(dialog.items, Qt.Key.Key_Escape)
            assert not dialog.isVisible() and dialog.result() == 0
    finally:
        window.close()
        app.processEvents()
