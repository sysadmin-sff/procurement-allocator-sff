"""Protection of every /gantt route (ADR-0065 §9)."""

import json
import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from app.auth.cookies import SESSION_COOKIE
from app.gantt.access import require_gantt_view
from tests.gantt.helpers import gantt_routes, load_app, unguarded_routes

BACKEND_DIR = Path(__file__).resolve().parents[2]


def test_every_gantt_route_guarded(gantt_app):
    assert gantt_routes(gantt_app)
    assert unguarded_routes(gantt_app, require_gantt_view) == []


def test_access_project_manager_and_admin_200(login):
    for role in ("project_manager", "admin"):
        response = login(role).get("/gantt/access")
        assert response.status_code == 200
        assert response.json() == {"access": True}


def test_access_no_session_401(login, gantt_app):
    login()  # installs the db override
    client = TestClient(gantt_app)
    client.cookies.set(SESSION_COOKIE, "00000000-0000-0000-0000-000000000000")
    assert client.get("/gantt/access").status_code == 401
    assert TestClient(gantt_app).get("/gantt/timeline").status_code == 401


def test_flags_off_no_routes():
    app = load_app(enabled=False)
    assert gantt_routes(app) == []
    assert TestClient(app).get("/gantt/access").status_code == 404


def test_flags_off_modules_not_loaded():
    code = (
        "import json, os, sys; os.environ['GANTT_ENABLED']='false'; import app.main; "
        "print(json.dumps(sorted(m for m in sys.modules if m.startswith('app.gantt'))))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        env={**os.environ, "GANTT_ENABLED": "false"},
    )
    assert result.returncode == 0, result.stderr
    loaded = set(json.loads(result.stdout.strip().splitlines()[-1]))
    assert loaded <= {"app.gantt", "app.gantt.flags", "app.gantt.models"}


def test_hidden_gantt_blocks_admin_and_manager(login, monkeypatch):
    monkeypatch.delenv("GANTT_PUBLISHED", raising=False)
    for role in ("admin", "project_manager", "employee", "gantt_viewer"):
        client = login(role)
        for path in ("/gantt/access", "/gantt/timeline", "/gantt/settings"):
            assert client.get(path).status_code == 403
    monkeypatch.setenv("GANTT_PUBLISHED", "1")
    manager = login("project_manager")
    assert manager.get("/gantt/settings").status_code == 403
    assert manager.get("/gantt/status").status_code == 403
    assert manager.get("/gantt/problems").status_code == 200
    assert set(manager.get("/gantt/settings/crews").json()) == {"crews", "sections"}
    assert manager.put("/gantt/settings/crews/order", json=[]).status_code == 200
    assert manager.patch("/gantt/settings/general", json={"show_overlaps": True}).status_code == 403
    for resource in ("sections", "groups"):
        assert manager.post("/gantt/settings/" + resource, json={}).status_code == 403


def test_read_only_access(login):
    for role in ("employee", "gantt_viewer"):
        client = login(role)
        assert client.get("/gantt/access").status_code == 200
        assert client.get("/gantt/problems").status_code == 200
        assert client.get("/gantt/settings/crews").status_code == 403
        assert client.put("/gantt/settings/crews/order", json=[]).status_code == 403
        assert client.patch("/gantt/settings/crews/invalid", json={}).status_code == 403
