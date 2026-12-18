import os

import pytest

from game_clip_master.controls import Controls
from game_clip_master.editor import load
from game_clip_master.editor.render import render
from game_clip_master.media import probe
from game_clip_master.moments import Moment, select
from game_clip_master.storage import Store


def test_text_search_ranks_the_whole_shot():
    from types import SimpleNamespace

    scores = [0.1, 0.8, 0.05, 0.1, 0.12, 0.09, 0.1, 0.59, 0.66, 0.85, 0.72, 0.80, 0.82, 0.1]
    samples = [Moment(i / 2, "night", s) for i, s in enumerate(scores)]
    (cut,) = select(samples, SimpleNamespace(path="test.mp4", duration=7), 1, 3, targeted=True)
    assert cut["start"] == 3.5 and cut["end"] == 6.5 and cut["moment"] == 4.5


def test_original_demo_to_portrait_export(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui.sample import create_sample

    app = QApplication.instance() or QApplication([])
    result = create_sample(tmp_path, Controls())
    plan = load(result["edl"])
    assert len(plan["clips"]) == 3
    with Store(tmp_path) as store:
        assert [c["offset"] for c in store.library()] == [8, 4, 0]
    source = probe(plan["clips"][0]["source"])
    assert source.audio and source.duration == pytest.approx(12, abs=0.05)
    dest = tmp_path / "reel.mp4"
    from game_clip_master.editor.timeline import Timeline

    new = tmp_path / "demo.json"
    Timeline(result["edl"]).write(new, "9:16", 24, style="Retro")
    render(new, dest, 180)
    out = probe(dest)
    assert (out.width, out.height, out.audio) == (180, 320, True)
    assert out.duration == pytest.approx(12, abs=0.1)
    app.processEvents()
