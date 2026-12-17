"""Record only metadata. Each run has its own session directory and SQLite key."""

import sqlite3
from pathlib import Path
from uuid import uuid4

DDL = """
CREATE TABLE IF NOT EXISTS sessions(
  id TEXT PRIMARY KEY, source TEXT NOT NULL, started_utc TEXT DEFAULT CURRENT_TIMESTAMP,
  ended_utc TEXT, status TEXT NOT NULL DEFAULT 'running'
);
CREATE TABLE IF NOT EXISTS scores(
  session_id TEXT REFERENCES sessions(id), time REAL, label TEXT, vision REAL, audio REAL,
  hud REAL, fused REAL, PRIMARY KEY(session_id, time)
);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY, session_id TEXT REFERENCES sessions(id), time REAL, label TEXT,
  score REAL, start REAL, end REAL, path TEXT
);
CREATE TABLE IF NOT EXISTS exports(
  id INTEGER PRIMARY KEY, project TEXT, path TEXT NOT NULL, created_utc TEXT DEFAULT CURRENT_TIMESTAMP
);
"""


class Store:
    def __init__(self, directory):
        self.root = Path(directory).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.root / "clips.sqlite3", timeout=10)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(DDL)
        self.session = None

    def start(self, source):
        self.session = uuid4().hex
        self.folder = self.root / "sessions" / self.session
        self.folder.mkdir(parents=True)
        self.db.execute("INSERT INTO sessions(id,source) VALUES(?,?)", (self.session, str(source)))
        self.db.commit()

    def score(self, sample, label, decision):
        self.db.execute(
            "INSERT INTO scores VALUES(?,?,?,?,?,?,?)",
            (
                self.session,
                sample.time,
                label,
                sample.vision,
                sample.audio,
                sample.hud,
                decision.score,
            ),
        )

    def event(self, time, label, score):
        cursor = self.db.execute(
            "INSERT INTO events(session_id,time,label,score) VALUES(?,?,?,?)",
            (self.session, time, label, score),
        )
        self.db.commit()
        return cursor.lastrowid

    def attach(self, key, start, end, path):
        self.db.execute(
            "UPDATE events SET start=?,end=?,path=? WHERE id=? AND session_id=?",
            (start, end, str(path), key, self.session),
        )

    def exported(self, project, path):
        self.db.execute(
            "INSERT INTO exports(project,path) VALUES(?,?)", (project, str(Path(path).resolve()))
        )
        self.db.commit()

    def __enter__(self):
        return self

    def __exit__(self, kind, exc, tb):
        try:
            if self.session:
                self.db.execute(
                    "UPDATE sessions SET ended_utc=CURRENT_TIMESTAMP,status=? WHERE id=?",
                    ("failed" if kind else "finished", self.session),
                )
            self.db.commit()
        finally:
            self.db.close()
