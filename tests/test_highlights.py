import os
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from game_clip_master.buffer import encoder
from game_clip_master.capture import Frame
from game_clip_master.capture.audio import AudioTrack
from game_clip_master.controls import Controls
from game_clip_master.editor import load
from game_clip_master.editor.timeline import Timeline
from game_clip_master.highlights import Detector, ReplayActivity, scan, select
from game_clip_master.media import probe
from game_clip_master.recording import record
from game_clip_master.storage import Store
from game_clip_master.workbench import initial


def frame(value):
    return np.full((54, 96, 3), value, np.uint8)


def test_encoder_order_and_fallback(monkeypatch):
    attempted = []

    def run(args, timeout):
        if "-frames:v" in args:
            attempted.append(args[args.index("-c:v") + 1])
            if attempted[-1] in ("h264_nvenc", "h264_qsv"):
                raise RuntimeError()
        return ""

    monkeypatch.setattr(encoder, "run", run)
    monkeypatch.setattr(encoder, "encoders", lambda: encoder.H264)
    encoder.negotiate.cache_clear()
    try:
        assert encoder.negotiate("auto", 96, 54, 10)[0] == "h264_amf"
        assert attempted == list(encoder.H264[:3])
        assert encoder.negotiate("h264_qsv", 96, 54, 10)[0] == "libx264"
    finally:
        encoder.negotiate.cache_clear()


def test_sound_transients_and_adaptive_activity():
    track = AudioTrack(0, 1)
    for level in [100, 5000, 40]:
        track.callback(np.full((960, 1), level, np.int16), 960, None, None)
    assert track.take_peak() > 0.7 and track.take_peak() is None
    d = Detector()
    for i in range(180):
        d.sample(i / 30, frame(170 if i >= 60 else 0), 0)
    assert d.samples == 18 and not d.peaks
    d.sample(6, frame(170), 1)
    assert d.peaks[6].label == "Sound burst"
    analyzer = ReplayActivity("Sensitive")
    scores = [
        analyzer.sample(Frame(i / 3, frame(x)))[0].vision
        for i, x in enumerate([0, 150, 10, 160, 130])
    ]
    assert scores[1] == 0 and scores[2] > 0.8 and not analyzer.detector.peaks


def test_manual_marks_survive_budget_and_merge_in_source_order():
    d = Detector()
    for at in (52, 41, 21, 10, 9):
        d.mark(at)
    clips = select([(d, "source.mkv", 54)], 4, 3)
    assert len(clips) == 4 and clips[0]["moment"] == 9
    assert clips[0]["end"] > 10 and clips[-1]["end"] <= 54


def test_record_once_then_edit_highlights(tmp_path):
    controls = Controls()

    def frames():
        for i in range(180):
            if i == 150:
                controls.mark.set()
            level = 210 if 25 <= i < 50 and (i // 4) % 2 else 0
            yield Frame(i / 10, frame(level), 0.96 if 97 <= i < 103 else 0.01)

    values = initial(tmp_path) | dict(hotkey=False, capture_encoder="libx264", moment_length=4)
    with Store(tmp_path) as store:
        result = record(
            store, SimpleNamespace(frames=frames), controls, 96, 10, 18, preferences=values
        )
    assert result["samples"] == 54 and result["manual_marks"] == 1
    assert [c["label"] for c in result["suggestions"]] == [
        "Fast action",
        "Sound burst",
        "Manual mark",
    ]
    assert probe(result["output"]).duration == pytest.approx(18, abs=0.05)
    tl = Timeline(result["edl"])
    tl.replace_sequence(0, result["suggestions"])
    tl.restore(0)
    assert tl.plan == load(result["edl"]) and tl.clips[0]["start"] == 0
    assert len(list(tmp_path.rglob("*.mkv"))) == 1
    offline = scan([result["output"]], values, Controls(), (15,))
    assert any(c["label"] == "Manual mark" for c in offline["suggestions"])
    controls.stop.set()
    with pytest.raises(InterruptedError):
        scan([result["output"]], values, controls)


def test_import_opens_editable_draft_and_keeps_original(tmp_path, sample, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui.main import Window

    app = QApplication.instance() or QApplication([])
    win = Window(tmp_path / "library")
    source = sample()
    original = source.read_bytes()
    try:
        win.show()
        win.import_video(source, "auto", (1.25,))
        deadline = time.monotonic() + 30
        while win.task or win.library.pending:
            app.processEvents()
            time.sleep(0.01)
            assert time.monotonic() < deadline
        lib = win.library
        assert lib.current()["moment"] == 1.25 and lib.undo_button.isEnabled()
        lib.undo()
        assert "moment" not in lib.current()
        assert Path(lib.current()["source"]) == source and source.read_bytes() == original
    finally:
        win.close()
        app.processEvents()
