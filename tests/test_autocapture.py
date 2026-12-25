"""End-to-end synthetic game footage. No desktop, account or external network."""

import hashlib
import sys
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from game_clip_master import league, workbench
from game_clip_master.capture import Frame
from game_clip_master.capture import windows as win
from game_clip_master.controls import Controls
from game_clip_master.editor import load
from game_clip_master.fusion import Signals
from game_clip_master.games import EventGate, Window
from game_clip_master.highlights import Suggestions
from game_clip_master.media import probe


def test_setup_pins_only_riot_and_checks_again_on_use(tmp_path, monkeypatch):
    downloaded = b"test public root"
    monkeypatch.setattr(league, "ROOT_HASH", hashlib.sha256(downloaded).hexdigest())
    payload = [b"unexpected", downloaded]
    calls = []

    def fetch(url, timeout):
        assert url == "https://static.developer.riotgames.com/docs/lol/riotgames.pem"
        assert timeout <= 10
        return BytesIO(payload.pop(0))

    def opener(policy):
        assert policy.redirect_request() is None
        return SimpleNamespace(open=fetch)

    monkeypatch.setattr(league, "build_opener", opener)
    monkeypatch.setattr(
        league.ssl.SSLContext, "load_verify_locations", lambda self, cadata: calls.append(cadata)
    )
    with pytest.raises(ValueError, match="changed"):
        league.install_root(tmp_path)
    assert not list(tmp_path.iterdir()) and not calls
    root = Path(league.install_root(tmp_path))
    assert calls == [downloaded.decode()]
    root.write_bytes(b"wrong")
    with pytest.raises(ValueError, match="changed"):
        league.LiveClient(root)
    assert len(calls) == 1


def test_multikill_changes_bypass_banner_cooldown():
    counts = iter([0, 1, 2, 2, 3])
    client = SimpleNamespace(scores=lambda: dict(kills=next(counts), deaths=0, assists=0))
    times = iter(range(5))
    scores = league.LeagueEvents(
        client, None, ["Elimination"], lambda x: None, lambda: next(times), tag_scores=True
    )
    gate = EventGate(["Elimination"], cooldown=30)
    fired = []
    for t in range(5):
        score, label = scores.score(None)
        if gate.update(Signals(t, score), label).triggered:
            assert label == "Score · Elimination"
            fired.append(t)
    assert fired == [1, 2, 4]
    assert not EventGate(["Assist"]).update(Signals(0, 1), label).triggered


def test_suggestions_bound_history_ignore_one_change_and_prefer_manual():
    d = Suggestions("Balanced", 30)
    a, b = [np.full((90, 160, 3), i, np.uint8) for i in (25, 190)]
    for i in range(15):
        assert d.sample(i / 3, a if i < 8 else b, None) is None
    assert not d.flush()
    d.sample(5, a, None)
    d.sample(5.34, b, None)
    assert d.candidate
    d.confirmed(5)
    assert not d.flush()
    hits = []
    for i in range(17, 600):
        peak = d.sample(i / 3, a if i % 2 else b, None)
        if peak:
            hits.append(peak)
        assert not d.detector.peaks
    assert len(hits) == 2 and hits[0].time >= 35 and hits[1].time - hits[0].time >= 90


@pytest.mark.parametrize("backup", [True, False])
def test_no_ocr_missing_certificate_focus_loss_and_unmarked_play(tmp_path, monkeypatch, backup):
    values = workbench.initial(tmp_path) | dict(
        quality="1440p · 60 fps",
        activity_backup=backup,
        hotkey=False,
        league_root=str(tmp_path / "removed.pem"),
        capture_encoder="libx264",
    )
    assert workbench.auto_quality(values | {"auto_light": False}) == values["quality"]
    target = Window(51, 62, r"C:\Game\League of Legends.exe")
    state = [(51, 62)]
    controls = Controls()
    messages = []
    reads = []

    def broken(rgb):
        reads.append(1)
        raise RuntimeError("OCR not installed")

    monkeypatch.setattr(workbench.banners, "read", broken)

    class Camera:
        def __init__(self, fps, *, window, guard):
            assert window == 51 and guard() and fps == 30

        def frames(self):
            for i in range(50):
                yield Frame(
                    i / 30, np.full((90, 160, 3), 20 if i < 20 or i >= 30 else 190, np.uint8)
                )
            state[0] = (52, 62)
            yield Frame(50 / 30, np.zeros((90, 160, 3), np.uint8))
            pytest.fail("Captured after game lost focus")

    def report(key, value):
        messages.append((key, value))
        if key == "saved":
            controls.stop.set()

    workbench.watch(tmp_path, values, controls, report, lambda: target, lambda: state[0], Camera)
    assert ("detector_error", "RuntimeError") in messages and len(reads) == 1
    assert ("scores", "Certificate unavailable") in messages
    result = messages[-1][1]
    assert result["events"] == int(backup)
    assert controls.guard is None
    if not backup:
        assert result["edl"] is None
        return
    path = Path(result["edl"])
    plan = load(path)
    assert plan["output_fps"] == 30
    (clip,) = plan["clips"]
    assert clip["label"] == "Suggested · Fast action" and clip["score"] < 0.7
    assert probe(path.parent / clip["source"]).duration == pytest.approx(50 / 30, abs=0.05)


def test_window_closes_before_foreground_switch(monkeypatch):
    pixels = np.zeros((48, 64, 3), np.uint8)
    frames = iter([pixels, None])

    @contextmanager
    def source():
        def read():
            if next(frames) is None:
                raise win.WindowClosed
            return pixels

        yield read

    camera = win.WindowsCapture(window=47, guard=lambda: True)
    monkeypatch.setattr(camera, "source", source)
    monkeypatch.setattr(win, "sys", SimpleNamespace(platform="win32"))
    assert len(list(camera.frames())) == 1


@pytest.mark.parametrize("target", [None, 47])
def test_high_refresh_callbacks_are_dropped_before_conversion(monkeypatch, target):
    converted = []
    clock = [100.0]
    monkeypatch.setattr(win, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(win, "rgb_converter", lambda: converted.append)

    class Capture:
        def __init__(self, **opts):
            assert opts["window_hwnd"] == target
            assert opts["monitor_index"] == (None if target else 1)

        def event(self, handler):
            setattr(self, handler.__name__, handler)

        def start_free_threaded(self):
            for i in range(240):
                clock[0] = 100 + i / 240
                self.on_frame_arrived(SimpleNamespace(frame_buffer=i), None)
            self.on_closed()
            return SimpleNamespace(is_finished=lambda: True)

    monkeypatch.setitem(sys.modules, "windows_capture", SimpleNamespace(WindowsCapture=Capture))
    with win.WindowsCapture(30, window=target).source() as read:
        with pytest.raises(win.WindowClosed if target else RuntimeError):
            read()
    assert converted == list(range(0, 240, 8))


def test_match_stall_finalizes_mark_instead_of_replaying_missed_frames(tmp_path):
    from game_clip_master.pipeline import Session, Settings
    from game_clip_master.storage import Store

    pixels = np.zeros((48, 64, 3), np.uint8)

    def frames():
        for i in range(24):
            yield Frame(i / 24, pixels)
        yield Frame(8, pixels)
        pytest.fail("expected a pause")

    with Store(tmp_path) as store:
        session = Session(
            store,
            None,
            Settings(7, 3, 3, 24, marks=(0.5,)),
            Controls(guard=lambda: True),
            keep_events=True,
        )
        result = session.live(
            SimpleNamespace(frames=frames), None, 24, "libx264", replay=True, low_impact=True
        )
    assert result["overloaded"] and result["repeated_frames"] == 0
    assert result["events"] == 1 and load(result["edl"])["clips"][0]["label"] == "manual"


def test_game_first_paces_expensive_reads_then_recovers():
    metrics = {"captured_seconds": 1, "repeated_frames": 4}
    visual = workbench.LiveVisual(None, True, None, lambda: metrics)
    visual.last_ram_check = 10
    visual.pace(0.1, 10)
    assert visual.delay == 1.5
    metrics.update(captured_seconds=3)
    visual.pace(0.01, 12)
    assert visual.delay == 1.5
    visual.last_ram_check = 19
    for instant in range(16, 21):
        visual.pace(0.01, instant)
    assert visual.delay == 0.48
    visual.pace(0.9, 22)
    assert visual.delay == 2
