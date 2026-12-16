"""The gantt worker process (ADR-0065, as ADR-0051 §1, §4)."""

import os
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.core.database import SessionLocal
from app.gantt.config import GanttSettings
from app.gantt.models import GanttSyncLog, GanttSyncState
from app.gantt.worker import LOCK_BUSY_EXIT, Worker, acquire_lock, make_engine, release_lock
from tests.gantt.fake_amo import BASE_URL, TOKEN, FakeAmo
from tests.gantt.leads import all_custom_fields

# 2026-12-14 12:00 UTC is 07:00 in New York: after 03:45, so reconcile is due.
NOW = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
SETTINGS = GanttSettings(
    _env_file=None, sync_enabled=True, amo_access_token=TOKEN, amo_base_url=BASE_URL
)


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def engine():
    engine = make_engine(os.environ["DATABASE_URL"])
    yield engine
    engine.dispose()


@pytest.fixture
def amo(gantt_clean):
    fake = FakeAmo()
    fake.custom_fields = all_custom_fields()
    return fake


def make_worker(engine, amo, clock, load_settings=None):
    return Worker(
        engine,
        load_settings=load_settings or (lambda: SETTINGS),
        make_client=lambda settings: amo.client(),
        now=clock,
        sleep=lambda seconds: None,
    )


def stream(name):
    with SessionLocal() as db:
        return db.get(GanttSyncState, name)


def tick(worker):
    with SessionLocal() as session:
        worker.tick(session)


def test_second_worker_exits_on_lock(engine, amo):
    held = acquire_lock(engine)
    try:
        assert make_worker(engine, amo, Clock(NOW)).run() == LOCK_BUSY_EXIT
    finally:
        release_lock(held)


def test_tick_polls_and_heartbeats(engine, amo):
    tick(make_worker(engine, amo, Clock(NOW)))
    assert stream("worker").last_status == "ok"
    assert stream("worker").heartbeat_at == NOW
    assert stream("poll").last_status == "ok"
    assert stream("reference").last_status == "ok"


def test_reference_hourly_and_reconcile_daily(engine, amo):
    clock = Clock(NOW)
    worker = make_worker(engine, amo, clock)
    tick(worker)
    assert len(amo.calls_to("/leads/custom_fields")) == 1
    assert stream("reconcile").last_attempt_at == NOW
    clock.now = NOW + timedelta(minutes=10)
    tick(worker)
    assert len(amo.calls_to("/leads/custom_fields")) == 1
    assert stream("reconcile").last_attempt_at == NOW
    clock.now = NOW + timedelta(hours=1, minutes=1)
    tick(worker)
    assert len(amo.calls_to("/leads/custom_fields")) == 2
    clock.now = NOW + timedelta(days=1)
    tick(worker)
    assert stream("reconcile").last_attempt_at == NOW + timedelta(days=1)


def test_reconcile_prunes_old_log(engine, amo):
    with SessionLocal() as db:
        db.add(
            GanttSyncLog(
                started_at=NOW - timedelta(days=31), source="poll", result="ok", duration_ms=1
            )
        )
        db.commit()
    tick(make_worker(engine, amo, Clock(NOW)))
    with SessionLocal() as db:
        assert all(log.started_at > NOW - timedelta(days=30) for log in db.query(GanttSyncLog))


def test_sync_disabled_only_heartbeat(engine, amo):
    disabled = GanttSettings(_env_file=None)
    tick(make_worker(engine, amo, Clock(NOW), load_settings=lambda: disabled))
    assert stream("worker").last_status == "ok"
    assert stream("poll") is None
    assert amo.requests == []


def test_config_error_keeps_heartbeat(engine, amo):
    broken = GanttSettings(_env_file=None, sync_enabled=True)
    tick(make_worker(engine, amo, Clock(NOW), load_settings=lambda: broken))
    assert stream("worker").last_status == "config_error"
    assert amo.requests == []


def test_auth_failed_pauses(engine, amo):
    amo.fail_when = lambda r: httpx.Response(401)
    clock = Clock(NOW)
    worker = make_worker(engine, amo, clock)
    tick(worker)
    assert stream("worker").last_status == "auth_failed"
    calls = len(amo.requests)
    clock.now = NOW + timedelta(minutes=10)
    tick(worker)
    assert len(amo.requests) == calls
    assert stream("worker").last_status == "auth_failed"
    clock.now = NOW + timedelta(hours=1, minutes=1)
    amo.fail_when = None
    tick(worker)
    assert stream("worker").last_status == "ok"
