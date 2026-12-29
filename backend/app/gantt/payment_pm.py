"""Responsible PM for payments only (ADR-0120)."""

from sqlalchemy import select

from app.gantt.config import PIPELINE_IDS
from app.gantt.models import GanttDeal
from app.pm.report import PEOPLE

ADMINS = {11692878, 8322115, 8349364}


def remember_pm(deal, snapshot):
    owner = snapshot.responsible_user_id
    previous = deal.responsible_user_id
    if owner == previous and snapshot.amo_updated_at == deal.amo_updated_at:
        return
    notes = dict(deal.payment_notes or {})
    notes.pop("_pm_checked", None)
    if owner not in ADMINS:
        notes.pop("_pm", None)
    elif previous in PEOPLE:
        notes["_pm"] = str(previous)
    if notes != (deal.payment_notes or {}):
        deal.payment_notes = notes


def previous_managers(client, ids):
    params = [
        ("filter[entity]", "lead"),
        ("filter[type]", "entity_responsible_changed"),
        *(("filter[entity_id][]", uid) for uid in ids),
    ]
    latest = {}
    for page in client.iter_pages("/events", "events", params):
        for event in page:
            uid = event["entity_id"]
            if uid not in ids or event["type"] != "entity_responsible_changed":
                continue
            for value in event.get("value_before") or []:
                pm = value.get("responsible_user", {}).get("id")
                if pm in PEOPLE:
                    key = (event["created_at"], event["id"])
                    if uid not in latest or key > latest[uid][0]:
                        latest[uid] = key, pm
    return {uid: pm for uid, (_, pm) in latest.items()}


def refresh_managers(db, client):
    pending = dict(
        db.execute(
            select(GanttDeal.lead_id, GanttDeal.amo_updated_at)
            .where(
                GanttDeal.deleted_at.is_(None),
                GanttDeal.pipeline_id.in_(PIPELINE_IDS),
                GanttDeal.status_id.is_distinct_from(143),
                GanttDeal.responsible_user_id.in_(ADMINS),
                GanttDeal.payment_notes["_pm_checked"].astext.is_(None),
            )
            .order_by(GanttDeal.amo_updated_at.desc().nulls_last(), GanttDeal.lead_id)
            .limit(10)
        ).all()
    )
    if not pending:
        return False
    managers = previous_managers(client, pending)
    for deal in db.scalars(
        select(GanttDeal)
        .where(GanttDeal.lead_id.in_(pending))
        .order_by(GanttDeal.lead_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ):
        if deal.responsible_user_id not in ADMINS or deal.amo_updated_at != pending[deal.lead_id]:
            continue
        notes = dict(deal.payment_notes or {})
        if deal.lead_id in managers:
            notes["_pm"] = str(managers[deal.lead_id])
        deal.payment_notes = {**notes, "_pm_checked": "1"}
    return True
