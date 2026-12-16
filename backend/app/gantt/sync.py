"""Polling, reference sync, nightly reconcile and backfill (design §5.2).

Each stream keeps its state in `gantt_sync_state` and writes one row to
`gantt_sync_log`. Only an `AmoAuthError` escapes a stream: the worker pauses on
it. GET only.
"""

import logging
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.amo.client import AmoAuthError, AmoClient, AmoError
from app.gantt.config import GanttSettings
from app.gantt.models import (
    GanttCrew,
    GanttDeal,
    GanttSettingsRow,
    GanttSyncLog,
    GanttSyncState,
    GanttWork,
)
from app.gantt.store import FIELD_MISSING_PREFIX, apply_lead, missing_fields, sync_reference

logger = logging.getLogger("app.gantt.sync")

POLL_OVERLAP = timedelta(seconds=120)
FIRST_POLL_LOOKBACK = timedelta(days=1)
RECONCILE_BATCH = 50
RECONCILE_MAX_MISSING_SHARE = 0.05
LOG_KEEP = timedelta(days=30)


class ReconcileAborted(Exception):
    """Too many known leads vanished at once: nothing is marked deleted."""


@dataclass
class SyncContext:
    db: Session
    client: AmoClient
    settings: GanttSettings
    now: Callable[[], datetime]
    heartbeat: Callable[[], None] | None = None


def _state(db: Session, stream: str) -> GanttSyncState:
    state = db.get(GanttSyncState, stream)
    if state is None:
        state = GanttSyncState(stream=stream, consecutive_failures=0, counters={})
        db.add(state)
        db.flush()
    return state


class FieldsMissing(Exception):
    """Configured amo fields are gone or changed type (design §5.1)."""


def _no_concrete(db: Session) -> list[str]:
    row = db.get(GanttSettingsRow, 1)
    return list(row.no_concrete_values) if row else []


def _run_stream(
    ctx: SyncContext,
    stream: str,
    process: Callable[[datetime | None, Counter], None],
) -> None:
    started = ctx.now()
    clock = time.monotonic()
    state = _state(ctx.db, stream)
    state.last_attempt_at = started
    state.last_status = "running"
    watermark = state.watermark_at
    ctx.db.commit()

    counters: Counter = Counter()
    retries_before = ctx.client.transport_retries
    error: Exception | None = None
    try:
        process(watermark, counters)
    except Exception as exc:  # noqa: BLE001 - recorded on the stream, auth re-raised below
        error = exc
        ctx.db.rollback()
    counters["transport_retries"] = ctx.client.transport_retries - retries_before

    state = _state(ctx.db, stream)
    if error is None:
        state.watermark_at = started
        state.last_success_at = started
        state.last_status = "ok"
        state.last_http_status = None
        state.consecutive_failures = 0
        result = "ok"
    else:
        if isinstance(error, AmoAuthError):
            result = "auth_failed"
        elif isinstance(error, ReconcileAborted):
            result = "aborted"
        else:
            result = "error"
        state.last_status = "config_error" if isinstance(error, FieldsMissing) else result
        state.last_http_status = error.status_code if isinstance(error, AmoError) else None
        state.consecutive_failures += 1
        logger.warning("gantt stream %s failed: %s", stream, type(error).__name__)
    state.counters = dict(counters)
    ctx.db.add(
        GanttSyncLog(
            started_at=started,
            source=stream,
            result=result,
            duration_ms=int((time.monotonic() - clock) * 1000),
            leads_seen=counters["leads_seen"],
            works_changed=counters["works_changed"],
            error_class=type(error).__name__ if error is not None else None,
        )
    )
    ctx.db.commit()
    if isinstance(error, AmoAuthError):
        raise error


def _apply_page(ctx: SyncContext, leads: list[dict], counters: Counter) -> None:
    """Each lead in its own savepoint: a lead the rules or the database reject is
    counted and logged by id, and the rest of the page goes on (otherwise one bad
    lead would stop the stream on every cycle)."""
    no_concrete = _no_concrete(ctx.db)
    for lead in leads:
        counters["leads_seen"] += 1
        try:
            with ctx.db.begin_nested():
                counters["works_changed"] += apply_lead(
                    ctx.db, lead, ctx.settings, no_concrete, ctx.now()
                )
        except Exception as exc:  # noqa: BLE001 — any per-lead failure is skipped
            counters["leads_failed"] += 1
            logger.warning("gantt lead %s skipped: %s", lead.get("id"), type(exc).__name__)


def run_reference_cycle(ctx: SyncContext) -> None:
    def process(_watermark, counters: Counter) -> None:
        fields = [
            field
            for page in ctx.client.iter_pages("/leads/custom_fields", "custom_fields")
            for field in page
        ]
        counters.update(sync_reference(ctx.db, fields, ctx.settings.fields, ctx.now()))
        missing = missing_fields(fields, ctx.settings.fields)
        if missing:
            # What was found is kept; the stream shows config_error until amo
            # has every configured field again (problems list names them).
            counters.update({f"{FIELD_MISSING_PREFIX}{name}": fid for name, fid in missing.items()})
            ctx.db.commit()
            raise FieldsMissing(sorted(missing))

    _run_stream(ctx, "reference", process)


def run_poll_cycle(ctx: SyncContext) -> None:
    """Leads updated since the last success (minus an overlap), every pipeline: a
    known lead that left the gantt pipelines must be seen too."""

    def process(watermark: datetime | None, counters: Counter) -> None:
        since = (watermark - POLL_OVERLAP) if watermark else ctx.now() - FIRST_POLL_LOOKBACK
        params = [("filter[updated_at][from]", int(since.timestamp()))]
        for page in ctx.client.iter_pages("/leads", "leads", params):
            _apply_page(ctx, page, counters)
            ctx.db.commit()
            if ctx.heartbeat:
                ctx.heartbeat()

    _run_stream(ctx, "poll", process)


def run_reconcile(ctx: SyncContext) -> None:
    """Re-reads every known lead by id; vanished ones are marked deleted unless too
    many vanished at once."""

    def process(_watermark, counters: Counter) -> None:
        known = ctx.db.scalars(
            select(GanttDeal.lead_id)
            .where(GanttDeal.deleted_at.is_(None))
            .order_by(GanttDeal.lead_id)
        ).all()
        returned: list[dict] = []
        for start in range(0, len(known), RECONCILE_BATCH):
            batch = known[start : start + RECONCILE_BATCH]
            params = [("filter[id][]", lead_id) for lead_id in batch]
            for page in ctx.client.iter_pages("/leads", "leads", params):
                returned.extend(page)
        seen = {int(lead["id"]) for lead in returned}
        missing = [lead_id for lead_id in known if lead_id not in seen]
        counters["known"] = len(known)
        counters["missing"] = len(missing)
        if known and len(missing) / len(known) > RECONCILE_MAX_MISSING_SHARE:
            raise ReconcileAborted
        _apply_page(ctx, returned, counters)
        now = ctx.now()
        for lead_id in missing:
            ctx.db.get(GanttDeal, lead_id).deleted_at = now
            for work in ctx.db.scalars(select(GanttWork).where(GanttWork.lead_id == lead_id)):
                if work.removed_at is None:
                    work.removed_at = now
                    counters["works_changed"] += 1
        ctx.db.flush()

    _run_stream(ctx, "reconcile", process)


def prune_log(db: Session, now: datetime) -> None:
    db.execute(delete(GanttSyncLog).where(GanttSyncLog.started_at < now - LOG_KEEP))
    db.commit()


def run_backfill(ctx: SyncContext, *, apply: bool) -> Counter:
    """Reference + every lead of the gantt pipelines, in one transaction: committed
    with `apply`, rolled back otherwise (dry-run)."""
    started = ctx.now()
    clock = time.monotonic()
    counters: Counter = Counter()
    fields = [
        field
        for page in ctx.client.iter_pages("/leads/custom_fields", "custom_fields")
        for field in page
    ]
    counters.update(sync_reference(ctx.db, fields, ctx.settings.fields, started))
    params = [("filter[pipeline_id][]", pid) for pid in sorted(ctx.settings.pipeline_ids)]
    for page in ctx.client.iter_pages("/leads", "leads", params):
        _apply_page(ctx, page, counters)
    ctx.db.flush()

    counters["deals_stored"] = ctx.db.scalar(select(func.count()).select_from(GanttDeal))
    active = select(GanttWork).where(GanttWork.removed_at.is_(None)).subquery()
    for kind, count in ctx.db.execute(
        select(active.c.kind, func.count()).group_by(active.c.kind)
    ).all():
        counters[f"works_{kind}"] = count
    for flag in ("incomplete", "invalid_days"):
        counters[flag] = ctx.db.scalar(
            select(func.count()).select_from(active).where(active.c.flags.contains([flag]))
        )
    counters["crews_needs_review"] = ctx.db.scalar(
        select(func.count()).select_from(GanttCrew).where(GanttCrew.needs_review.is_(True))
    )
    counters["transport_retries"] = ctx.client.transport_retries

    if not apply:
        ctx.db.rollback()
        return counters
    ctx.db.add(
        GanttSyncLog(
            started_at=started,
            source="backfill",
            result="ok",
            duration_ms=int((time.monotonic() - clock) * 1000),
            leads_seen=counters["leads_seen"],
            works_changed=counters["works_changed"],
        )
    )
    ctx.db.commit()
    return counters
