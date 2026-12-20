import os
import time

import pytest

from game_clip_master.controls import Controls
from game_clip_master.editor import load, save
from game_clip_master.editor.render import render
from game_clip_master.editor.timeline import Timeline


def prepare(sample, tmp_path):
    source = sample()
    path = tmp_path / "edit.json"
    save(
        path,
        dict(
            project="sequence",
            aspect_ratio="16:9",
            output_fps=30,
            clips=[dict(source=str(source), start=0, end=2, moment=1.25, label="Goal", score=0.8)],
        ),
    )
    return path


def test_history_split_marker_and_export_settings(sample, tmp_path):
    path = prepare(sample, tmp_path)
    original = path.read_bytes()
    tl = Timeline(path)
    with pytest.raises(ValueError):
        tl.split(0, 0.01, 30)
    assert not tl.past
    assert tl.split(0, 1.25, 30) == 1
    assert "label" not in tl.clips[0] and tl.clips[1]["label"] == "Goal"
    assert tl.move(1, -1) == 0
    tl.remove(1)
    assert tl.restore(0) == 1
    assert len(tl.clips) == 2
    assert tl.restore(1, redo=True) == 0
    tl.restore(0)
    tl.trim(1, 0.1, 0.8)
    assert not tl.future
    tl.append(1, tl.clips[0])
    new = tmp_path / "copy.json"
    tl.write(new, "9:16", 24, style="Dreamy", size=720)
    assert load(new)["style"] == "Dreamy"
    assert load(new)["short_side"] == 720
    assert len(load(new)["clips"]) == 3
    assert path.read_bytes() == original


def test_export_cancellation_does_not_publish_partial_file(tmp_path, sample):
    path = prepare(sample, tmp_path)
    output = tmp_path / "cancelled.mp4"
    controls = Controls(lambda *_: controls.stop.set())
    files = set(tmp_path.iterdir())
    with pytest.raises(InterruptedError, match="cancelled"):
        render(path, output, 72, controls=controls)
    assert files == set(tmp_path.iterdir())


def test_desktop_seek_trim_split_undo_and_persist(tmp_path, sample, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6.QtMultimedia")
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui.main import Window

    app = QApplication.instance() or QApplication([])
    window = Window(tmp_path)
    lib = window.library
    t = lib.transport
    try:
        window.show()
        assert lib.load(prepare(sample, tmp_path))
        QTest.qWait(120)
        assert t.jump.isVisible() and lib.sequence.isVisible()
        t.jump.click()
        assert t.scrub.value() == 1250
        lib.split_button.click()
        assert lib.list.count() == 2 and lib.list.currentRow() == 1
        lib.undo_button.click()
        assert lib.list.count() == 1 and lib.redo_button.isEnabled()
        lib.redo_button.click()
        QTest.mouseClick(
            lib.sequence, Qt.MouseButton.LeftButton, pos=QPoint(lib.sequence.width() // 4, 37)
        )
        assert lib.list.currentRow() == 0 and 470 < t.scrub.value() < 530
        lib.mark(0)
        lib.trim()
        assert 0.47 < lib.current()["start"] < 0.53
        t.sound.click()
        assert t.muted and t.player is None
        lib.style.setCurrentText("Anime")
        lib.ratio.setCurrentText("9:16")
        lib.side.setCurrentText("720")
        new = tmp_path / "reopen.json"
        lib.write(new)
        lib.style.setCurrentText("Retro")
        assert lib.load(new)
        assert lib.style.currentText() == "Anime" and lib.side.currentText() == "720"
        window.resize(984, 630)
        QTest.qWait(100)
        assert not lib.sequence.isVisible()
        page = window.views["Editor"]
        assert page.horizontalScrollBar().maximum() == 0, (
            page.widget().minimumSizeHint(),
            [
                page.widget().layout().itemAt(i).minimumSize()
                for i in range(page.widget().layout().count())
            ],
        )
        # Simulate wider native Windows buttons, independent of the host font.
        for tool in (
            lib.find_button,
            lib.captions_button,
            lib.director_button,
            lib.title_button,
            lib.track_button,
            lib.audio_button,
        ):
            tool.setMinimumWidth(153)
        QTest.qWait(40)
        lib.fit_editor(window.stack.width() - 28)
        QTest.qWait(60)
        assert page.horizontalScrollBar().maximum() == 0
        lib.columns.itemAt(0).widget().setMinimumWidth(545)
        window.resize(987, 650)
        QTest.qWait(70)
        assert page.horizontalScrollBar().maximum() == 0
        # Actual FFmpeg decoding, no dependency on an audio device.
        deadline = time.monotonic() + 20
        while lib.pending:
            QTest.qWait(30)
            assert time.monotonic() < deadline
        assert lib.poster.pixmap().width() < lib.poster.pixmap().height()
        t.toggle()
        assert t.playing and t.audio.isMuted()
        window.show_page("Capture")
        assert not t.playing
    finally:
        window.close()
        app.processEvents()


def test_desktop_autosave_on_switch_and_close(sample, tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6.QtMultimedia")
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui.main import Window

    app = QApplication.instance() or QApplication([])
    window = Window(tmp_path)
    editor = window.library
    path = prepare(sample, tmp_path)
    original = path.read_bytes()
    try:
        window.show()
        assert editor.load(path)
        first = editor.draft
        assert not first.exists()
        editor.transport.scrub.setValue(750)
        editor.split()
        editor.style.setCurrentText("Exciting")
        assert editor.load(path)
        assert len(load(first)["clips"]) == 2 and load(first)["style"] == "Exciting"
        assert editor.load(first)
        second = editor.draft
        editor.change(0)
        assert first != second
    finally:
        window.close()
        app.processEvents()
    assert len(load(first)["clips"]) == 2
    assert len(load(second)["clips"]) == 1
    assert path.read_bytes() == original
