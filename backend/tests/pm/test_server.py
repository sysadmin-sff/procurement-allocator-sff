"""ADR-0091. No Postgres required. Run pytest --confcutdir=tests/pm tests/pm."""

import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.models import User
from app.models.user import OWNER_EMAIL
from app.pm import router as pm_router
from app.pm import store
from app.pm.sync import sync_once

from .test_pilot import task


def data(*ids):
    return {"channels": {}, "rows": [task(i) for i in ids], "missing": 0}


def test_notes_survive_refresh_and_old_snapshots_are_pruned(tmp_path):
    path = tmp_path / "pm.db"
    with store.connect(path) as db:
        store.save(db, 100, 200, data(1, 2))
        assert store.add_note(db, 1, "Check", "Owner")
        assert not store.add_note(db, 9, "Missing")
        for end in (201, 202, 203):
            store.save(db, 100, end, data(1))
        view = store.latest(db)
        assert view["snapshot"] == 203
        assert view["notes"][1] == [
            dict(note="Check", created=view["notes"][1][0]["created"], author="Owner")
        ]
        assert 2 not in view["notes"]
        stops = [r[0] for r in db.execute("SELECT DISTINCT stop FROM pm_task ORDER BY stop")]
        assert stops == [201, 202, 203]


def test_failed_sync_keeps_previous_snapshot(tmp_path):
    path = tmp_path / "pm.db"
    now = 1_766_500_000
    assert sync_once(now, path, lambda start, stop: data(1))
    assert not sync_once(now + 900, path, lambda start, stop: 1 / 0)
    with store.connect(path) as db:
        view = store.latest(db)
    assert view["snapshot"] == now and view["sync"]["ok"] is False


def test_pilot_review_table_is_carried_over(tmp_path):
    path = tmp_path / "pm.db"
    raw = sqlite3.connect(path)
    raw.executescript(
        "CREATE TABLE pm_review(seq INTEGER PRIMARY KEY, stop INTEGER, task INTEGER,"
        " note TEXT NOT NULL, created TEXT);"
        "INSERT INTO pm_review VALUES (1, 200, 1, 'Old', '2026-12-23 10:00:00');"
    )
    raw.close()
    with store.connect(path) as db:
        store.save(db, 100, 300, data(1))
        assert store.latest(db)["notes"][1][0]["note"] == "Old"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB", tmp_path / "pm.db")
    app = FastAPI()
    app.include_router(pm_router.router)
    user = {"value": None}
    app.dependency_overrides[get_current_user] = lambda: user["value"]
    with TestClient(app) as c:
        yield c, user


@pytest.mark.parametrize("role", ["project_manager", "employee", "accountant", "gantt_viewer"])
def test_other_roles_cannot_open_panel(client, role):
    c, user = client
    user["value"] = User(email="someone@screen-factory-florida.com", role=role, is_active=True)
    assert c.get("/pm").status_code == 403
    assert c.get("/pm/observer").status_code == 403
    assert c.get("/pm/analysis").status_code == 403
    assert c.post("/pm/analysis", json={"latest": 0}).status_code == 403
    assert (
        c.post(
            "/pm/verdict", json={"kind": "move", "action": "accept", "ref": "1", "proof": "test"}
        ).status_code
        == 403
    )
    assert c.post("/pm/tasks/1/notes", json={"snapshot": 1, "note": "x"}).status_code == 403


def test_admin_uses_panel_but_not_observer_or_analysis(client, monkeypatch):
    c, user = client
    user["value"] = User(email="a@example.com", name="Admin", role="admin", is_active=True)
    calls = []
    monkeypatch.setattr(pm_router.analysis_runs, "process", calls.append)
    with store.connect(store.DB) as db:
        store.save(db, 100, 200, data(1))
    assert c.get("/pm").status_code == 200
    r = c.post("/pm/tasks/1/notes", json={"snapshot": 200, "note": "Ask"})
    assert r.json()["notes"]["1"][0]["author"] == "Admin"
    verdict = {
        "kind": "deal",
        "pm": "Jackie",
        "due": "1969-12-31",
        "ref": "example",
        "proof": "CRM",
        "action": "accept",
    }
    assert c.post("/pm/verdict", json=verdict).status_code == 200
    assert c.get("/pm/observer").status_code == 403
    assert c.get("/pm/analysis").status_code == 403
    assert c.post("/pm/analysis", json={"latest": 0}).status_code == 403
    assert calls == []
    user["value"] = User(email="a@example.com", role="admin", is_active=False)
    assert c.get("/pm").status_code == 403


def test_owner_manual_analysis(client, monkeypatch):
    c, user = client
    user["value"] = User(email=OWNER_EMAIL, role="admin", is_active=True)
    calls = []
    monkeypatch.setattr(pm_router.analysis_runs, "process", calls.append)
    assert c.get("/pm/analysis").json() == {"runs": []}
    assert c.post("/pm/analysis", json={"latest": 0}).status_code == 202
    assert c.post("/pm/analysis", json={"latest": 1}).status_code == 409
    assert calls == [1]
    assert c.get("/pm/analysis?run=1").headers["cache-control"] == "no-store"


def test_owner_reads_and_annotates(client):
    c, user = client
    user["value"] = User(email=OWNER_EMAIL, name="Owner", role="admin", is_active=True)
    assert c.get("/pm").status_code == 503
    assert c.get("/pm/observer").json()["dates"] == []
    assert c.get("/pm/observer").headers["cache-control"] == "no-store"
    with store.connect(store.DB) as db:
        store.save(db, 100, 200, data(1))
    assert c.get("/pm?since=2026-12-01").status_code == 422
    assert (
        c.post(
            "/pm/verdict",
            json={
                "kind": "deal",
                "pm": "Jackie",
                "due": "1969-12-31",
                "ref": "example",
                "proof": "CRM",
                "action": "accept",
            },
        ).json()["panels"]["day"]["team"]["kpi"]["score"]
        == 10
    )
    assert c.get("/pm").headers["cache-control"] == "no-store"
    r = c.post("/pm/tasks/1/notes", json={"snapshot": 200, "note": "  Ask  "})
    assert r.json()["notes"]["1"][0] == dict(
        note="Ask", author="Owner", created=r.json()["notes"]["1"][0]["created"]
    )
    assert c.post("/pm/tasks/1/notes", json={"snapshot": 200, "note": "   "}).status_code == 422
    assert c.post("/pm/tasks/5/notes", json={"snapshot": 200, "note": "x"}).status_code == 409
