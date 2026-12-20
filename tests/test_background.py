"""Recorder regressions with local synthetic frames and real FFmpeg processes."""

import ast
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from game_clip_master import controls, processes, workbench
from game_clip_master.buffer.encoder import negotiate
from game_clip_master.capture import Frame
from game_clip_master.capture.windows import WindowsCapture
from game_clip_master.controls import Controls
from game_clip_master.editor import load
from game_clip_master.media import probe
from game_clip_master.recording import record
from game_clip_master.storage import Store


def test_helpers_keep_flags_and_pipes(monkeypatch):
    # Simulate the Windows constants even in Linux CI.
    monkeypatch.setattr(processes, "NO_WINDOW", 0x08000000)
    for name, fn in (("run", processes.run_tool), ("Popen", processes.start_tool)):
        monkeypatch.setattr(subprocess, name, lambda args, **kw: (args, kw))
        args, options = fn(["ffmpeg"], stdin=subprocess.PIPE, creationflags=0x200)
        assert args == ["ffmpeg"]
        assert options == dict(stdin=subprocess.PIPE, creationflags=0x08000200)


def test_desktop_console_tools_use_shared_launcher():
    root = Path(processes.__file__).parent
    for path in root.rglob("*.py"):
        if path == Path(processes.__file__):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf8"))):
            if isinstance(node, ast.Call):
                assert ast.unparse(node.func) not in {
                    "subprocess.run",
                    "subprocess.Popen",
                    "subprocess.call",
                    "subprocess.check_output",
                    "subprocess.check_call",
                    "os.system",
                    "os.popen",
                }, f"{path.name}:{node.lineno} must use processes.py"


def test_live_probe_record_save_and_replay_preserve_process_policy(tmp_path, monkeypatch):
    calls = []
    popen = subprocess.Popen

    def observed(*args, **kwargs):
        calls.append((args[0], kwargs.get("creationflags", 0)))
        return popen(*args, **kwargs)

    def busy(*args):
        raise RuntimeError("Hotkey already registered")

    def frames():
        for i in range(45):
            yield Frame(i / 30, np.full((72, 128, 3), i, dtype=np.uint8))

    monkeypatch.setattr(subprocess, "Popen", observed)
    monkeypatch.setattr(controls, "shortcut", busy)
    negotiate.cache_clear()
    source = SimpleNamespace(frames=frames)
    prefs = workbench.initial(tmp_path) | {"capture_encoder": "libx264"}
    with Store(tmp_path) as store:
        saved = record(store, source, Controls(), 128, 30, 2, preferences=prefs)
    assert saved["shortcut_failed"] and probe(saved["output"]).duration == pytest.approx(
        1.5, abs=0.05
    )
    control = Controls()
    control.mark.set()
    result = workbench.replay_session(tmp_path, prefs, control, source)
    assert result["shortcut_failed"] and result["events"] == 1
    assert load(result["edl"])["clips"][0]["label"] == "manual"
    assert not list(tmp_path.rglob("ring-*"))
    assert any("-encoders" in cmd for cmd, _ in calls)
    assert any("segment" in cmd for cmd, _ in calls)
    assert any("copy" in cmd for cmd, _ in calls)
    assert any(cmd[0] == "ffprobe" for cmd, _ in calls)
    if sys.platform == "win32":
        assert all(flags & subprocess.CREATE_NO_WINDOW for _, flags in calls)
        assert all(
            flags & subprocess.CREATE_NEW_PROCESS_GROUP for cmd, flags in calls if "rawvideo" in cmd
        )
    else:
        assert all(flags == 0 for _, flags in calls)


def test_capture_cancels_without_waiting_for_a_frame_and_scales_bgra(monkeypatch):
    import game_clip_master.capture.windows as win

    stop = Controls().stop
    stopped = []

    class Capture:
        def __init__(self, **kw):
            assert kw["window_hwnd"] == 57 and kw["monitor_index"] is None

        def event(self, callback):
            setattr(self, callback.__name__, callback)

        def start_free_threaded(self):
            pixels = np.full((108, 192, 4), [4, 8, 32, 255], dtype=np.uint8)
            self.on_frame_arrived(SimpleNamespace(frame_buffer=pixels), None)
            pixels.fill(0)
            return SimpleNamespace(is_finished=lambda: False, stop=lambda: stopped.append(True))

    monkeypatch.setitem(sys.modules, "windows_capture", SimpleNamespace(WindowsCapture=Capture))
    camera = WindowsCapture(window=57)
    camera.prepare(stop, 96)
    with camera.source() as read:
        frame = read()
        assert frame.shape == (54, 96, 3) and frame[0, 0].tolist() == [32, 8, 4]
    monkeypatch.setattr(win, "sys", SimpleNamespace(platform="win32"))
    stop.set()
    assert list(camera.frames()) == [] and stopped


def test_desktop_minimizes_marks_and_stops_without_reopening(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", os.getenv("QT_QPA_PLATFORM", "offscreen"))
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from game_clip_master.ui import main

    app = QApplication.instance() or QApplication([])
    w = main.Window(tmp_path)

    def wait_until(condition):
        limit = time.monotonic() + 25
        while not condition():
            app.processEvents()
            assert time.monotonic() < limit, w.status.text()
            time.sleep(0.01)
        app.processEvents()

    def frames():
        for i in range(1500):
            yield Frame(i / 30, np.full((96, 160, 3), i % 250, np.uint8))
            time.sleep(0.012)

    monkeypatch.setattr(main, "screen_source", lambda *_: SimpleNamespace(frames=frames))
    monkeypatch.setattr(w, "confirm", lambda _: True)
    w.values.update(hotkey=False, capture_encoder="libx264")
    try:
        w.show()
        app.processEvents()
        assert all(b.isVisible() for b in (w.arm, w.replay, w.record, w.minimize_capture))
        w.record.click()
        wait_until(lambda: w.tray.phase == "live")
        assert w.busy == "Manual" and (not w.isVisible() or w.isMinimized())
        assert w.tray.mark_action.isEnabled() and w.tray.stop_action.isEnabled()
        w.tray.mark_action.trigger()
        wait_until(
            lambda: (
                w.controls.metrics.get("manual_marks") == 1
                and w.controls.metrics["captured_seconds"] > 1
            )
        )
        w.tray.stop_action.trigger()
        wait_until(lambda: w.task is None)
        assert not w.isVisible() or w.isMinimized()
        assert w.pending_review and w.library.timeline is None
        assert probe(w.pending_review["output"]).duration >= 1
        assert not w.tray.stop_action.isVisible()
        w.tray.open_action.trigger()
        wait_until(lambda: w.library.timeline is not None and not w.library.pending)
        assert w.isVisible() and not w.isMinimized() and not w.pending_review
        assert w.heading.text() == "Editor"
        w.show_page("Capture")
        w.minimize_capture.click()
        assert workbench.Preferences(tmp_path).data["minimize_capture"] is False

        def watcher(home, values, control, report):
            report("waiting", None)
            control.stop.wait(12)
            return "Automatic highlights off"

        monkeypatch.setattr(main, "watch", watcher)
        w.arm.click()
        wait_until(lambda: w.capture_title.text() == "Waiting for game")
        assert w.isVisible() and not w.isMinimized() and w.stash_button.isVisible()
        w.stash_button.click()
        assert not w.isVisible() or w.isMinimized()
        w.tray.stop_action.trigger()
        wait_until(lambda: w.task is None)
        assert not w.isVisible() or w.isMinimized()
    finally:
        if w.task:
            w.stop()
            wait_until(lambda: w.task is None)
        w.close()
        app.processEvents()
