"""Loopback replay control and synthetic in-game score changes."""

from types import SimpleNamespace

import pytest

from game_clip_master.capture.score_watch import Observation, ReplayQueue, ScoreWatch
from game_clip_master.games import Window, defaults


def test_watch_only_focused_players_and_rebaseline_on_outages():
    match = Window(77, 42, r"C:\Game\League of Legends.exe")
    lobby = Window(5, 34, r"C:\Launcher\LeagueClientUx.exe")
    active = [lobby]
    t = [0]
    calls = []

    def scores():
        calls.append(t[0])
        if t[0] == 6:
            raise TimeoutError
        return dict(kills=t[0], assists=t[0] * 2, deaths=t[0])

    games = defaults()
    games["league"]["events"] = ["Elimination", "Assist"]
    watch = ScoreWatch(
        games,
        "test",
        monitor=lambda: active[0],
        client=lambda _: SimpleNamespace(scores=scores),
        clock=lambda: t[0],
    )

    def read(now):
        t[0] = now
        return watch.poll()

    assert not read(0).changes
    active[0] = match
    for now in (1, 2, 3):
        assert not read(now).changes
    assert calls == [3]
    assert read(4).changes == {"Elimination": 1, "Assist": 2}
    assert not read(6).identity
    assert not read(7).changes
    assert not read(11).changes
    active[0] = lobby
    assert not read(12).identity
    active[0] = match
    for now in (13, 14, 15):
        assert not read(now).changes
    assert calls == [3, 4, 6, 11, 15]
    assert read(16).changes == {"Elimination": 1, "Assist": 2}
    games["league"]["events"] = ["Victory"]
    with pytest.raises(ValueError):
        ScoreWatch(games, "test")


def test_postroll_merges_fights_discards_stale_and_cancels_on_focus_loss():
    q = ReplayQueue(4)
    target = (77, 42)
    other = (77, 84)
    saved = []

    def play(t):
        q.observe(Observation(target, "live", {"Elimination": 1}, t), target, t)

    def save(marker):
        saved.append(marker)
        return True

    play(0)
    assert not q.dispatch(other, 4, save)
    assert not q.dispatch(target, 5, save)
    play(8)
    assert not q.dispatch(target, 16, save)
    for t in (20, 21, 22, 25, 27):
        play(t)
        assert not q.dispatch(target, t, save)
    assert not q.dispatch(target, 28, lambda _: False)
    assert q.dispatch(target, 28.25, save)
    assert saved == [("Score · Elimination ×5", 8.25)]
    assert not q.dispatch(target, 29, save)
    q.observe(Observation(target, "live", {"Assist": 1}, 30), target, 35)
    assert not q.counts


def test_multi_session_review_is_a_new_edit_with_original_sources(tmp_path, sample):
    from game_clip_master.editor import load
    from game_clip_master.recording import add_media
    from game_clip_master.storage import Store
    from game_clip_master.workbench import session_review

    recordings = [sample("one.mp4"), sample("two.mp4")]
    sessions = []
    for source in recordings:
        with Store(tmp_path) as store:
            sessions.append(add_media(store, source, "Score · Assist", seconds_after=1))
    assert session_review(tmp_path, []) is None
    assert session_review(tmp_path, sessions[:1]) == sessions[0]
    result = session_review(tmp_path, [sessions[0], {"events": 0}, sessions[1]])
    assert result["sessions"] == result["events"] == 2
    clips = load(result["edl"])["clips"]
    assert [c["source"] for c in clips] == list(map(str, recordings))
    assert all(c["moment"] == 2 and c["label"] == "Score · Assist" for c in clips)
    assert all(len(load(s["edl"])["clips"]) == 1 for s in sessions)
    with Store(tmp_path) as store:
        assert len(store.library()) == 2
