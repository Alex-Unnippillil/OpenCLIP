import json
import os
import time
from copy import deepcopy
from hashlib import sha256

import pytest

from game_clip_master.capture.file import VideoFile
from game_clip_master.controls import Controls
from game_clip_master.editor import reel, save
from game_clip_master.editor.render import render
from game_clip_master.editor.timeline import Timeline
from game_clip_master.media import probe, run


def cuts(source):
    return [
        dict(source=str(source), start=0.1, end=1, moment=0.6, label="Start"),
        dict(
            source=str(source),
            start=1.1,
            end=2.8,
            moment=2.5,
            label="Overtime",
            transition="dip",
            captions=[
                dict(start=0.4, end=1, text="hidden"),
                dict(start=1.2, end=2.95, text="Goal"),
            ],
        ),
    ]


def test_range_reads_only_requested_source_clock(sample):
    video = VideoFile(sample(), fps=4, audio=True, max_width=48)
    frames = list(video.frames(start=1.25, end=2.25))
    assert [f.time for f in frames] == [1.25, 1.5, 1.75, 2.0]
    assert all(f.rgb.shape == (32, 48, 3) and f.audio > 0 for f in frames)
    with pytest.raises(ValueError):
        list(video.frames(start=3, end=4))


def test_bounded_windows_account_for_all_regions_and_keep_markers():
    long = dict(source="local.mp4", start=200, end=7400)
    windows = list(reel.regions([long]))
    assert len(windows) == 12 and windows[0][1] == 200 and windows[-1][-1] == 7400
    assert all(a[2] == b[1] for a, b in zip(windows, windows[1:], strict=False))
    clips = [long] * 35 + [long | dict(moment=221)]
    windows = list(reel.regions(clips))
    assert len(windows) == 12 and windows[-1][0] == 35
    controls = Controls()
    controls.stop.set()
    with pytest.raises(InterruptedError):
        reel.scan([long], 30, controls)


def test_rank_never_sends_paths_or_unselected_evidence_and_validates_ids(sample, monkeypatch):
    clips = cuts(sample("private.mp4", audio=False))
    picks = reel.scan(clips, 30, Controls())
    assert len(picks) == 2 and picks[1].peak == 2.5 and picks[0].jpeg.startswith(b"\xff\xd8")
    calls = []

    def complete(messages, schema, model, gguf, tokens, gpu):
        user = messages[1]
        assert "private" not in str(user) and "hidden" not in str(user)
        assert schema["properties"]["best"]["enum"] == ["p1", "p2"]
        calls.append(user)
        return dict(best="p2", p1="0", p2="0")

    monkeypatch.setattr(reel, "complete", complete)
    weights = reel.rate(clips, picks, 3, model="test")
    assert weights == [0, reel.BEST]
    assert "Goal" not in calls[-1]["content"] and "images" not in calls[-1]
    assert list(reel.choose(clips, picks, 3, 15, weights)) == [1]
    reel.rate(clips, picks, 3, model="test", frames=True, transcript=True)
    assert json.loads(calls[-1]["content"])["moments"]["p2"]["speech"] == "Goal"
    assert len(calls[-1]["images"]) == 2
    for bad in [
        None,
        dict(best="p3", p1="4", p2="5"),
        dict(best="p1", p1=9, p2="5"),
        dict(best="p1", p1="4", p2="5", extra=True),
    ]:
        monkeypatch.setattr(reel, "complete", lambda *args, value=bad: value)
        with pytest.raises(ValueError, match="ratings"):
            reel.rate(clips, picks, 3, model="test")


def test_budget_overlap_manual_selection_and_source_relative_trims():
    clips = [
        dict(source="recording.mkv", start=i * 20, end=i * 20 + 16, transition="dip")
        for i in range(5)
    ]
    clips.append(clips[0])
    picks = [
        reel.Pick(i, c["start"], c["end"], c["end"] - 0.1, "Motion peak", 0.3, False, b"")
        for i, c in enumerate(clips)
    ]
    weights = [2, 1, 8, 7, reel.BEST, 1]
    automatic = reel.choose(clips, picks, 5, 15, weights)
    assert list(automatic) == [2, 3, 4] and automatic[2]["start"] == 51
    assert "transition" not in automatic[2] and automatic[3]["transition"] == "dip"
    strongest = reel.choose(clips, picks, 5, 15, weights, strongest=True)
    assert list(strongest) == [4, 2, 3] and "transition" not in strongest[2]
    assert len(reel.choose(clips, picks, 5, 60)) == 5
    with pytest.raises(ValueError, match="overlap"):
        reel.choose(clips, picks, 3, 15, weights, {0, 5})
    with pytest.raises(ValueError, match="limit"):
        reel.choose(clips, picks, 5, 15, weights, {0, 1, 2, 3})
    assert list(reel.choose(clips, picks, 5, 15, weights, {0, 3})) == [0, 3]


def test_unmarked_scan_and_render_with_undo(sample, tmp_path):
    source = sample()
    digest = sha256(source.read_bytes()).digest()
    clips = cuts(source)
    clips[0].update(moment=2, label="Outside trim")
    data = dict(project="demo", aspect_ratio="9:16", output_fps=30, clips=clips)
    path = tmp_path / "project.json"
    save(path, data)
    timeline = Timeline(path)
    picks = reel.scan(clips, 30, Controls())
    assert not picks[0].marked and picks[0].label != "Outside trim"
    assert all(p.start <= p.peak < p.end for p in picks)
    selected = reel.choose(clips, picks, 3, 15, [0, reel.BEST])
    timeline.replace_sequence(1, list(selected.values()))
    assert timeline.clips[0]["captions"] == [dict(start=1.2, end=2.8, text="Goal")]
    assert timeline.restore(0) == 1 and timeline.plan == data
    assert timeline.restore(1, redo=True) == 0 and len(timeline.clips) == 1
    edit = tmp_path / "reel.json"
    timeline.write(edit, "9:16", 30)
    output = tmp_path / "out.mp4"
    render(edit, output, 72, device="cpu")
    media = probe(output)
    assert (media.width, media.height, media.frames, media.audio) == (72, 128, 51, True)
    lines = run(["ffmpeg", "-v", "error", "-i", str(output), "-map", "0:s:0", "-f", "srt", "-"])
    assert "Goal" in lines and "hidden" not in lines and "00:00:00,100" in lines
    assert sha256(source.read_bytes()).digest() == digest


def test_reel_dialog_recovers_from_missing_model_and_only_commits_on_apply(
    sample, tmp_path, monkeypatch
):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui.main import Window
    from game_clip_master.ui.reel import ReelDialog

    app = QApplication.instance() or QApplication([])
    w = Window(tmp_path)
    lib = w.library
    path = tmp_path / "demo.json"
    save(path, dict(project="test", aspect_ratio="16:9", output_fps=30, clips=cuts(sample())))

    def wait(condition):
        deadline = time.monotonic() + 35
        while not condition():
            app.processEvents()
            time.sleep(0.01)
            assert time.monotonic() < deadline

    try:
        w.show()
        assert not lib.reel_button.isEnabled() and lib.load(path)
        wait(lambda: not lib.pending)
        before = deepcopy(lib.timeline.plan)
        d = ReelDialog(lib)
        d.show()
        wait(lambda: not d.timer.isActive())
        assert d.moments.count() == 2 and d.apply.isEnabled(), d.note.text()
        assert not d.preview.pixmap().isNull()
        d.moments.item(0).setCheckState(Qt.CheckState.Unchecked)
        d.model.clear()
        d.rank.click()
        wait(lambda: not d.timer.isActive())
        assert "Ollama" in d.note.text() and len(d.result_clips) == 1
        monkeypatch.setattr(reel, "complete", lambda *args: dict(best="p2", p1="0", p2="8"))
        d.rank.click()
        wait(lambda: not d.timer.isActive())
        assert d.ratings == [0, reel.BEST] and len(d.result_clips) == 1
        assert lib.timeline.plan == before
        d.apply.click()
        assert len(lib.timeline.clips) == 1 and lib.timeline.clips[0]["label"] == "Overtime"
        lib.undo()
        assert lib.timeline.plan == before
        wait(lambda: not lib.pending)
    finally:
        w.close()
        app.processEvents()


def test_exact_goal_precedes_model_scores_without_seeing_private_captions():
    clips = cuts("local.mp4")
    picks = [
        reel.Pick(i, c["start"], c["end"], c["moment"], c["label"], 0.3, True, b"")
        for i, c in enumerate(clips)
    ]
    assert reel.matches(clips, picks, 3, "goal") == set()
    assert reel.matches(clips, picks, 3, "hidden", True) == set()
    assert reel.matches(clips, picks, 3, "time", True) == set()
    assert reel.matches(clips, picks, 3, "OVERTIME") == {1}
    exact = reel.matches(clips, picks, 3, "GoAl!", True)
    assert exact == {1}
    order = reel.choose(clips, picks, 3, 15, [reel.BEST, 0], strongest=True, preferred=exact)
    assert list(order) == [1, 0]
    assert list(reel.choose(clips, picks, 3, 15, include={0}, preferred=exact)) == [0]
