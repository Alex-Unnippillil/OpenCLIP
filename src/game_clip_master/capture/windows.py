"""Lazy Windows adapters. The graphics callback retains only the latest frame."""

import sys
import time
from contextlib import contextmanager
from threading import Event

import numpy as np

from . import Frame


def rgb_converter():
    """Allocate an owned frame before the WGC callback returns."""
    try:
        import cv2
    except (ImportError, OSError):
        return lambda pixels: np.ascontiguousarray(pixels[:, :, 2::-1])
    return lambda pixels: cv2.cvtColor(pixels, cv2.COLOR_BGRA2RGB)


class Live:
    guard = None

    def __init__(self, fps=30, monitor=0):
        if not 1 <= fps <= 120 or monitor < 0:
            raise ValueError("Capture FPS must be 1–120 and monitor must be non-negative")
        self.fps = fps
        self.monitor = monitor

    def frames(self):
        if sys.platform != "win32":
            raise OSError("Live capture requires Windows and the capture-win extra")
        with self.source() as read:
            deadline = time.monotonic() + 10
            start = None
            while True:
                if self.guard and not self.guard():
                    return
                rgb = read()
                now = time.monotonic()
                if rgb is None:
                    if now > deadline:
                        raise RuntimeError(
                            "Capture timed out. Check monitor and content protection."
                        )
                    time.sleep(0.01)
                    continue
                deadline = now + 10
                if start is None:
                    start = now
                tick = int((now - start) * self.fps)
                yield Frame(tick / self.fps, rgb)
                if tick == 0:
                    # Exclude one-time encoder preflight from the recording clock.
                    start = time.monotonic()
                time.sleep(max(0, start + (tick + 1) / self.fps - time.monotonic()))


class DXCam(Live):
    @contextmanager
    def source(self):
        import dxcam

        camera = dxcam.create(output_idx=self.monitor, output_color="RGB", max_buffer_len=2)
        try:
            yield lambda: camera.grab(new_frame_only=False)
        finally:
            camera.release()


class WindowsCapture(Live):
    def __init__(self, fps=30, monitor=0, *, window=None, guard=None):
        super().__init__(fps, monitor)
        self.window, self.guard = window, guard

    def frames(self):
        if self.guard and not self.guard():
            return
        from contextlib import closing

        with closing(super().frames()) as frames:
            for frame in frames:
                if self.guard and not self.guard():
                    return
                yield frame

    @contextmanager
    def source(self):
        from windows_capture import WindowsCapture as Capture

        capture = Capture(
            monitor_index=None if self.window else self.monitor + 1,
            window_hwnd=self.window,
            cursor_capture=False,
            minimum_update_interval=1000 // self.fps,
        )
        convert = rgb_converter()
        latest = None
        closed = Event()

        @capture.event
        def on_frame_arrived(frame, capture_control):
            nonlocal latest
            # The native BGRA mapping is valid only during the callback.
            latest = convert(frame.frame_buffer)

        @capture.event
        def on_closed():
            closed.set()

        def read():
            if closed.is_set():
                if self.window and self.guard and not self.guard():
                    return latest
                raise RuntimeError("Windows graphics capture closed")
            return latest

        handle = capture.start_free_threaded()
        try:
            yield read
        finally:
            if not handle.is_finished():
                handle.stop()
