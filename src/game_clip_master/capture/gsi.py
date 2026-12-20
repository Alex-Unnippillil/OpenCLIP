"""Opt-in Valve Game State Integration. Store only a digest and the local port."""

import hashlib
import json
import re
import secrets
import socket
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from ..league import STATS
from ..media import local_path

NAME = "gamestate_integration_openclip.cfg"
GAMES = {"cs2": ("csgo", 730), "dota": ("dota", 570)}


def validate(game, config):
    if (
        game not in GAMES
        or not isinstance(config, dict)
        or type(config.get("port")) is not int
        or not 1024 <= config["port"] <= 65535
        or not isinstance(config.get("digest"), str)
        or not re.fullmatch(r"[0-9a-f]{64}", config["digest"])
    ):
        raise ValueError("Invalid game score configuration")


def install(game, folder):
    """Write only a new, fixed-name CFG in a directory chosen by the player."""
    directory = local_path(local_path(folder).resolve(strict=True))
    if directory.name.lower() != "cfg" or directory.parent.name.lower() != GAMES[game][0]:
        raise ValueError(f"Select the game's {GAMES[game][0]}/cfg folder.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    token = secrets.token_hex(32)
    signals = (
        ["provider", "player_id", "player_match_stats"] if game == "cs2" else ["provider", "player"]
    )
    fields = "\n".join(f'        "{signal}" "1"' for signal in signals)
    contents = f'''"OpenCLIP"
{{
    "uri" "http://127.0.0.1:{port}/score"
    "timeout" "2.0"
    "buffer" "0.1"
    "throttle" "0.25"
    "heartbeat" "1.0"
    "auth"
    {{
        "token" "{token}"
    }}
    "data"
    {{
{fields}
    }}
}}
'''
    with (directory / NAME).open("x", encoding="ascii") as out:
        out.write(contents)
    return {"port": port, "digest": hashlib.sha256(token.encode()).hexdigest()}


def parse(game, data, digest):
    token = data["auth"]["token"]
    if not isinstance(token, str) or not secrets.compare_digest(
        hashlib.sha256(token.encode()).hexdigest(), digest
    ):
        raise ValueError
    provider = data["provider"]
    player = data["player"]
    if provider.get("appid") != GAMES[game][1]:
        raise ValueError
    identity = str(player["steamid"])
    if not re.fullmatch(r"[1-9]\d{5,19}", identity):
        raise ValueError
    if (game == "cs2" or "steamid" in provider) and str(provider.get("steamid")) != identity:
        raise ValueError
    stats = player["match_stats"] if game == "cs2" else player
    if any(type(stats.get(name)) is not int or not 0 <= stats[name] <= 10000 for name in STATS):
        raise ValueError
    return identity, {name: stats[name] for name in STATS}


class Scores:
    """Single overwrite slot. Retain no payloads, match logs or account names."""

    def __init__(self):
        self.latest = None
        self.player = None

    def scores(self):
        if not self.latest:
            raise ValueError
        when, identity, counters = self.latest
        if time.monotonic() - when > 3 or self.player not in (None, identity):
            self.player = None
            raise ValueError
        self.player = identity
        return counters


class Receiver(BaseHTTPRequestHandler):
    timeout = 0.5

    def log_message(self, *args):
        pass

    def do_POST(self):
        try:
            length = int(self.headers["Content-Length"])
            if (
                self.path != "/score"
                or not 1 <= length <= 65536
                or self.headers.get("Transfer-Encoding")
                or self.headers.get("Origin")
                or len(self.headers.get_all("Content-Length")) != 1
            ):
                raise ValueError
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError
            identity, stats = parse(self.server.game, json.loads(raw), self.server.digest)
        except (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError):
            self.send_response_only(400)
        else:
            self.server.feed.latest = (time.monotonic(), identity, stats)
            self.send_response_only(200)
        self.send_header("Content-Length", "0")
        self.end_headers()


class LocalServer(HTTPServer):
    allow_reuse_address = False

    def handle_error(self, request, client_address):
        # A disconnected client needs no response and should not fill logs.
        pass


@contextmanager
def listen(game, config):
    validate(game, config)
    with LocalServer(("127.0.0.1", config["port"]), Receiver) as server:
        server.feed = Scores()
        server.digest = config["digest"]
        server.game = game
        thread = Thread(target=server.serve_forever, args=(0.1,), daemon=True)
        thread.start()
        try:
            yield server.feed
        finally:
            server.shutdown()
            thread.join()
            server.feed.latest = None
