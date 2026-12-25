"""Record only metadata. Each run has its own session directory and SQLite key."""

import sqlite3
from pathlib import Path
from uuid import uuid4

from ..media import local_path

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
CREATE INDEX IF NOT EXISTS events_session ON events(session_id,time);
CREATE INDEX IF NOT EXISTS exports_project ON exports(project);
CREATE TABLE IF NOT EXISTS archived(session_id TEXT PRIMARY KEY REFERENCES sessions(id));
"""


class Store:
    def __init__(self, directory):
        self.root = local_path(local_path(directory).resolve())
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

    def history(self, limit=50):
        if not 1 <= limit <= 1000:
            raise ValueError("Use a history limit between 1 and 1000")
        rows = self.db.execute(
            """SELECT id, started_utc, status, source,
               (SELECT COUNT(*) FROM events WHERE session_id=s.id AND path IS NOT NULL) AS events,
               (SELECT path FROM exports WHERE project=s.id ORDER BY id DESC LIMIT 1) AS latest
               FROM sessions AS s ORDER BY started_utc DESC, rowid DESC LIMIT ?""",
            (limit,),
        )
        result = []
        for sid, started, status, source, count, latest in rows:
            edl = self.root / "sessions" / sid / "highlights.edl.json"
            result.append(
                dict(
                    session=sid,
                    started_utc=started,
                    status=status,
                    source=source,
                    events=count,
                    latest=latest,
                    edl=str(edl) if edl.is_file() else None,
                )
            )
        return result

    def details(self, session):
        def query(sql):
            cursor = self.db.execute(sql, (session,))
            keys = [column[0] for column in cursor.description]
            return [dict(zip(keys, row, strict=True)) for row in cursor]

        data = query("SELECT * FROM sessions WHERE id=?")
        if not data:
            raise ValueError("Unknown session")
        return data[0] | {
            "events": query(
                "SELECT time,label,score,start,end,path FROM events WHERE session_id=? ORDER BY time,id"
            ),
            "exports": query("SELECT created_utc,path FROM exports WHERE project=? ORDER BY id"),
        }

    def library(self, archived=False):
        rows = self.db.execute(
            """
          SELECT s.id, s.started_utc, s.source, e.label, e.path, e.start, e.end, e.id, e.time,
                 (SELECT path FROM exports WHERE project=s.id ORDER BY id DESC LIMIT 1)
          FROM events e JOIN sessions s ON e.session_id=s.id
          LEFT JOIN archived a ON a.session_id=s.id
          WHERE s.status='finished' AND e.path IS NOT NULL AND (a.session_id IS NOT NULL)=?
          ORDER BY s.started_utc DESC, e.id DESC""",
            (int(archived),),
        )
        entries = (
            dict(
                session=sid,
                started=date,
                source=source,
                label=label,
                path=path,
                duration=end - start,
                event=event,
                moment=round(moment - start, 8)
                if Path(path).parent == self.root / "sessions" / sid
                else moment,
                latest=latest,
                offset=0 if Path(path).parent == self.root / "sessions" / sid else start,
                edl=self.root / "sessions" / sid / "highlights.edl.json",
            )
            for sid, date, source, label, path, start, end, event, moment, latest in rows
        )

        # Several live triggers can share one replay. Imported cuts from
        # the same long recording are still individually addressable.
        unique = {}
        for entry in entries:
            key = (entry["session"], entry["path"])
            if Path(entry["path"]).parent != self.root / "sessions" / entry["session"]:
                key = entry["event"]
            if key in unique:
                prior = unique[key]
                prior["label"] = " + ".join(
                    dict.fromkeys([entry["label"], *prior["label"].split(" + ")])
                )[:200]
                prior["event"] = entry["event"]
            else:
                unique[key] = entry
        return list(unique.values())

    def archive(self, session_ids, archive=True):
        sql = (
            "INSERT OR IGNORE INTO archived VALUES(?)"
            if archive
            else "DELETE FROM archived WHERE session_id=?"
        )
        with self.db:
            self.db.executemany(sql, ((sid,) for sid in session_ids))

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

    def import_clips(self, clips):
        """Already-complete offline cuts can share one transaction. Live marks cannot."""
        with self.db:
            self.db.executemany(
                "INSERT INTO events(session_id,time,label,score,start,end,path) VALUES(?,?,?,?,?,?,?)",
                (
                    (
                        self.session,
                        c["moment"],
                        c["label"],
                        c.get("score"),
                        c["start"],
                        c["end"],
                        c["source"],
                    )
                    for c in clips
                ),
            )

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
                status = "failed" if kind else "finished"
                if isinstance(exc, (InterruptedError, KeyboardInterrupt)):
                    status = "cancelled"
                self.db.execute(
                    "UPDATE sessions SET ended_utc=CURRENT_TIMESTAMP,status=? WHERE id=?",
                    (status, self.session),
                )
            self.db.commit()
        finally:
            self.db.close()
