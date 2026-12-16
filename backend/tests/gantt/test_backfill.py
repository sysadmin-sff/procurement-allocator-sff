"""python -m app.gantt.scripts.backfill: dry-run by default, --apply writes."""

import os
from datetime import date

import pytest
from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.gantt.models import GanttDeal
from app.gantt.scripts.backfill import main
from app.gantt.worker import LOCK_BUSY_EXIT, acquire_lock, make_engine, release_lock
from tests.gantt.fake_amo import FakeAmo
from tests.gantt.leads import make_lead
from tests.gantt.test_sync import SETTINGS


@pytest.fixture
def engine():
    engine = make_engine(os.environ["DATABASE_URL"])
    yield engine
    engine.dispose()


@pytest.fixture
def amo(gantt_clean):
    fake = FakeAmo()
    fake.add(make_lead(1, mount_plan=date(2026, 12, 1), mount_days=2))
    return fake


def deals() -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(GanttDeal))


def test_dry_run_prints_counters_and_writes_nothing(engine, amo, capsys):
    assert main([], settings=SETTINGS, engine=engine, client=amo.client()) == 0
    out = capsys.readouterr().out
    assert "mode: dry-run" in out
    assert "deals_stored: 1" in out
    assert "DRY-RUN" in out
    assert deals() == 0


def test_apply_writes(engine, amo, capsys):
    assert main(["--apply"], settings=SETTINGS, engine=engine, client=amo.client()) == 0
    assert "APPLIED" in capsys.readouterr().out
    assert deals() == 1


def test_lock_busy(engine, amo):
    held = acquire_lock(engine)
    try:
        assert main([], settings=SETTINGS, engine=engine, client=amo.client()) == LOCK_BUSY_EXIT
    finally:
        release_lock(held)
