import os
import time
from pathlib import Path

import pytest

from game_clip_master.controls import Controls
from game_clip_master.editor import save
from game_clip_master.media import probe


def test_full_preview_tracks_mix_and_return_to_cut(tmp_path, sample, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6.QtMultimedia")
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui.main import Window
    from game_clip_master.ui.review import Review, build_preview, source_point

    app = QApplication.instance() or QApplication([])
    source = sample()
    original = source.read_bytes()
    plan = dict(
        project="Review",
        aspect_ratio="9:16",
        portrait_fit="track",
        style="Retro",
        title="Final lap",
        output_fps=24,
        mix=dict(game=dict(stream=0, volume=60)),
        clips=[
            dict(source=str(source), start=1.5, end=2.5, track=[[1.5, 0], [2.5, 1]]),
            dict(
                source=str(source),
                start=0,
                end=1,
                captions=[dict(start=0.05, end=0.9, text="Last corner")],
            ),
        ],
    )
    path = tmp_path / "original.json"
    save(path, plan)
    assert source_point(plan, 999) == (0, 2458)
    assert source_point(plan, 1000) == (1, 0)
    assert source_point(plan, 1500) == (1, 500)
    assert source_point(plan, 2000) == (1, 958)
    controls = Controls()
    controls.stop.set()
    with pytest.raises(InterruptedError):
        build_preview(plan, controls)
    window = Window(tmp_path)
    lib = window.library
    results = []

    def view(d):
        d.show()
        dest = Path(d.player.source().toLocalFile())
        until = time.monotonic() + 15
        while d.image is None and time.monotonic() < until:
            QTest.qWait(30)
        d.player.pause()
        d.scrub.setValue(1500)
        QTest.qWait(100)
        results.append((dest, probe(dest), d.caption.text(), d.image is not None))
        d.edit.click()
        return d.result()

    monkeypatch.setattr(Review, "exec", view)
    try:
        window.show()
        assert lib.load(path)
        lib.preview_button.click()
        deadline = time.monotonic() + 45
        while window.task is not None and time.monotonic() < deadline:
            QTest.qWait(40)
        assert len(results) == 1, window.status.text()
        dest, media, caption, decoded = results[0]
        assert media.audio and media.frames == 48 and (media.width, media.height) == (360, 640)
        assert caption == "Last corner" and decoded
        assert lib.list.currentRow() == 1
        assert lib.transport.scrub.value() == pytest.approx(500, abs=43)
        assert not dest.exists() and source.read_bytes() == original
        assert not list(tmp_path.rglob("preview.mp4"))
    finally:
        window.close()
        app.processEvents()
