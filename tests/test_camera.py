from threading import Event

import numpy as np
import pytest

from game_clip_master.editor import save, validate
from game_clip_master.editor.camera import first_frame, position, track
from game_clip_master.editor.render import render
from game_clip_master.editor.timeline import Timeline, preview
from game_clip_master.media import FFMPEG, run


def moving(tmp_path):
    source = tmp_path / "move.mp4"
    run(
        [
            *FFMPEG,
            "-f",
            "lavfi",
            "-i",
            "color=black:s=480x270:r=20:d=3",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=48x48:r=20:d=3",
            "-filter_complex",
            "[0][1]overlay=x=60+100*t:y=110",
            "-c:v",
            "libx264",
            str(source),
        ]
    )
    return dict(source=str(source), start=0, end=3)


def test_camera_tracks_pixels_through_export_and_trims(tmp_path):
    cv = pytest.importorskip("cv2")
    clip = moving(tmp_path)
    assert first_frame(clip).shape == (270, 480, 3)
    keys, held, count = track(clip, (84 / 480, 0.5))
    assert count == 30 and held < 4
    assert keys[0][1] < 0.12 and keys[-1][1] > 0.8
    clip["track"] = keys
    plan = dict(
        project="follow", aspect_ratio="9:16", portrait_fit="track", output_fps=20, clips=[clip]
    )
    path = tmp_path / "edit.json"
    save(path, plan)
    output = tmp_path / "export.mp4"
    render(path, output, 180)

    def verify(image):
        assert image.shape[0] / image.shape[1] == pytest.approx(16 / 9)
        active = np.nonzero(image.mean(axis=2) > 40)[1]
        assert len(active) > 200
        assert np.mean(active) / image.shape[1] == pytest.approx(0.5, abs=0.13)

    video = cv.VideoCapture(str(output))
    try:
        for _ in range(60):
            ok, frame = video.read()
            assert ok
            verify(frame)
    finally:
        video.release()
    tl = Timeline(path)
    tl.split(0, 1.4, 20)
    tl.trim(1, 2.4, 2.9)
    verify(
        cv.imdecode(
            np.frombuffer(preview(tl.clips[1], ratio="9:16", portrait="track"), np.uint8), 1
        )
    )
    assert position(keys, 2.4) > 0.65
    stop = Event()
    stop.set()
    with pytest.raises(InterruptedError):
        track(clip, (0.5, 0.5), stop)
    with pytest.raises(ValueError, match="distinct"):
        track(clip, (0.5, 0.5))
    for bad in ([[2, 0.3], [1, 0.5]], [[1, float("nan")]], [[0, -1]], [[0, "command"]]):
        with pytest.raises(ValueError):
            validate(plan | dict(clips=[clip | dict(track=bad)]))


def test_choose_subject_in_desktop(tmp_path, monkeypatch):
    import os
    import time

    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("cv2")
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui.main import Window
    from game_clip_master.ui.tracking import TrackDialog

    app = QApplication.instance() or QApplication([])
    path = tmp_path / "edit.json"
    save(path, dict(project="follow", aspect_ratio="16:9", output_fps=30, clips=[moving(tmp_path)]))
    window = Window(tmp_path)
    editor = window.library

    def choose(d):
        d.show()
        deadline = time.monotonic() + 20

        def wait():
            while d.timer.isActive():
                app.processEvents()
                time.sleep(0.02)
                assert time.monotonic() < deadline

        wait()
        assert d.go.isEnabled(), d.note.text()
        QTest.mouseClick(
            d.frame,
            Qt.MouseButton.LeftButton,
            pos=QPoint(round(d.frame.width() * 0.175), d.frame.height() // 2),
        )
        d.go.click()
        wait()
        assert d.apply.isEnabled(), d.note.text()
        d.apply.click()
        return d.result()

    monkeypatch.setattr(TrackDialog, "exec", choose)
    try:
        window.show()
        assert editor.load(path)
        editor.track()
        assert editor.ratio.currentText() == "9:16" and editor.current()["track"]
        editor.undo()
        assert "track" not in editor.current()
        editor.undo(True)
        assert editor.current()["track"]
    finally:
        window.close()
        app.processEvents()
