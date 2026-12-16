"""Polling, reference, reconcile and backfill against a fake amo (design §5.2)."""

from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import func, select

from app.amo.client import AmoAuthError
from app.core.database import SessionLocal
from app.gantt.config import GanttSettings
from app.gantt.models import GanttCrewBinding, GanttDeal, GanttSyncLog, GanttSyncState, GanttWork
from app.gantt.sync import (
    SyncContext,
    run_backfill,
    run_poll_cycle,
    run_reconcile,
    run_reference_cycle,
)
from tests.gantt.fake_amo import BASE_URL, TOKEN, FakeAmo
from tests.gantt.leads import FIELDS, all_custom_fields, make_lead

NOW = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
RECENT = int(NOW.timestamp()) - 60
SETTINGS = GanttSettings(
    _env_file=None, sync_enabled=True, amo_access_token=TOKEN, amo_base_url=BASE_URL
)


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def amo():
    return FakeAmo()


@pytest.fixture
def ctx(gantt_clean, amo):
    clock = Clock(NOW)
    with SessionLocal() as db:
        yield SyncContext(db=db, client=amo.client(), settings=SETTINGS, now=clock)


def lead_with_work(lead_id, updated_at=RECENT, **extra):
    return make_lead(
        lead_id,
        updated_at=updated_at,
        deal_number=f"#{lead_id}",
        mount_plan=date(2026, 12, 1),
        mount_days=2,
        **extra,
    )


def state(ctx, stream):
    ctx.db.expire_all()
    return ctx.db.get(GanttSyncState, stream)


def test_poll_writes_relevant_leads(ctx, amo):
    amo.add(lead_with_work(1))
    amo.add(
        make_lead(2, pipeline_id=111, updated_at=RECENT, mount_plan=date(2026, 12, 1), mount_days=1)
    )
    run_poll_cycle(ctx)
    assert ctx.db.get(GanttDeal, 1) is not None
    assert ctx.db.get(GanttDeal, 2) is None
    poll = state(ctx, "poll")
    assert (poll.last_status, poll.watermark_at, poll.counters["leads_seen"]) == ("ok", NOW, 2)
    [log] = ctx.db.scalars(select(GanttSyncLog)).all()
    assert (log.source, log.result, log.leads_seen, log.works_changed) == ("poll", "ok", 2, 1)


def test_poll_first_run_looks_back_one_day(ctx, amo):
    run_poll_cycle(ctx)
    [request] = amo.calls_to("/leads")
    assert int(request.url.params["filter[updated_at][from]"]) == int(
        (NOW - timedelta(days=1)).timestamp()
    )
    assert "filter[pipeline_id][]" not in request.url.params


def test_poll_watermark_overlap(ctx, amo):
    run_poll_cycle(ctx)
    ctx.now.now = NOW + timedelta(minutes=2)
    run_poll_cycle(ctx)
    second = amo.calls_to("/leads")[-1]
    assert int(second.url.params["filter[updated_at][from]"]) == int(NOW.timestamp()) - 120


def test_poll_failure_keeps_watermark(ctx, amo):
    run_poll_cycle(ctx)
    amo.page_size = 1
    amo.add(lead_with_work(1))
    amo.add(lead_with_work(2))
    amo.fail_when = lambda r: httpx.Response(503) if r.url.params.get("page") == "2" else None
    ctx.now.now = NOW + timedelta(minutes=2)
    run_poll_cycle(ctx)
    poll = state(ctx, "poll")
    assert poll.last_status == "error"
    assert poll.watermark_at == NOW
    assert poll.consecutive_failures == 1
    assert ctx.db.scalars(select(GanttSyncLog.result).order_by(GanttSyncLog.id)).all() == [
        "ok",
        "error",
    ]


def test_reference_creates_crews(ctx, amo):
    amo.custom_fields = all_custom_fields(crew=[(10, "Бригада 1")])
    run_reference_cycle(ctx)
    assert ctx.db.get(GanttCrewBinding, (FIELDS.crew, 10)) is not None
    assert state(ctx, "reference").last_status == "ok"


def test_reference_flags_a_missing_or_retyped_field(ctx, amo):
    fields = all_custom_fields(crew=[(10, "Бригада 1")])
    amo.custom_fields = [
        {"id": f["id"], "type": "text"} if f["id"] == FIELDS.mount_status else f
        for f in fields
        if f["id"] != FIELDS.dop_days[1]
    ]

    run_reference_cycle(ctx)

    reference = state(ctx, "reference")
    assert reference.last_status == "config_error"
    assert reference.counters["field_missing:dop_days_2"] == FIELDS.dop_days[1]
    assert reference.counters["field_missing:mount_status"] == FIELDS.mount_status
    # The rest of the reference is still applied.
    assert ctx.db.get(GanttCrewBinding, (FIELDS.crew, 10)) is not None


def seed_known(ctx, amo, count):
    for lead_id in range(1, count + 1):
        amo.add(lead_with_work(lead_id))
    run_poll_cycle(ctx)


def test_reconcile_marks_deleted(ctx, amo):
    seed_known(ctx, amo, 30)
    del amo.leads[7]
    run_reconcile(ctx)
    ctx.db.expire_all()
    assert ctx.db.get(GanttDeal, 7).deleted_at == NOW
    assert ctx.db.scalar(select(GanttWork.removed_at).where(GanttWork.lead_id == 7)) == NOW
    assert ctx.db.get(GanttDeal, 8).deleted_at is None
    assert state(ctx, "reconcile").last_status == "ok"
    assert len(amo.calls_to("/leads")) == 1 + 1  # poll + one batch of ≤50


def test_reconcile_batches_by_50(ctx, amo):
    seed_known(ctx, amo, 120)
    run_reconcile(ctx)
    batches = amo.calls_to("/leads")[1:]
    assert [len(r.url.params.get_list("filter[id][]")) for r in batches] == [50, 50, 20]


def test_reconcile_guard_aborts_over_5_percent(ctx, amo):
    seed_known(ctx, amo, 10)
    del amo.leads[3]
    run_reconcile(ctx)
    ctx.db.expire_all()
    assert ctx.db.get(GanttDeal, 3).deleted_at is None
    assert state(ctx, "reconcile").last_status == "aborted"


def test_auth_error_propagates(ctx, amo):
    amo.fail_when = lambda r: httpx.Response(401)
    with pytest.raises(AmoAuthError):
        run_poll_cycle(ctx)
    poll = state(ctx, "poll")
    assert (poll.last_status, poll.last_http_status) == ("auth_failed", 401)


def test_backfill_dry_run_writes_nothing(ctx, amo):
    amo.add(lead_with_work(1))
    counters = run_backfill(ctx, apply=False)
    assert counters["deals_stored"] == 1
    assert counters["works_mount"] == 1
    ctx.db.expire_all()
    assert ctx.db.scalar(select(func.count()).select_from(GanttDeal)) == 0


def test_backfill_apply_counts(ctx, amo):
    amo.custom_fields = [
        {
            "id": FIELDS.crew,
            "type": "select",
            "enums": [{"id": 10, "value": "Бригада 1", "sort": 1}],
        }
    ]
    amo.add(lead_with_work(1, crew=("Бригада 1", 10)))
    amo.add(make_lead(2, dop_date_1=date(2026, 12, 1), dop_days_1="много"))
    amo.add(make_lead(3, pipeline_id=111, mount_plan=date(2026, 12, 1), mount_days=1))
    counters = run_backfill(ctx, apply=True)
    assert counters["leads_seen"] == 2  # only gantt pipelines are requested
    assert counters["deals_stored"] == 2
    assert counters["invalid_days"] == 1
    assert counters["crews_created"] == 1
    [request] = amo.calls_to("/leads")
    assert {int(v) for v in request.url.params.get_list("filter[pipeline_id][]")} == set(
        SETTINGS.pipeline_ids
    )
    ctx.db.expire_all()
    assert ctx.db.scalar(select(func.count()).select_from(GanttDeal)) == 2
    assert ctx.db.scalars(select(GanttSyncLog.source)).all() == ["backfill"]


def test_long_amo_values_are_clipped_not_fatal(ctx, amo):
    lead = make_lead(
        1,
        updated_at=RECENT,
        deal_number="#" + "9" * 100,
        crew=("Бригада " + "x" * 400, 77),
        mount_status=("С" * 300, 901),
        mount_plan=date(2026, 12, 1),
        mount_days=2,
    )
    amo.add(lead)

    run_poll_cycle(ctx)

    assert state(ctx, "poll").last_status == "ok"
    deal = ctx.db.get(GanttDeal, 1)
    assert len(deal.deal_number) == 64
    assert len(deal.mount_status_text) == 255


def test_poll_skips_a_lead_that_fails_and_goes_on(ctx, amo, monkeypatch):
    from app.gantt import sync

    amo.add(lead_with_work(1))
    amo.add(lead_with_work(2))
    real = sync.apply_lead

    def flaky(db, lead, *args, **kwargs):
        if lead["id"] == 1:
            raise ValueError("broken lead")
        return real(db, lead, *args, **kwargs)

    monkeypatch.setattr(sync, "apply_lead", flaky)

    run_poll_cycle(ctx)

    poll = state(ctx, "poll")
    assert poll.last_status == "ok"
    assert poll.counters["leads_failed"] == 1
    assert ctx.db.get(GanttDeal, 1) is None
    assert ctx.db.get(GanttDeal, 2) is not None
