import pytest
from fastapi.testclient import TestClient

from app.auth.dependencies import MODULE_ROLES, can_access
from app.main import app
from app.models import User
from app.models.user import OWNER_EMAIL


@pytest.mark.parametrize(
    "role,expected",
    [
        ("admin", set(MODULE_ROLES)),
        ("employee", {"procurement", "gantt"}),
        ("gantt_viewer", {"gantt"}),
        ("project_manager", {"gantt"}),
        ("accountant", {"measurements", "installation"}),
        ("superadmin", set()),
    ],
)
def test_modules(role, expected, monkeypatch):
    user = User(email="other@example.com", role=role, is_active=True)
    for flag in ("GANTT_PUBLISHED", "INSTALLATION_PUBLISHED"):
        monkeypatch.delenv(flag, raising=False)
    unpublished = {"installation"} if role == "accountant" else set()
    assert {m for m in MODULE_ROLES if can_access(user, m)} == expected - {"gantt"} - unpublished
    monkeypatch.setenv("GANTT_PUBLISHED", "1")
    assert {m for m in MODULE_ROLES if can_access(user, m)} == expected - unpublished
    monkeypatch.setenv("INSTALLATION_PUBLISHED", "1")
    assert {m for m in MODULE_ROLES if can_access(user, m)} == expected


def client_for(session):
    client = TestClient(app)
    client.cookies.set("session_id", str(session.id))
    client.headers["X-CSRF-Token"] = session.csrf_token
    return client


def test_owner_protected(make_user, make_session):
    creator = make_user(email=OWNER_EMAIL, role="admin")
    admin = client_for(make_session(make_user(role="admin")))
    owner = client_for(make_session(creator))
    assert owner.get("/auth/me").json()["role"] == "superadmin"
    assert all(can_access(creator, module) for module in MODULE_ROLES)
    for client in (admin, owner):
        for patch in ({"role": "employee"}, {"is_active": False}):
            assert client.patch(f"/users/{creator.id}", json=patch).status_code == 403
        payload = {"email": "other@example.com", "role": "superadmin"}
        assert client.post("/users", json=payload).status_code == 422
        payload = {"email": OWNER_EMAIL.upper(), "role": "admin"}
        assert client.post("/users", json=payload).status_code == 403


@pytest.mark.parametrize("role", ["project_manager", "accountant", "gantt_viewer"])
def test_other_departments_cannot_open_procurement(role, make_user, make_session):
    client = client_for(make_session(make_user(role=role)))
    for url in (
        "/projects",
        "/categories",
        "/prices/matrix",
        "/materials",
        "/suppliers",
        "/users",
        "/project-templates",
        "/prices",
    ):
        assert client.get(url).status_code == 403
    assert client.post("/categories", json={}).status_code == 403


@pytest.fixture
def all_modules():
    # Keep Starlette State intact across tests, including on newer pytest versions.
    previous = app.state.enabled_modules[:]
    app.state.enabled_modules[:] = MODULE_ROLES
    try:
        yield
    finally:
        app.state.enabled_modules[:] = previous


def test_admin_sees_installation_before_accountant(
    make_user, make_session, monkeypatch, all_modules
):
    monkeypatch.delenv("INSTALLATION_PUBLISHED", raising=False)
    monkeypatch.delenv("GANTT_PUBLISHED", raising=False)
    client = client_for(make_session(make_user(role="accountant")))
    assert client.get("/auth/me").json()["modules"] == ["measurements"]
    admin = client_for(make_session(make_user(role="admin", email="admin@example.com")))
    assert admin.get("/auth/me").json()["modules"] == [
        "procurement",
        "users",
        "measurements",
        "installation",
        "pm",
    ]
    monkeypatch.setenv("INSTALLATION_PUBLISHED", "1")
    assert client.get("/auth/me").json()["modules"] == ["measurements", "installation"]


def test_admin_installation_api_without_publication(monkeypatch, make_user, make_session):
    from fastapi import FastAPI

    from app.installation.router import router

    monkeypatch.setenv("INSTALLATION_PUBLISHED", "0")
    api = FastAPI()
    api.include_router(router)
    api.dependency_overrides.update(app.dependency_overrides)
    for role in ("admin", "accountant", "employee", "project_manager"):
        user = make_user(role=role, email=f"{role}@example.com")
        session = make_session(user)
        with TestClient(api) as client:
            client.cookies.set("session_id", str(session.id))
            client.headers["X-CSRF-Token"] = session.csrf_token
            report = client.get("/installation/report?include_history=true")
            if role == "admin":
                assert report.status_code == 200
                assert report.json()["can_manage"] is False
                assert report.json()["trash"] == []
            else:
                assert report.status_code == 403
            for action in ("trash", "restore"):
                assert (
                    client.post(
                        f"/installation/projects/id:123/{action}",
                        json={"version": 1, "confirmed": True},
                    ).status_code
                    == 403
                )
    assert not can_access(
        User(email="inactive@example.com", role="admin", is_active=False), "installation"
    )
