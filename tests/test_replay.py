from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from game_clip_master import buffer, workbench
from game_clip_master.capture import Frame
from game_clip_master.capture.audio import AudioTrack
from game_clip_master.controls import Controls
from game_clip_master.editor import load
from game_clip_master.media import probe
from game_clip_master.pipeline import Session, Settings
from game_clip_master.storage import Store


def source(length=180, fps=10):
    return SimpleNamespace(
        frames=lambda: (
            Frame(i / fps, np.full((48, 64, 3), i % 250, np.uint8)) for i in range(length)
        )
    )


def test_fast_overlaps_keep_both_marks_and_copy_video(tmp_path, monkeypatch):
    calls = []
    original = buffer.run

    def capture(args):
        calls.append(args)
        return original(args)

    monkeypatch.setattr(buffer, "run", capture)

    def audio(self):
        self.callback(np.full((48000 * 6, 1), 2000, np.int16), 48000 * 6, None, None)
        return self

    monkeypatch.setattr(AudioTrack, "__enter__", audio)
    monkeypatch.setattr(AudioTrack, "__exit__", lambda *args: None)
    with Store(tmp_path) as store:
        settings = Settings(2, 1, marks=(3.4, 3.9))
        result = Session(store, None, settings, keep_events=True).live(
            source(60), None, 10, "libx264", audio_device=1, replay=True
        )
        points = store.details(result["session"])["events"]
    assert [p["time"] for p in points] == [3.4, 3.9]
    assert points[0]["path"] == points[1]["path"]
    assert result["scores"] == result["skipped_samples"] == 0
    assert result["events"] == len(calls) == 1
    assert calls[0][calls[0].index("-c:v") + 1] == "copy"
    (clip,) = load(result["edl"])["clips"]
    assert clip["moment"] == 2.4
    video = probe(points[0]["path"])
    assert video.audio and video.duration == pytest.approx(3.9, abs=0.06)
    with Store(tmp_path) as store:
        (item,) = store.library()
        pytest.importorskip("PySide6")
        from game_clip_master.editor.timeline import Timeline
        from game_clip_master.ui.library import Library

        assert Library.match(Timeline(item["edl"]), item)["moment"] == 2.4
    assert not list(tmp_path.rglob("ring-*"))


def test_unmarked_and_hotkey_only_do_not_require_models(tmp_path):
    values = workbench.initial(tmp_path) | {"hotkey": False, "seconds": 10}
    result = workbench.replay_session(tmp_path, values, Controls(), source(450, 30))
    assert result["edl"] is None and not list(tmp_path.rglob("*.mkv"))
    controls = Controls()

    def frames():
        for index, frame in enumerate(source(465, 30).frames()):
            if index == 435:
                controls.mark.set()
            yield frame

    result = workbench.replay_session(tmp_path, values, controls, SimpleNamespace(frames=frames))
    (clip,) = load(result["edl"])["clips"]
    assert 10 <= clip["end"] < 11
    media = probe(Path(result["edl"]).parent / clip["source"])
    assert media.duration == pytest.approx(clip["end"], abs=0.04)
    assert clip["label"] == "manual" and clip["moment"] < clip["end"]


def test_replays_complete_mid_session_with_bounded_rollover(tmp_path):
    with buffer.SegmentRing(tmp_path, (64, 48), 10, 2, 1, "libx264", replay=True) as ring:
        for i, frame in enumerate(source(450).frames()):
            ring.push(frame.rgb)
            if 40 <= i <= 200 and i % 5 == 0:
                ring.mark(i, frame.time)
        assert ring.oldest > 30 and ring.exports and len(ring.writes) <= 2
        assert len(list(ring.root.glob("event-*"))) <= 2
    assert all(end - start <= ring.limit for _, start, end in ring.exports.values())
    assert sum(len(x) + 1 for x in ring.saved.values()) == 33


def test_failed_writer_propagates_and_releases_files(tmp_path, monkeypatch):
    def fail(args):
        raise RuntimeError("disk full")

    monkeypatch.setattr(buffer, "run", fail)
    with (
        pytest.raises(RuntimeError, match="disk full"),
        buffer.SegmentRing(tmp_path, (64, 48), 10, 2, 1, "libx264", replay=True) as ring,
    ):
        ring.push(np.zeros((48, 64, 3), np.uint8))
        ring.mark(1, 0)
    assert not list(tmp_path.iterdir())
