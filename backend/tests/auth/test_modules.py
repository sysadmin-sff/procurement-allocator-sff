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
        ("employee", {"procurement"}),
        ("project_manager", {"gantt"}),
        ("accountant", {"measurements", "installation"}),
        ("superadmin", set()),
    ],
)
def test_modules(role, expected, monkeypatch):
    user = User(email="other@example.com", role=role, is_active=True)
    for flag in ("GANTT_PUBLISHED", "INSTALLATION_PUBLISHED"):
        monkeypatch.delenv(flag, raising=False)
    assert {m for m in MODULE_ROLES if can_access(user, m)} == expected - {"gantt", "installation"}
    monkeypatch.setenv("GANTT_PUBLISHED", "1")
    assert {m for m in MODULE_ROLES if can_access(user, m)} == expected - {"installation"}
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


@pytest.mark.parametrize("role", ["project_manager", "accountant"])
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


def test_accountant_modules_and_hidden_admin(make_user, make_session, monkeypatch, all_modules):
    monkeypatch.delenv("INSTALLATION_PUBLISHED", raising=False)
    monkeypatch.delenv("GANTT_PUBLISHED", raising=False)
    client = client_for(make_session(make_user(role="accountant")))
    assert client.get("/auth/me").json()["modules"] == ["measurements"]
    admin = client_for(make_session(make_user(role="admin", email="admin@example.com")))
    assert admin.get("/auth/me").json()["modules"] == ["procurement", "users", "measurements"]
    monkeypatch.setenv("INSTALLATION_PUBLISHED", "1")
    assert client.get("/auth/me").json()["modules"] == ["measurements", "installation"]
