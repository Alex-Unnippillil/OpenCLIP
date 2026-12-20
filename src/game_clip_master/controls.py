"""Thread-safe controls. The optional Windows shortcut is registered only during capture."""

import sys
from contextlib import contextmanager
from threading import Event


class Controls:
    def __init__(self, progress=None, guard=None):
        self.stop = Event()
        self.mark = Event()
        self.progress = progress
        self.guard = guard
        self.metrics = {}

    def open_shortcut(self, stack, enabled):
        """A busy system shortcut must not cancel a desktop recording."""
        try:
            return stack.enter_context(shortcut(enabled)), False
        except (OSError, RuntimeError):
            return (lambda: False), True

    def report(self, seconds, scores, events):
        if self.progress:
            self.progress(seconds, scores, events)


@contextmanager
def shortcut(enabled):
    if not enabled:
        yield lambda: False
        return
    if sys.platform != "win32":
        raise OSError("Global replay marks require Windows")
    import ctypes
    from ctypes import wintypes

    # Register on the recording thread, with no keyboard hook or polling of key states.
    user32 = ctypes.windll.user32
    key = 0x4743
    wm_hotkey = 0x0312
    if not user32.RegisterHotKey(None, key, 0x4003, 0x77):  # no repeat, Ctrl + Alt + F8
        raise RuntimeError("Ctrl+Alt+F8 is unavailable. Disable the shortcut or close its owner.")

    def pressed():
        message = wintypes.MSG()
        return bool(
            user32.PeekMessageW(ctypes.byref(message), None, wm_hotkey, wm_hotkey, 1)
            and message.wParam == key
        )

    try:
        yield pressed
    finally:
        user32.UnregisterHotKey(None, key)
