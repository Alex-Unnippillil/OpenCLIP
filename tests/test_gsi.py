"""Synthetic local CS2 and Dota 2 events. No installed game required."""

import http.client
import json
import re
import socket

import pytest

from game_clip_master.capture.gsi import NAME, install, listen
from game_clip_master.league import LeagueEvents
from game_clip_master.workbench import Preferences, initial


@pytest.mark.parametrize("game,folder,appid", [("cs2", "csgo", 730), ("dota", "dota", 570)])
def test_local_game_feed_validates_and_drops_old_scores(tmp_path, game, folder, appid):
    directory = tmp_path / folder / "cfg"
    directory.mkdir(parents=True)
    config = install(game, directory)
    path = directory / NAME
    cfg = path.read_text()
    token = re.search(r'"token" "([0-9a-f]+)"', cfg)[1]
    assert token not in str(config) and "127.0.0.1" in cfg
    with pytest.raises(FileExistsError):
        install(game, directory)
    assert path.read_text() == cfg
    with pytest.raises(ValueError):
        install(game, tmp_path)
    counts = dict(kills=1, assists=3, deaths=1)
    identity = "76561198000000234"
    player = dict(steamid=identity)
    payload = dict(auth={"token": token}, provider=dict(appid=appid), player=player)
    if game == "cs2":
        payload["provider"]["steamid"] = identity

    def post(data, expected=200):
        connection = http.client.HTTPConnection("127.0.0.1", config["port"], timeout=2)
        try:
            connection.request("POST", "/score", json.dumps(data))
            assert connection.getresponse().status == expected
        finally:
            connection.close()

    with listen(game, config) as feed:
        now = [0]
        model = LeagueEvents(
            feed,
            None,
            ["Elimination", "Assist", "Failure"],
            lambda _: None,
            lambda: now[0],
            tag_scores=True,
        )

        def send():
            if game == "cs2":
                player["match_stats"] = counts
            else:
                player.update(counts)
            post(payload)

        post({}, 400)
        post(payload | {"auth": {"token": "invalid"}}, 400)
        post(payload | {"player": {"steamid": "1"}}, 400)
        post(payload | {"provider": {"appid": 123}}, 400)
        # Declare an oversized payload without sending it. A rejection must
        # arrive before the server attempts to read the body.
        connection = http.client.HTTPConnection("127.0.0.1", config["port"], timeout=2)
        connection.request("POST", "/score", headers={"Content-Length": "70000"})
        assert connection.getresponse().status == 400
        connection.close()
        assert feed.latest is None
        send()
        assert model.changes() == {}
        now[0] += 1
        counts["kills"] += 1
        send()
        assert model.score(None) == (1.0, "Score · Elimination")
        now[0] += 1
        assert model.changes() == {}
        counts["kills"] = 0
        send()
        now[0] += 1
        assert model.changes() == {}
        now[0] += 1
        counts["assists"] += 1
        send()
        assert model.changes() == {"Assist": 1}
    assert feed.latest is None
    with socket.socket() as sock:
        sock.settimeout(1)
        assert sock.connect_ex(("127.0.0.1", config["port"])) != 0


def test_old_game_preferences_preserve_customization(tmp_path):
    data = initial(tmp_path)
    del data["games"]["cs2"]["cues"]["Assist"]
    data["games"]["cs2"]["events"] = ["Elimination"]
    data["games"]["cs2"]["cues"]["Elimination"] = "local text"
    (tmp_path / "preferences.json").write_text(json.dumps(data))
    prefs = Preferences(tmp_path)
    assert not prefs.warning
    cs = prefs.data["games"]["cs2"]
    assert cs["events"] == ["Elimination"]
    assert cs["cues"]["Elimination"] == "local text"
    assert "Assist" in cs["cues"]
