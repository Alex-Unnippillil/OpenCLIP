"""Opt-in Live Client Data reads for the current player on this PC only."""

import hashlib
import http.client
import json
import ssl
import time
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, build_opener

from .media import local_path

STATS = {"kills": "Elimination", "assists": "Assist", "deaths": "Failure"}


ROOT_FILE = "riotgames-da884275.pem"
ROOT_HASH = "da884275737f024b33c93ae5d28bdb002768a3cb73752ab40254a32218193521"


def verified_root(data):
    if hashlib.sha256(data).hexdigest() != ROOT_HASH:
        raise ValueError(
            "Riot certificate changed. Update OpenCLIP or select a verified root in Game events."
        )
    return data.decode("ascii")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def install_root(home):
    """Explicit setup only. No redirects, account requests or system trust changes."""
    path = local_path(home).resolve() / ROOT_FILE
    url = "https://static.developer.riotgames.com/docs/lol/riotgames.pem"
    try:
        with build_opener(NoRedirect()).open(url, timeout=8) as response:
            data = response.read(16385)
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError(
            "Could not fetch the Riot certificate. Visual detection is still available."
        ) from exc
    verified_root(data)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    try:
        Path(tmp.name).replace(path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    LiveClient(path)
    return str(path)


class LiveClient:
    def __init__(self, root):
        # Use the user-selected Riot root only. Never alter the Windows trust store.
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        path = local_path(root)
        resolved = local_path(path.resolve(strict=True))
        if path.name.lower() == ROOT_FILE:
            with resolved.open("rb") as cert:
                self.tls.load_verify_locations(cadata=verified_root(cert.read(16385)))
        else:
            self.tls.load_verify_locations(cafile=str(resolved))
        self.player = None

    def _read(self, path):
        connection = http.client.HTTPSConnection("127.0.0.1", 2999, timeout=0.35, context=self.tls)
        try:
            connection.request("GET", "/liveclientdata/" + path)
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError("Local client unavailable")
            raw = response.read(8193)
            if len(raw) > 8192:
                raise ValueError("Unexpected local response")
            return json.loads(raw)
        finally:
            connection.close()

    def scores(self):
        if self.player is None:
            name = self._read("activeplayername")
            if not isinstance(name, str) or not 1 <= len(name) <= 128:
                raise ValueError("No active player")
            self.player = quote(name, safe="")
        scores = self._read("playerscores?riotId=" + self.player)
        if not isinstance(scores, dict) or any(
            type(scores.get(k)) is not int or not 0 <= scores[k] <= 10000 for k in STATS
        ):
            raise ValueError("Invalid player scores")
        return {k: scores[k] for k in STATS}


class LeagueEvents:
    """Poll on the analysis worker. Reset the baseline across gaps and score resets."""

    def __init__(
        self, client, visual, events, notify, clock=time.monotonic, *, tag_scores=False, retry=5
    ):
        self.retry = retry
        self.tag_scores = tag_scores
        self.client, self.visual, self.events = client, visual, set(events)
        self.clock, self.notify = clock, notify
        self.previous = self.connected = None
        self.next_poll = 0
        self.last_poll = None

    def status(self, connected):
        if self.connected != connected:
            self.connected = connected
            self.notify("Local scores" if connected else "Visual fallback")

    def changes(self):
        """Return every enabled player counter change for this poll."""
        now = self.clock()
        if now >= self.next_poll:
            self.next_poll = now + 0.75
            try:
                scores = self.client.scores()
            except (OSError, ValueError, http.client.HTTPException, RecursionError):
                self.previous = None
                self.client.player = None
                self.next_poll = now + self.retry
                self.status(False)
            else:
                self.status(True)
                previous, self.previous = self.previous, scores
                last, self.last_poll = self.last_poll, now
                if (
                    previous is not None
                    and now - last < 4
                    and all(scores[k] >= previous[k] for k in STATS)
                ):
                    return {
                        event: scores[key] - previous[key]
                        for key, event in STATS.items()
                        if scores[key] > previous[key] and event in self.events
                    }
        return {}

    def score(self, rgb):
        if changes := self.changes():
            event = next(iter(changes))
            return 1.0, f"Score · {event}" if self.tag_scores else event
        # Victory still comes from visible cues. Do not mistake another player's
        # on-screen kills for changes to the active player's own scoreboard.
        if self.connected and "Victory" not in self.events:
            return 0.0, "no match"
        score, label = self.visual.score(rgb)
        if self.connected and label != "Victory":
            return 0.0, "no match"
        return score, label
