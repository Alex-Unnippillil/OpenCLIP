import http.client
import json
import shutil
import ssl
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Timer
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from game_clip_master import banners, workbench
from game_clip_master.capture import Frame
from game_clip_master.controls import Controls
from game_clip_master.fusion import Signals
from game_clip_master.games import (
    GAMES,
    Banners,
    EventGate,
    Focus,
    PromptEvents,
    Window,
    defaults,
    identify,
    validate_games,
)
from game_clip_master.league import LeagueEvents, LiveClient
from game_clip_master.media import probe
from game_clip_master.storage import Store
from game_clip_master.workbench import Preferences, initial, watch


@pytest.mark.parametrize("key", GAMES)
def test_profile_matches_only_selected_events(key):
    item = defaults()[key]
    for event, phrases in item["cues"].items():
        match = Banners(item | {"events": [event]}, lambda text: text)
        for phrase in phrases.split("|"):
            assert match.score(" * " + phrase.upper() + "! ") == (1.0, event)
        other = next(k for k in item["cues"] if k != event)
        assert match.score(item["cues"][other].split("|")[0])[0] == 0


def test_cues_single_line_editable_and_private():
    settings = defaults()["league"]
    settings["cues"]["Victory"] = "Vainqueur|You won"
    match = Banners(settings, lambda text: text)
    assert match.score("VAINQUEUR ! name") == (1.0, "Victory")
    for phrase in ("Vainqueurs", "you\nwon", "Victory", "assists", "assistance"):
        assert match.score(phrase) == (0.0, "no match")


def test_window_identity_fails_closed():
    target = Window(17, 23, r"C:\Games\LEAGUE OF LEGENDS.exe")
    games = defaults()
    focus = Focus(games)
    for w in [
        None,
        Window(0, 23, target.path),
        Window(17, 23, "League of Legends.exe.fake"),
        Window(17, 23, "dota2.exe"),
    ]:
        assert not identify(w, games)
    assert [focus.update(v) for v in [target, target, None, target, target, target]] == [
        None
    ] * 5 + ["league"]
    assert not focus.update(Window(17, 24, target.path))
    games["league"]["path"] = r"D:\Live\League of Legends.exe"
    assert not identify(target, games)
    games["league"]["path"] = target.path.lower()
    assert identify(target, games) == "league"
    games["poe2"]["enabled"] = True
    with pytest.raises(ValueError, match="executable"):
        validate_games(games)
    games["poe2"]["path"] = target.path
    assert not identify(target, games)
    games["poe2"]["path"] = r"\\server\foo\bar.exe"
    with pytest.raises(ValueError, match="local"):
        validate_games(games)


def test_game_window_check_has_no_media_dependency():
    controls = SimpleNamespace(stop=SimpleNamespace(wait=lambda delay: False))
    target = Window(28, 17, r"C:\Game\League of Legends.exe")
    assert "League of Legends matched" in workbench.check_window(
        defaults(), controls, lambda: target
    )
    assert "No match" in workbench.check_window(defaults(), controls, lambda: None)
    controls = Controls()
    controls.stop.set()
    assert "cancelled" in workbench.check_window(
        defaults(), controls, lambda: pytest.fail("Unexpected read")
    )


def test_preferences_round_trip_and_recovery(tmp_path):
    pref = Preferences(tmp_path)
    games = defaults()
    games["cs2"].update(enabled=True, events=["Elimination"])
    pref.save(dict(games=games, seconds=105, style="Geek", minutes=90, notify=False))
    games["cs2"]["events"].clear()
    with pytest.raises(ValueError):
        pref.save({"games": games})
    loaded = Preferences(tmp_path)
    assert loaded.data == pref.data
    assert loaded.data["games"]["cs2"]["events"] == ["Elimination"]
    assert not loaded.data["notify"]
    assert not {"armed", "recording"} & loaded.data.keys()
    with pytest.raises(ValueError):
        pref.save({"folder": "https://example.org/dir"})
    pref.path.write_text("{!", encoding="utf-8")
    recovered = Preferences(tmp_path)
    assert recovered.warning and recovered.data == initial(tmp_path)


def test_prompt_and_banner_cooldown():
    config = defaults()["league"] | {"events": ["Victory", "Assist"]}
    model = PromptEvents(
        GAMES["league"], config, lambda prompts: SimpleNamespace(score=lambda i: (0.9, prompts[i]))
    )
    assert model.score(0)[0] == 0
    assert model.score(3) == (0.9, "Victory")
    gate = EventGate(config["events"])

    def fire(time, label="Victory", score=1):
        return gate.update(Signals(time, score, None, None), label).triggered

    assert fire(0)
    assert not fire(7)
    assert fire(8, "Assist")
    assert not fire(9, "Failure")
    assert not fire(10, "Assist")
    assert not fire(11, score=0.6)
    assert fire(14, "Assist")


def test_real_local_ocr_reads_banner():
    if sys.platform != "win32" and shutil.which("tesseract") is None:
        pytest.skip("Tesseract unavailable")
    image = Image.new("RGB", (820, 340), "white")
    ImageDraw.Draw(image).text(
        (210, 130), "VICTORY", font=ImageFont.load_default(size=78), fill="black"
    )
    match = Banners(defaults()["league"], banners.read)
    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            score = pool.submit(match.score, np.array(image)).result(timeout=20)
        except RuntimeError as exc:
            if "Install a Windows OCR language" in str(exc):
                pytest.skip(str(exc))
            raise
    assert score == (1.0, "Victory")


def test_armed_watcher_uses_only_target_and_saves_on_focus_loss(tmp_path, monkeypatch):
    values = initial(tmp_path) | {"hotkey": False}
    target = Window(84, 5, r"C:\Games\League of Legends.exe")
    controls = Controls()
    results = []
    active = [(84, 5)]

    class Capture:
        def __init__(self, fps, *, window, guard):
            assert fps == 30 and window == 84 and guard()

        def frames(self):
            for i in range(30):
                yield Frame(i / 30, np.zeros((48, 64, 3), np.uint8))
            active[0] = (84, 9)
            yield Frame(1, np.full((48, 64, 3), 255, np.uint8))
            pytest.fail("Continued after foreground switch")

    def report(key, value):
        results.append((key, value))
        if key == "saved":
            controls.stop.set()

    monkeypatch.setattr(workbench.banners, "read", lambda _: "private text\nVICTORY")
    timeout = Timer(15, controls.stop.set)
    timeout.start()
    try:
        watch(tmp_path, values, controls, report, lambda: target, lambda: active[0], Capture)
    finally:
        timeout.cancel()
    assert controls.guard is None
    assert [k for k, _ in results] == ["waiting", "loading", "recording", "saved"]
    assert results[-1][1]["captured_seconds"] == 1
    from game_clip_master.editor import load

    clip = load(results[-1][1]["edl"])["clips"][0]
    assert clip["label"] == "Victory" and clip["moment"] == 0 and clip["score"] == 1
    with Store(tmp_path) as store:
        (item,) = store.library()
        assert item["label"] == "Victory" and item["source"] == "League of Legends"
        assert item["offset"] == 0
        assert probe(item["path"]).duration == pytest.approx(1, abs=0.05)
        assert "private text" not in "".join(store.db.iterdump())


def test_league_local_only_transport(monkeypatch, tmp_path):
    data = iter(["User#1 &?", {"kills": 2, "deaths": 0, "assists": 3}, {"kills": False}, {}])
    calls = []

    class LocalConnection:
        def __init__(self, host, port, timeout, context):
            assert host == "127.0.0.1" and port == 2999 and timeout < 1
            assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED

        def request(self, method, path):
            assert method == "GET"
            calls.append(path)

        def getresponse(self):
            value = next(data)
            return SimpleNamespace(
                status=200 if value else 302, read=lambda limit: json.dumps(value).encode()
            )

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPSConnection", LocalConnection)
    monkeypatch.setattr(ssl.SSLContext, "load_verify_locations", lambda self, cafile: None)
    client = LiveClient(tmp_path)
    assert client.scores()["kills"] == 2
    assert calls == [
        "/liveclientdata/activeplayername",
        "/liveclientdata/playerscores?riotId=User%231%20%26%3F",
    ]
    with pytest.raises(ValueError, match="Invalid"):
        client.scores()
    with pytest.raises(ValueError, match="unavailable"):
        client.scores()
    assert len(calls) == 4


def test_league_player_deltas_new_session_and_fallback():
    now = [0]
    state = []
    data = iter([(5, 2, 0), (6, 2, 0), (6, 2, 1), (6, 3, 1), (0, 0, 0), None, (18, 5, 9)])

    def scores():
        row = next(data)
        if row is None:
            raise TimeoutError
        return dict(zip(("kills", "deaths", "assists"), row, strict=True))

    settings = defaults()["league"]
    detector = LeagueEvents(
        SimpleNamespace(scores=scores),
        Banners(settings, lambda x: x),
        settings["events"],
        state.append,
        lambda: now[0],
    )

    def label(t, text="assist"):
        now[0] = t
        return detector.score(text)[1]

    assert label(0) == "no match"
    assert label(0.1, "VICTORY") == "Victory"
    assert label(1) == "Elimination"
    assert label(2) == "Assist"
    assert label(3) == "Failure"
    assert label(4) == "no match"
    assert label(5) == "Assist"
    assert label(11) == "no match"
    assert state == ["Local scores", "Visual fallback", "Local scores"]


def test_migrate_games_and_filter_noisy_hud(tmp_path):
    old = defaults()
    del old["valorant"], old["apex"]
    del old["league"]["zone"], old["league"]["cooldown"], old["league"]["confirm"]
    old["league"]["cues"]["Assist"] = "my custom phrase"
    (tmp_path / "preferences.json").write_text(json.dumps(dict(games=old)), encoding="utf8")
    prefs = Preferences(tmp_path)
    assert not prefs.warning
    games = prefs.data["games"]
    assert games["league"]["cues"]["Assist"] == "my custom phrase"
    assert not games["valorant"]["enabled"]
    games["apex"].update(confirm=True, zone="Lower", cooldown=3)
    validate_games(games)
    reader = Banners(games["apex"], lambda a: "Knocked down" if a.min() else "")
    hud = np.ones((20, 10, 3), dtype=np.uint8)
    hud[:10] = 0
    assert reader.score(hud)[0] == 0
    assert reader.score(hud) == (1.0, "KO")
    assert reader.score(hud * 0)[0] == 0
    assert reader.score(hud)[0] == 0
    for key in ("apex", "fortnite"):
        read = Banners(games[key] | dict(zone="Default", confirm=False), lambda s: s)
        for line in ["You were eliminated", "Knocked down by enemy", "Eliminated by someone"]:
            assert read.score(line)[0] == 0
    games["valorant"]["zone"] = "all"
    with pytest.raises(ValueError):
        validate_games(games)
