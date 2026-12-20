"""Player-score detection for an existing OBS replay buffer. No image capture."""

import time
from collections import Counter
from dataclasses import dataclass

from ..games import Focus, foreground
from ..league import STATS, LeagueEvents, LiveClient


@dataclass(frozen=True)
class Observation:
    identity: tuple[int, int] | None
    status: str
    changes: dict
    when: float


class ScoreWatch:
    """Called serially on one worker. Rebaseline on every window or player gap."""

    def __init__(self, games, root, *, monitor=foreground, client=LiveClient, clock=time.monotonic):
        profile = games["league"]
        self.events = set(profile["events"]).intersection(STATS.values())
        if not profile["enabled"] or not self.events:
            raise ValueError(
                "Enable League and select Elimination, Assist or Failure in Game events."
            )
        if not root:
            raise ValueError("Enable League scores before starting automatic OBS saves.")
        self.focus = Focus(games)
        self.root, self.monitor, self.client, self.clock = root, monitor, client, clock
        self.reader = None

    def poll(self):
        target = self.monitor()
        now = self.clock()
        if self.focus.update(target) != "league":
            self.reader = None
            return Observation(None, "Waiting for League match", {}, now)
        if self.reader is None:
            self.reader = LeagueEvents(
                self.client(self.root), None, self.events, lambda _: None, self.clock
            )
        changes = self.reader.changes()
        if not self.reader.connected:
            return Observation(None, "Waiting for local League scores", {}, now)
        return Observation((target.handle, target.pid), "Watching League scores", changes, now)


class ReplayQueue:
    """One bounded burst per focused match. Measure post-roll on a monotonic clock."""

    def __init__(self, delay):
        if type(delay) is not int or not 0 <= delay <= 10:
            raise ValueError("Use 0 to 10 seconds after a play.")
        self.delay = delay
        self.reset()

    def reset(self):
        self.counts = Counter()
        self.identity = None
        self.first = self.due = None

    def observe(self, sample, active, now):
        if not sample.identity or sample.identity != active or not 0 <= now - sample.when < 2:
            self.reset()
            return
        if self.identity != active:
            self.reset()
            self.identity = active
        if sample.changes:
            if not self.counts:
                self.first = sample.when
            self.counts.update(sample.changes)
            # A fight may extend the save, but continuous activity cannot postpone it forever.
            self.due = min(self.first + self.delay + 4, sample.when + self.delay)

    def label(self):
        return "Score · " + " + ".join(
            f"{label} ×{num}" if num > 1 else label for label, num in self.counts.items()
        )

    def dispatch(self, active, now, save):
        if not self.counts:
            return
        if active != self.identity or now > self.due + 3:
            self.reset()
            return
        if now >= self.due and save((self.label(), now - self.first)):
            self.reset()
            return True
