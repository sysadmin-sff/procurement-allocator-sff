"""Incremental, single-writer import of amoCRM field events."""

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.gantt.config import PIPELINE_IDS, ZONE
from app.gantt.history import FIELDS, change
from app.gantt.models import GanttDeal, GanttHistory, GanttHistoryCursor


def parse_event(raw):
    match = re.fullmatch(r"custom_field_(\d+)_value_changed", raw["type"])
    if not match or raw["entity_type"] != "lead" or int(match[1]) not in FIELDS:
        return None
    fid = int(match[1])
    kind = FIELDS[fid][1]

    def read(side):
        entries = raw[side]
        if not entries:
            return None, None
        value = entries[0]["custom_field_value"]
        if int(value["field_id"]) != fid or value.get("is_masked"):
            return "Скрыто", None
        if kind in ("date", "fact") and value.get("timestamp"):
            return datetime.fromtimestamp(int(value["timestamp"]), ZONE).date().isoformat(), None
        return str(value.get("text") or "") or None, value.get("enum_id")

    old, old_id = read("value_before")
    new, new_id = read("value_after")
    if (old, old_id) == (new, new_id) and kind != "comment":
        return None
    return change(fid, old, new, old_id, new_id)


def reconcile(db, row, integration):
    delta = row.changes[0]
    window = timedelta(seconds=45)
    candidates = []
    for op in db.scalars(
        select(GanttHistory).where(
            GanttHistory.lead_id == row.lead_id,
            GanttHistory.source == "gantt",
            GanttHistory.at.between(row.at - window, row.at + timedelta(seconds=3)),
            GanttHistory.state.in_(["ok", "pending"]),
        )
    ):
        for d in op.changes:
            if d["field"] != delta["field"]:
                continue
            keys = ("old_id", "new_id") if d["kind"] == "crew" else ("before", "after")
            if all(d[k] == delta[k] for k in keys):
                candidates.append(op)
    if not candidates:
        return
    op = candidates[0]
    if len(candidates) == 1 and op.state == "ok" and integration and delta["kind"] != "comment":
        # One operation may reflect several distinct fields, but never the same field twice.
        linked = db.scalars(select(GanttHistory).where(GanttHistory.reflection == op.id))
        if not any(x.changes[0]["field"] == delta["field"] for x in linked):
            row.reflection = op.id
            row.state = "echo"
            return
    row.state = "pending"


def import_history(db, client, now):
    account = client.get_object("/account")
    if account["id"] != 32002014:
        raise ValueError("Unexpected account")
    cursor = db.get(GanttHistoryCursor, 1)
    end = now - timedelta(seconds=60)
    start = cursor.until - timedelta(minutes=10) if cursor else end - timedelta(days=7)
    if cursor and end <= cursor.until:
        return
    params = [
        ("filter[entity]", "lead"),
        ("filter[type]", "custom_field_value_changed"),
        ("filter[created_at][from]", int(start.timestamp())),
        ("filter[created_at][to]", int(end.timestamp())),
    ]
    events = {}
    for page in client.iter_pages("/events", "events", params):
        for raw in page:
            delta = parse_event(raw)
            if delta:
                events["amo:32002014:" + str(raw["id"])] = (raw, delta)
    existing = set(db.scalars(select(GanttHistory.id).where(GanttHistory.id.in_(events.keys()))))
    ids = {raw["entity_id"] for key, (raw, _) in events.items() if key not in existing}
    deals = dict(
        db.execute(
            select(GanttDeal.lead_id, GanttDeal.deal_number).where(
                GanttDeal.lead_id.in_(ids), GanttDeal.pipeline_id.in_(PIPELINE_IDS)
            )
        ).all()
    )
    people = {}
    if deals:
        people = {x["id"]: x["name"] for page in client.iter_pages("/users", "users") for x in page}
    for key, (raw, delta) in events.items():
        lead = raw["entity_id"]
        if key in existing or lead not in deals:
            continue
        uid = raw.get("created_by") or 0
        name = people.get(uid) or (f"amoCRM №{uid}" if uid else "Автор не указан")
        row = GanttHistory(
            id=key,
            at=datetime.fromtimestamp(raw["created_at"], timezone.utc),
            lead_id=lead,
            number=deals[lead],
            actor=f"amo:{uid}",
            name=name,
            source="amo",
            changes=[delta],
            state="ok",
        )
        reconcile(db, row, uid and uid == account.get("current_user_id"))
        db.add(row)
        db.flush()
    if not cursor:
        cursor = GanttHistoryCursor(id=1, since=start)
        db.add(cursor)
    cursor.until = end
