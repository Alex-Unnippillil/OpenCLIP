import base64
import hashlib
import json
import os
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from PySide6.QtNetwork import QHostAddress
from PySide6.QtTest import QTest
from PySide6.QtWebSockets import QWebSocketServer
from PySide6.QtWidgets import QApplication

from game_clip_master.capture.obs import identify, import_replay, performance
from game_clip_master.editor import load
from game_clip_master.storage import Store
from game_clip_master.ui.main import Window


def test_identify_and_stats():
    hello = {"authentication": {"salt": "sample", "challenge": "example"}}
    data = identify(hello, "local-test")
    first = base64.b64encode(hashlib.sha256(b"local-testsample").digest())
    expected = base64.b64encode(hashlib.sha256(first + b"example").digest()).decode()
    assert data == {"authentication": expected, "rpcVersion": 1, "eventSubscriptions": 64}
    assert "authentication" not in identify({}, "unused")
    with pytest.raises(ValueError, match="password"):
        identify(hello, "")
    sample = {
        "activeFps": 59.95,
        "averageFrameRenderTime": 3.21,
        "outputSkippedFrames": 10,
        "outputTotalFrames": 800,
        "renderSkippedFrames": 40,
        "renderTotalFrames": 900,
    }
    now = sample | {"renderSkippedFrames": 41, "renderTotalFrames": 950, "outputTotalFrames": 900}
    assert "2.0% render skips" in performance(now, sample)
    assert "0.0% output skips" in performance(now, sample)
    assert "skips" not in performance(sample, now)


def test_only_index_selected_local_replays(tmp_path, sample):
    folder = tmp_path / "obs"
    folder.mkdir()
    source = sample()
    for path in (str(source), "https://example.org/a.mkv", "clip.mp4", r"\\pc\media\file.mp4"):
        with pytest.raises(ValueError):
            import_replay(tmp_path, folder, path, 30)
    assert not (tmp_path / "clips.sqlite3").exists()


def test_replay_controls_and_external_obs_saves(tmp_path, sample, monkeypatch):
    app = QApplication.instance() or QApplication([])
    server = QWebSocketServer("local test", QWebSocketServer.SslMode.NonSecureMode)
    assert server.listen(QHostAddress(QHostAddress.SpecialAddress.LocalHost), 0)
    source = sample()
    original = source.read_bytes()
    w = Window(tmp_path / "library")
    panel = w.obs
    messages = []

    def until(test):
        end = time.monotonic() + 10
        while not test():
            app.processEvents()
            time.sleep(0.01)
            assert time.monotonic() < end, (w.status.text(), panel.note.text())

    def send(op, data):
        peer.sendTextMessage(json.dumps({"op": op, "d": data}))

    def respond(item, result=None, ok=True):
        send(7, item["d"] | {"requestStatus": {"result": ok}, "responseData": result or {}})

    def saved():
        send(5, {"eventType": "ReplayBufferSaved", "eventData": {"savedReplayPath": str(source)}})

    try:
        w.show()
        w.resize(984, 630)
        panel.connect(server.serverPort(), "secret-test", source.parent)
        until(server.hasPendingConnections)
        peer = server.nextPendingConnection()
        peer.textMessageReceived.connect(lambda msg: messages.append(json.loads(msg)))
        send(0, {"rpcVersion": 1, "authentication": {"salt": "a", "challenge": "b"}})
        until(lambda: messages)
        assert messages[0]["op"] == 1 and "secret-test" not in str(messages)
        assert not panel.link.password
        send(2, {"negotiatedRpcVersion": 1})
        until(lambda: len(messages) >= 4)
        for item in messages[1:4]:
            command = item["d"]["requestType"]
            assert command in ("GetReplayBufferStatus", "GetVideoSettings", "GetStats")
            if command == "GetReplayBufferStatus":
                respond(item, {"outputActive": False})
            if command == "GetVideoSettings":
                respond(item, {"fpsNumerator": 60000, "fpsDenominator": 1001})
        until(lambda: panel.toggle.isEnabled() and panel.link.fps == 60)
        assert not panel.save.isEnabled() and not w.arm.isEnabled()
        panel.toggle.click()
        until(lambda: len(messages) == 5)
        assert messages[4]["d"]["requestType"] == "StartReplayBuffer"
        respond(messages[4])
        until(lambda: len(messages) == 6)
        respond(messages[5], {"outputActive": True})
        until(panel.save.isEnabled)
        assert w.views["Capture"].horizontalScrollBar().maximum() == 0
        panel.save.click()
        panel.save.click()
        until(lambda: len(messages) == 7)
        assert messages[6]["d"]["requestType"] == "SaveReplayBuffer"
        respond(messages[6])
        QTest.qWait(50)
        assert not panel.latest and not panel.save.isEnabled()
        saved()
        until(panel.edit.isEnabled)
        assert w.library.timeline is None
        assert load(panel.latest)["output_fps"] == 60
        panel.edit.click()
        until(lambda: not w.library.pending)
        assert w.library.timeline.clips[0]["source"] == str(source)
        assert w.heading.text() == "Editor"
        assert panel.recent.count() == 1
        another = sample("second.mp4")
        send(5, {"eventType": "ReplayBufferSaved", "eventData": {"savedReplayPath": str(another)}})
        until(lambda: panel.recent.count() == 2)
        assert len(w.library.timeline.clips) == 1
        w.show_page("Capture")
        panel.recent.selectAll()
        panel.assemble.click()
        assert [clip["source"] for clip in w.library.timeline.clips] == [str(source), str(another)]
        until(lambda: not w.library.pending)
        with Store(tmp_path / "library") as db:
            _, item = db.library()
            assert item["path"] == str(source) and item["label"] == "OBS Replay"
        # A real loopback OBS connection with a simulated focused score source.
        from game_clip_master.capture.score_watch import Observation
        from game_clip_master.ui import obs

        focus = (14, 4)
        counts = [{"Elimination": 1}]

        class Watch:
            def __init__(self, games, root):
                assert root.endswith("root.pem")

            def poll(self):
                return Observation(
                    focus, "Watching", counts.pop() if counts else {}, time.monotonic()
                )

        monkeypatch.setattr(obs, "active_window", lambda: focus)
        monkeypatch.setattr(obs, "ScoreWatch", Watch)
        monkeypatch.setattr(
            obs.QMessageBox, "question", lambda *_: obs.QMessageBox.StandardButton.Yes
        )
        assert w.update_pref("league_root", str(tmp_path / "root.pem"))
        assert w.update_pref("minimize_capture", False)
        panel.delay.setValue(0)
        panel.auto.click()
        assert panel.watcher and w.tray.obs_stop.isVisible()
        until(
            lambda: (
                len([m for m in messages if m["d"].get("requestType") == "SaveReplayBuffer"]) == 2
            )
        )
        assert panel.link.saving
        event = sample("score.mp4")
        send(5, {"eventType": "ReplayBufferSaved", "eventData": {"savedReplayPath": str(event)}})
        until(lambda: panel.recent.count() == 3)
        (clip,) = load(panel.latest)["clips"]
        assert clip["label"] == "Score · Elimination"
        assert 0 < clip["moment"] < 3
        assert panel.link.marker is None and not panel.link.saving
        w.tray.obs_stop.trigger()
        assert panel.watcher is None and not panel.watch_timer.isActive()
        assert panel.link.active and not w.tray.obs_stop.isVisible()
        panel.disconnect.click()
        app.processEvents()
        assert w.arm.isEnabled() and panel.link is None
        assert "StopReplayBuffer" not in str(messages)
        assert source.read_bytes() == original
        assert not list((tmp_path / "library").rglob("*.mp4"))
        assert all(
            "secret-test" not in p.read_text() for p in Path(tmp_path / "library").rglob("*.json")
        )
    finally:
        w.close()
        server.close()
        app.processEvents()
