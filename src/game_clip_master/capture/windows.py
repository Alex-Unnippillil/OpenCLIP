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
    cancel = None
    max_width = None

    def prepare(self, stop, width):
        self.cancel = stop
        self.max_width = width

    def __init__(self, fps=30, monitor=0):
        if not 1 <= fps <= 120 or monitor < 0:
            raise ValueError("Capture FPS must be 1–120 and monitor must be non-negative")
        self.fps = fps
        self.monitor = monitor

    def frames(self):
        if self.cancel is not None and self.cancel.is_set():
            return
        if sys.platform != "win32":
            raise OSError("Live capture requires Windows and the capture-win extra")
        with self.source() as read:
            deadline = time.monotonic() + 10
            start = None
            while True:
                if self.cancel is not None and self.cancel.is_set():
                    return
                if self.guard and not self.guard():
                    return
                try:
                    rgb = read()
                except WindowClosed:
                    # The game can close before the foreground HWND changes.
                    # End the stream normally to flush the replay buffer.
                    return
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


class WindowClosed(Exception):
    """A window-only capture has ended."""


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
        next_conversion = 0.0
        closed = Event()

        @capture.event
        def on_frame_arrived(frame, capture_control):
            nonlocal latest, next_conversion
            if closed.is_set() or (self.cancel is not None and self.cancel.is_set()):
                return
            # Some drivers can deliver updates at display refresh rate despite
            # the requested interval. Cap monitor and window conversion alike.
            now = time.monotonic()
            if now + 0.001 < next_conversion:
                return
            interval = 1 / self.fps
            if now - next_conversion >= interval:
                next_conversion = now
            next_conversion = max(now + interval * 0.8, next_conversion + interval)
            # The native BGRA mapping is valid only during the callback.
            pixels = frame.frame_buffer
            if self.max_width and pixels.shape[1] > self.max_width:
                # Scale while the native buffer is mapped. At 4K this avoids
                # converting and allocating 24 MiB of RGB for a 720p output.
                from . import resize

                h, w = pixels.shape[:2]
                width = self.max_width // 2 * 2
                pixels = resize(pixels, (width, max(2, round(h * width / w / 2) * 2)))
            latest = convert(pixels)

        @capture.event
        def on_closed():
            closed.set()

        def read():
            if closed.is_set():
                if self.window:
                    raise WindowClosed
                raise RuntimeError("Windows graphics capture closed")
            return latest

        handle = capture.start_free_threaded()
        try:
            yield read
        finally:
            if not handle.is_finished():
                handle.stop()
