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


@pytest.mark.parametrize(("shade", "picture"), [(None, "changing"), (0, "dark"), (130, "static")])
def test_recording_diagnostic_uses_disposable_library(shade, picture, monkeypatch, tmp_path):
    import tempfile

    from game_clip_master.capture import Frame
    from game_clip_master.controls import Controls
    from game_clip_master.recording import check_capture

    def frames():
        for i in range(22):
            level = i * 10 if shade is None else shade
            yield Frame(i / 10, np.full((72, 128, 3), level, np.uint8))

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    report = check_capture(SimpleNamespace(frames=frames), Controls(), 128, 10, "libx264")
    assert report == dict(
        captured_seconds=2.0,
        encoder="libx264",
        width=128,
        height=72,
        repeated_frames=0,
        picture=picture,
    )
    assert not list(tmp_path.iterdir())


def test_capture_channel_order_and_owned_memory(monkeypatch):
    from game_clip_master.capture.windows import rgb_converter

    pixels = np.arange(4 * 64 * 64, dtype=np.uint8).reshape(64, 64, 4)
    expected = pixels[:, :, 2::-1].copy()
    native = rgb_converter()(pixels)
    monkeypatch.setitem(sys.modules, "cv2", None)
    fallback = rgb_converter()(pixels)
    pixels.fill(0)
    assert np.array_equal(native, expected) and np.array_equal(fallback, expected)


@pytest.mark.parametrize("cancelled", [True, False])
def test_capture_picture_check_rejects_partial_decode_and_late_cancel(
    monkeypatch, tmp_path, cancelled
):
    from threading import Event

    from game_clip_master import recording

    stop = Event()

    def partial(*args, **kwargs):
        if cancelled:
            stop.set()
        return SimpleNamespace(returncode=0, stdout=bytes(64 * 36))

    monkeypatch.setattr(recording, "run_tool", partial)
    with pytest.raises(InterruptedError if cancelled else RuntimeError):
        recording.inspect_capture(tmp_path / "test.mkv", 20, stop)
