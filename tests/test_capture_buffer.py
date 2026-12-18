import sys
from types import SimpleNamespace

import numpy as np
import pytest

from game_clip_master.buffer import SegmentRing, encoder
from game_clip_master.capture.file import VideoFile
from game_clip_master.capture.windows import DXCam, WindowsCapture
from game_clip_master.media import probe


@pytest.mark.parametrize("audio", [True, False])
def test_decode_audio_clock(sample, audio):
    frames = list(VideoFile(sample(audio=audio), 4, audio=True).frames())
    assert [f.time for f in frames] == [i / 4 for i in range(12)]
    assert frames[0].rgb.shape == (64, 96, 3)
    assert all((f.audio is not None) == audio for f in frames)
    if audio:
        assert all(0 < f.audio <= 1 for f in frames)


def test_windows_adapters_release_native_handles(monkeypatch):
    stopped = []
    cam = SimpleNamespace(grab=lambda **kw: "frame", release=lambda: stopped.append("dx"))
    monkeypatch.setitem(sys.modules, "dxcam", SimpleNamespace(create=lambda **kw: cam))
    with DXCam().source() as read:
        assert read() == "frame"

    class Capture:
        def __init__(self, **kwargs):
            if kwargs["window_hwnd"] is not None:
                assert kwargs["window_hwnd"] == 42 and kwargs["monitor_index"] is None
            else:
                assert kwargs["monitor_index"] == 1

        def event(self, handler):
            setattr(self, handler.__name__, handler)
            return handler

        def start_free_threaded(self):
            raw = np.array([[[1, 2, 3, 255]]], dtype=np.uint8)
            self.on_frame_arrived(SimpleNamespace(frame_buffer=raw), None)
            raw.fill(0)
            return SimpleNamespace(is_finished=lambda: False, stop=lambda: stopped.append("wgc"))

    monkeypatch.setitem(sys.modules, "windows_capture", SimpleNamespace(WindowsCapture=Capture))
    with WindowsCapture().source() as read:
        assert read().tolist() == [[[3, 2, 1]]]
    with WindowsCapture(window=42, guard=lambda: True).source() as read:
        assert read().tolist() == [[[3, 2, 1]]]
    assert stopped == ["dx", "wgc", "wgc"]


def test_ring_rollover_exact_windows(tmp_path):
    with SegmentRing(
        tmp_path, (64, 48), fps=10, pre=1.2, post=0.7, lag=0, encoder="libx264"
    ) as ring:
        for index in range(114):
            ring.push(np.full((48, 64, 3), index * 2, dtype=np.uint8))
            if index in (4, 53, 113):
                ring.mark(index, index / 10)
        assert ring.oldest > 1
        assert not ring.segment(0).exists()
        with pytest.raises(ValueError, match="older"):
            ring.mark(1000, 0.5)
    assert not ring.root.exists()
    for key, seconds in ((4, 1.1), (53, 1.9), (113, 1.3)):
        path, start, end = ring.exports[key]
        assert probe(path).duration == pytest.approx(seconds, abs=0.05)
        assert end - start == pytest.approx(seconds)
        first = list(VideoFile(path, 10).frames())[0]
        assert first.rgb.mean() == pytest.approx(start * 20, abs=6)


def test_nvenc_negotiation(monkeypatch):
    def fake_run(args, timeout):
        if "-encoders" in args:
            return " h264_nvenc libx264 "
        if "-h" in args:
            return "   -preset  preset\n   p4    1"
        if "h264_nvenc" in args:
            assert "p4" in args and "-cq" not in args
            raise RuntimeError("No hardware")
        return ""

    monkeypatch.setattr(encoder, "run", fake_run)
    assert encoder.negotiate.__wrapped__("h264_nvenc", 64, 48, 10)[0] == "libx264"


def test_abort_cleans_ring(tmp_path):
    with (
        pytest.raises(ValueError, match="format"),
        SegmentRing(tmp_path, (64, 48), encoder="libx264") as ring,
    ):
        ring.push(np.zeros((1, 2, 3), dtype=np.uint8))
    assert not list(tmp_path.iterdir())
