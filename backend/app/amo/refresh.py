"""Single GET-only consumer. No network calls inside the write transaction."""

import logging
import os
import re
import time
from datetime import datetime, timezone

from pydantic import SecretStr
from sqlalchemy import text

from app.amo.client import AmoClient
from app.core.database import SessionLocal, engine
from app.gantt.config import GanttSettings
from app.gantt.history_sync import import_history
from app.gantt.models import GanttDeal, GanttSettingsRow, GanttSyncState, GanttWork
from app.gantt.payment_pm import refresh_managers
from app.gantt.store import apply_lead
from app.gantt.sync import SyncContext, run_reference_cycle
from app.gantt.worker import acquire_lock, release_lock
from app.installation import crm

log = logging.getLogger("uvicorn.error")
FIELDS = crm.CRM_FIELDS


def now():
    return datetime.now(timezone.utc)


def fetch(client, ids, full):
    found = {}

    def read(params, allowed):
        for page in client.iter_pages("/leads", "leads", params):
            for lead in page:
                if not allowed(lead):
                    raise ValueError("Unexpected CRM filter")
                if not lead.get("is_deleted"):
                    found[lead["id"]] = lead

    if full:
        for pipeline in crm.PIPELINES:
            read([("filter[pipeline_id][]", pipeline)], lambda x, p=pipeline: x["pipeline_id"] == p)
        if not found:
            raise ValueError("Empty CRM feed")
    missing = sorted(ids - found.keys())
    for i in range(0, len(missing), 50):
        batch = missing[i : i + 50]
        read([("filter[id][]", k) for k in batch], lambda x, b=batch: x["id"] in b)
    return found


def project_values(lead):
    values = {
        str(f["field_id"]): f["values"][0].get("value")
        for f in lead.get("custom_fields_values") or []
        if f["field_id"] in FIELDS and f.get("values")
    }
    return [lead["pipeline_id"], lead["status_id"], lead["updated_at"], values]


def known_keys(raw, existing):
    return {
        str(r["A"])
        for r in [*raw["feed"], *existing.values()]
        if re.fullmatch(crm.ROW_KEY, str(r.get("A")))
    }


def snapshot(db):
    year, raw = db.execute(
        text("""
        SELECT year,raw_rows FROM installation_snapshots ORDER BY imported_at DESC LIMIT 1
    """)
    ).one()
    existing = dict(
        db.execute(
            text("SELECT id,source FROM installation_rows WHERE active OR source ? 'deleted_at'")
        ).all()
    )
    return year, raw, existing, known_keys(raw, existing)


def apply(db, found, ids, full, settings):
    db.execute(text("SELECT pg_advisory_xact_lock(15672026)"))
    year, raw, existing, keys = snapshot(db)
    when = now()
    if not full:
        keys = {k for k in keys if int(k.split("_")[0]) in ids}
    relevant = {int(k.split("_")[0]) for k in keys}
    leads = {
        str(k): project_values(v)
        for k, v in found.items()
        if v["pipeline_id"] in crm.PIPELINES or k in relevant
    }
    updates = list(crm.changes(existing, raw, leads, crm.expand(leads), keys))
    skip = db.get(GanttSettingsRow, 1).no_concrete_values
    works = 0
    for lead in found.values():
        works += apply_lead(db, lead, settings, skip, when)
    for lead_id in ids - found.keys():
        deal = db.get(GanttDeal, lead_id)
        if deal and not deal.deleted_at:
            deal.deleted_at = when
            for work in db.query(GanttWork).filter_by(lead_id=lead_id, removed_at=None):
                work.removed_at = work.updated_at = when
                works += 1
    routes = crm.routes(raw, leads, keys, full)
    if full or updates or routes != raw.get("crm_routes", {}):
        links = crm.legacy_links(existing, leads) if full else raw.get("legacy_links", {})
        crm.save_updates(db, updates, when, links, year, routes)
    if full or leads or works:
        state = db.get(GanttSyncState, "poll")
        if state is None:
            state = GanttSyncState(stream="poll")
            db.add(state)
        state.last_attempt_at = state.last_success_at = state.heartbeat_at = when
        state.last_status = "ok"
        state.consecutive_failures = 0
        state.counters = {"leads_seen": len(found), "works_changed": works, "rows": len(updates)}
        if full:
            state.watermark_at = when
    return works, len(updates)


def finish(db, jobs, failed=False):
    if not jobs:
        return
    sql = (
        """UPDATE amo_refresh_jobs SET attempts=attempts+1,
             due_at=now()+least(300,5*power(2,least(attempts,6)))*interval '1 second'
          """
        if failed
        else "DELETE FROM amo_refresh_jobs"
    )
    db.execute(text(sql + " WHERE lead_id=:lead_id AND generation=:generation"), jobs)


def cycle(client, settings, full):
    jobs = []
    with SessionLocal() as db:
        if full:
            keys = snapshot(db)[3]
            ids = {int(k.split("_")[0]) for k in keys}
            ids.update(db.scalars(text("select lead_id from gantt_deals where deleted_at is null")))
        else:
            jobs = [
                dict(r)
                for r in db.execute(
                    text("""
                SELECT lead_id,generation FROM amo_refresh_jobs WHERE due_at<=now()
                ORDER BY due_at LIMIT 25
            """)
                ).mappings()
            ]
            if not jobs:
                return
            ids = {row["lead_id"] for row in jobs}
    try:
        found = fetch(client, ids, full)
        if full and len(ids - found.keys()) > max(5, len(ids) * 0.05):
            raise ValueError("Excessive missing leads")
        if not full:
            # An empty list response alone is insufficient evidence of deletion.
            for lead_id in ids - found.keys():
                lead = client.get_object(f"/leads/{lead_id}")
                if lead and not lead.get("is_deleted"):
                    if lead["id"] != lead_id:
                        raise ValueError("Unexpected lead")
                    found[lead_id] = lead
        with SessionLocal.begin() as db:
            works, rows = apply(db, found, ids, full, settings)
            finish(db, jobs)
        log.info(
            "CRM full=%s requested=%d returned=%d works=%d rows=%d",
            full,
            len(ids),
            len(found),
            works,
            rows,
        )
    except Exception:
        with SessionLocal.begin() as db:
            finish(db, jobs, failed=True)
        raise


def recent_changes(client, settings, since, until):
    """Overlapping updated_at windows cover missed webhooks, never infer deletions."""
    params = [("filter[updated_at][from]", since), ("filter[updated_at][to]", until)]
    found = {}
    for page in client.iter_pages("/leads", "leads", params):
        for lead in page:
            if not since <= lead["updated_at"] <= until:
                raise ValueError("Unexpected CRM time filter")
            if lead["pipeline_id"] in settings.pipeline_ids and not lead.get("is_deleted"):
                found[lead["id"]] = lead
    if found:
        with SessionLocal.begin() as db:
            apply(db, found, set(found), False, settings)
    return len(found)


def run(stop):
    settings = GanttSettings(_env_file=None)
    client = AmoClient(
        os.environ["MEASUREMENTS_AMO_BASE_URL"],
        SecretStr(os.environ["MEASUREMENTS_AMO_ACCESS_TOKEN"]),
    )
    lock = acquire_lock(engine)
    if lock is None:
        raise RuntimeError("Gantt sync already running")
    try:
        reconcile = reference = history = recent = managers = 0
        first_recent = True
        last_check = int(time.time()) - 60
        while not stop.is_set():
            try:
                if lock.invalidated:
                    raise RuntimeError("Lost worker lock")
                lock.execute(text("SELECT 1"))
                lock.commit()
                if time.monotonic() >= reference:
                    if str(client.get_object("/account")["id"]) != os.environ["CRM_ACCOUNT_ID"]:
                        raise RuntimeError("Wrong account")
                    available = {
                        f["id"]
                        for page in client.iter_pages("/leads/custom_fields", "custom_fields")
                        for f in page
                    }
                    if not FIELDS.issubset(available):
                        raise ValueError("Missing accounting fields")
                    with SessionLocal() as db:
                        run_reference_cycle(SyncContext(db, client, settings, now))
                        if db.get(GanttSyncState, "reference").last_status != "ok":
                            raise ValueError("Gantt reference sync failed")
                    reference = time.monotonic() + 3600
                if time.monotonic() >= reconcile:
                    reconcile = time.monotonic() + 300
                    cycle(client, settings, True)
                cycle(client, settings, False)
                if time.monotonic() >= recent:
                    recent = time.monotonic() + 15
                    until = int(time.time())
                    try:
                        count = recent_changes(
                            client, settings, max(last_check - 10, until - 300), until
                        )
                        if count or first_recent:
                            log.info("CRM incremental read: %d Gantt leads", count)
                        first_recent = False
                        last_check = until
                    except Exception as exc:
                        log.error("CRM incremental read failed: %s", type(exc).__name__)
                if time.monotonic() >= managers:
                    managers = time.monotonic() + 15
                    try:
                        with SessionLocal.begin() as db:
                            if refresh_managers(db, client):
                                managers = time.monotonic() + 2
                    except Exception as exc:
                        log.error("Payment PM refresh failed: %s", type(exc).__name__)
                if time.monotonic() >= history:
                    history = time.monotonic() + 120
                    try:
                        with SessionLocal.begin() as db:
                            import_history(db, client, now())
                    except Exception as exc:
                        log.error("Gantt history failed: %s", type(exc).__name__)
            except Exception as exc:
                if lock.invalidated:
                    os._exit(1)  # Docker restarts the listener and reacquires the singleton lock.
                log.error("CRM refresh failed: %s", type(exc).__name__)
                stop.wait(60 if not reference or time.monotonic() >= reference else 3)
            stop.wait(0.4)
    finally:
        client.close()
        release_lock(lock)
