import json
import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .overview import overview
from .report import interval, report, stamp

HOME = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "SFF-PM"
# On the server PM_DB_PATH points at the pm_data volume (ADR-0091).
DB = Path(os.environ.get("PM_DB_PATH") or HOME / "pilot.db")
KEEP = 3


@contextmanager
def connect(path=DB):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    if not path.exists():
        # backend (app:app) and pm-worker (1000:app) share the file through the group.
        path.touch()
        os.chmod(path, 0o664)
    db = sqlite3.connect(path, timeout=30)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS pm_snapshot(
            stop INTEGER PRIMARY KEY, start INTEGER NOT NULL, channels TEXT NOT NULL,
            missing INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS pm_task(
            stop INTEGER REFERENCES pm_snapshot(stop) ON DELETE CASCADE, id INTEGER,
            payload TEXT NOT NULL, PRIMARY KEY(stop,id));
        CREATE TABLE IF NOT EXISTS pm_note(
            seq INTEGER PRIMARY KEY, task INTEGER NOT NULL, note TEXT NOT NULL,
            author TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS pm_verdict(
            seq INTEGER PRIMARY KEY, kind TEXT NOT NULL, ref TEXT NOT NULL,
            pm TEXT NOT NULL, due TEXT NOT NULL, action TEXT NOT NULL,
            proof TEXT NOT NULL, author TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS pm_observation(
            day TEXT PRIMARY KEY, at INTEGER NOT NULL, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS pm_ai_review(
            day TEXT REFERENCES pm_observation(day) ON DELETE CASCADE,
            lead INTEGER NOT NULL, at INTEGER NOT NULL, payload TEXT NOT NULL,
            PRIMARY KEY(day,lead));
        CREATE TABLE IF NOT EXISTS pm_observer_attempt(
            id INTEGER PRIMARY KEY CHECK(id=1), at INTEGER NOT NULL, ok INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS pm_ai_run(
            id INTEGER PRIMARY KEY AUTOINCREMENT, started INTEGER NOT NULL,
            touched INTEGER NOT NULL, state TEXT NOT NULL, total INTEGER, departed TEXT);
        CREATE TABLE IF NOT EXISTS pm_ai_item(
            run INTEGER REFERENCES pm_ai_run(id) ON DELETE CASCADE, lead INTEGER,
            card TEXT NOT NULL, result TEXT, status TEXT NOT NULL, previous TEXT,
            PRIMARY KEY(run,lead));
        CREATE TABLE IF NOT EXISTS pm_sync(
            id INTEGER PRIMARY KEY CHECK (id = 1), attempt INTEGER NOT NULL,
            ok INTEGER NOT NULL);
        """)
        # Pilot notes were bound to one snapshot; keep them per task instead.
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='pm_review'").fetchone():
            with db:
                db.execute(
                    "INSERT OR IGNORE INTO pm_note(seq,task,note,created) "
                    "SELECT seq,task,note,created FROM pm_review"
                )
                db.execute("DROP TABLE pm_review")
        with db:
            yield db
    finally:
        db.close()


def save(db, start, end, data):
    if not data["rows"] or start >= end:
        raise ValueError("Empty or invalid snapshot")
    if db.execute("SELECT 1 FROM pm_snapshot WHERE stop=?", (end,)).fetchone():
        return False
    db.execute(
        "INSERT INTO pm_snapshot VALUES (?,?,?,?)",
        (end, start, json.dumps(data["channels"]), data["missing"]),
    )
    db.executemany(
        "INSERT INTO pm_task VALUES (?,?,?)",
        [(end, t["id"], json.dumps(t, ensure_ascii=False)) for t in data["rows"]],
    )
    keep = "(SELECT stop FROM pm_snapshot ORDER BY stop DESC LIMIT ?)"
    # Explicit task delete: pilot databases were created without ON DELETE CASCADE.
    db.execute(f"DELETE FROM pm_task WHERE stop NOT IN {keep}", (KEEP,))
    db.execute(f"DELETE FROM pm_snapshot WHERE stop NOT IN {keep}", (KEEP,))
    return True


def mark(db, ok, at=None):
    db.execute(
        "INSERT INTO pm_sync VALUES (1,?,?) ON CONFLICT(id) DO UPDATE "
        "SET attempt=excluded.attempt, ok=excluded.ok",
        (int(at or time.time()), int(ok)),
    )


def add_note(db, task, note, author=None):
    """Notes belong to the task across snapshots. False if the live snapshot lacks it."""
    if not db.execute(
        "SELECT 1 FROM pm_task WHERE id=? AND stop=(SELECT max(stop) FROM pm_snapshot)",
        (task,),
    ).fetchone():
        return False
    db.execute(
        "INSERT INTO pm_note(task,note,author,created) VALUES(?,?,?,?)",
        (task, note, author, datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")),
    )
    return True


def latest(db, include_notes=True, since=None, until=None):
    if not db.in_transaction:
        db.execute("BEGIN")
    head = db.execute(
        "SELECT start,stop,channels,missing FROM pm_snapshot ORDER BY stop DESC LIMIT 1"
    ).fetchone()
    if not head:
        raise LookupError("Run the PM import first")
    start, end, channels, missing = head
    rows = [
        json.loads(r[0]) for r in db.execute("SELECT payload FROM pm_task WHERE stop=?", (end,))
    ]
    a, b, period = interval(start, end, since, until)
    moves = {}
    cases = {}
    journal = []
    fields = "seq kind ref pm due action proof author created".split()
    for row in db.execute("SELECT * FROM pm_verdict ORDER BY seq DESC"):
        item = dict(zip(fields, row, strict=True))
        if item["kind"] == "move":
            moves.setdefault(item["ref"], item)
        else:
            cases.setdefault((item["kind"], item["ref"]), item)
        if period["since"] <= item["due"] <= period["until"]:
            journal.append(item)
    selected = [v for v in cases.values() if period["since"] <= v["due"] <= period["until"]]
    view = report(
        a,
        b,
        rows,
        json.loads(channels),
        missing,
        narrowed=(a, b) != (start, end),
        decisions=moves,
        cases=selected,
    )
    view.update(
        period=period,
        cases=selected if include_notes else [],
        journal=journal if include_notes else [],
    )
    if not include_notes:
        for task in view["rows"].values():
            task["decision"] = None
    view.update(snapshot=end, notes={})
    view["synced"] = stamp(end)
    if include_notes:
        overview(db, view, rows, moves, list(cases.values()), b)
    sync = db.execute("SELECT attempt, ok FROM pm_sync").fetchone()
    if sync:
        view["sync"] = dict(attempt=stamp(sync[0]), ok=bool(sync[1]))
    if include_notes:
        for task, note, author, created in db.execute(
            "SELECT task,note,author,created FROM pm_note ORDER BY seq DESC"
        ):
            if task in view["rows"]:
                item = dict(note=note, created=created)
                if author:
                    item["author"] = author
                view["notes"].setdefault(task, []).append(item)
    return view
