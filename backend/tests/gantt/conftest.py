import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, insert, select

from app.auth.constants import SESSION_IDLE_TTL
from app.auth.cookies import CSRF_HEADER, SESSION_COOKIE
from app.core.database import SessionLocal, get_db
from app.gantt.models import (
    GanttCrew,
    GanttCrewBinding,
    GanttDeal,
    GanttHistory,
    GanttHistoryCursor,
    GanttSection,
    GanttSettingsRow,
    GanttStatusGroup,
    GanttStatusGroupMember,
    GanttStatusValue,
    GanttSyncLog,
    GanttSyncState,
    GanttWork,
)
from app.models import User, UserSession
from tests.gantt.helpers import load_app


def reset_gantt_data() -> None:
    """Removes everything sync writes; keeps the migration seeds (sections,
    plan rows, status groups, settings)."""
    with SessionLocal() as session:
        for statement in (
            delete(GanttHistory),
            delete(GanttHistoryCursor),
            delete(GanttWork),
            delete(GanttDeal),
            delete(GanttCrewBinding),
            delete(GanttCrew).where(GanttCrew.kind != "plan"),
            delete(GanttStatusValue),
            delete(GanttSyncState),
            delete(GanttSyncLog),
        ):
            session.execute(statement)
        session.commit()


@pytest.fixture
def gantt_clean():
    reset_gantt_data()
    yield
    reset_gantt_data()


@pytest.fixture
def db(gantt_clean):
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


# --- API fixtures -----------------------------------------------------------


@pytest.fixture(scope="session")
def gantt_app():
    return load_app(enabled=True)


@pytest.fixture
def api_db(gantt_clean):
    session = SessionLocal()
    user_ids: list = []
    try:
        yield session, user_ids
    finally:
        session.rollback()
        if user_ids:
            session.query(UserSession).filter(UserSession.user_id.in_(user_ids)).delete(
                synchronize_session=False
            )
            session.query(User).filter(User.id.in_(user_ids)).delete(synchronize_session=False)
        session.commit()
        session.close()


@pytest.fixture
def login(api_db, gantt_app, monkeypatch):
    """login(role) -> TestClient authenticated as a new user of that role."""
    monkeypatch.setenv("GANTT_PUBLISHED", "1")
    session, user_ids = api_db

    def _override_get_db():
        yield session

    gantt_app.dependency_overrides[get_db] = _override_get_db

    def _login(role="project_manager", is_active=True) -> TestClient:
        user = User(
            email=f"{uuid.uuid4()}@screen-factory-florida.com", role=role, is_active=is_active
        )
        session.add(user)
        session.flush()
        user_ids.append(user.id)
        now = datetime.now(timezone.utc)
        user_session = UserSession(
            id=uuid.uuid4(),
            user_id=user.id,
            csrf_token="test-csrf-token",
            created_at=now,
            expires_at=now + SESSION_IDLE_TTL,
            last_seen_at=now - timedelta(minutes=1),
        )
        session.add(user_session)
        session.flush()
        client = TestClient(gantt_app)
        client.cookies.set(SESSION_COOKIE, str(user_session.id))
        client.headers[CSRF_HEADER] = "test-csrf-token"
        return client

    yield _login
    gantt_app.dependency_overrides.pop(get_db, None)


# --- Settings tests change the migration seeds: put them back -------------

SEED_TABLES = (
    GanttSection,
    GanttCrew,
    GanttStatusGroup,
    GanttStatusGroupMember,
    GanttSettingsRow,
)


@pytest.fixture
def restore_seeds():
    """Snapshots sections, plan crews, status groups, members and settings,
    and writes them back after the test (settings endpoints commit)."""
    with SessionLocal() as session:
        snapshot = {
            model: [dict(row) for row in session.execute(select(model.__table__)).mappings()]
            for model in SEED_TABLES
        }
    yield
    reset_gantt_data()
    with SessionLocal() as session:
        for model in reversed(SEED_TABLES):
            session.execute(delete(model))
        for model in SEED_TABLES:
            if snapshot[model]:
                session.execute(insert(model.__table__), snapshot[model])
        session.commit()
