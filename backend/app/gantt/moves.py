"""Opt-in test transfers. Never use the polling worker's credentials."""

import os
import uuid
from datetime import date, datetime, time, timezone

import httpx
from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.gantt.access import require_gantt_view
from app.gantt.config import ZONE, GanttSettings, _is_amo_url
from app.gantt.models import GanttCrew, GanttCrewBinding, GanttDeal, GanttSettingsRow, GanttWork
from app.gantt.rules import _Values, norm_text, parse_days
from app.gantt.store import apply_lead


class Move(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: date
    crew_id: uuid.UUID
    version: datetime


def allowed_ids():
    if os.getenv("GANTT_MOVES_ENABLED") != "1":
        return set()
    return {int(v) for v in os.getenv("GANTT_MOVE_TEST_IDS", "").split(",") if v.isdecimal()}


def move_fields(w, f):
    if w.kind == "mount" and w.seq == 0:
        return f.mount_plan, f.mount_days, f.crew
    if w.kind == "concrete" and w.seq == 0:
        return f.concrete_start, f.concrete_days, f.concrete_partner
    if w.kind == "dop_concrete" and w.seq == 0:
        return f.dop_concrete_date, f.dop_concrete_days, f.dop_concrete_partner
    if w.kind == "dop_mount" and 1 <= w.seq <= 3:
        i = w.seq - 1
        return f.dop_date[i], f.dop_days[i], f.dop_crew[i]
    raise HTTPException(422, "Неизвестный вид или номер работы")


def destinations(db, f, excluded):
    """Only unambiguous, active bindings for the exact CRM select field."""
    blocked = {norm_text(label) for label in excluded}
    choices = {}
    rows = db.scalars(
        select(GanttCrewBinding)
        .join(GanttCrew)
        .where(
            GanttCrewBinding.missing_since.is_(None), ~GanttCrew.hidden, GanttCrew.kind != "plan"
        )
    )
    for row in rows:
        key = row.field_id, row.crew_id
        skip = row.field_id in (f.concrete_partner, f.dop_concrete_partner) and (
            norm_text(row.amo_label) in blocked
        )
        choices[key] = None if skip or key in choices else row.enum_id
    return {k: v for k, v in choices.items() if v is not None}


def configure_moves(db, timeline, user):
    ids = allowed_ids()
    if not ids or user.effective_role not in ("admin", "superadmin"):
        return
    f = GanttSettings(_env_file=None).fields
    settings = db.get(GanttSettingsRow, 1)
    choices = destinations(db, f, settings.no_concrete_values if settings else [])
    crews = [c for section in timeline.sections for c in section.crews]
    bars = {b.work_id: b for c in crews for b in c.bars if b.lead_id in ids}
    if not bars:
        return
    for w, raw in db.execute(
        select(GanttWork, GanttDeal.raw)
        .join(GanttDeal, GanttDeal.lead_id == GanttWork.lead_id)
        .where(GanttWork.id.in_(bars))
    ):
        if w.kind == "mount" and _Values({"custom_fields_values": raw}).raw(f.mount_fact):
            continue
        field = move_fields(w, f)[2]
        bar = bars[w.id]
        bar.move_crew_ids = [c.id for c in crews if (field, c.id) in choices]
        bar.movable = bool(bar.move_crew_ids)


def move_work(
    work_id: uuid.UUID,
    body: Move,
    db: Session = Depends(get_db),
    user=Depends(require_gantt_view),
):
    ids = allowed_ids()
    if not ids or user.effective_role not in ("admin", "superadmin"):
        raise HTTPException(403, "Перенос выключен")
    lead_id = db.scalar(select(GanttWork.lead_id).where(GanttWork.id == work_id))
    if lead_id not in ids:
        raise HTTPException(403, "Нет доступа к сделке")
    deal = db.get(GanttDeal, lead_id, with_for_update=True)
    w = db.get(GanttWork, work_id, with_for_update=True)
    if not w or w.lead_id not in ids or w.flags or w.removed_at:
        raise HTTPException(403, "Перенос недоступен для этой работы")
    if w.lead_id != lead_id or not w.days or not w.start_date:
        raise HTTPException(409, "Работа изменилась")
    if not deal or deal.deleted_at or w.updated_at != body.version:
        raise HTTPException(409, "Работа изменилась. Обновите Гант")
    cfg = GanttSettings(_env_file=None)
    f = cfg.fields
    settings = db.get(GanttSettingsRow, 1)
    excluded = settings.no_concrete_values if settings else []
    field = move_fields(w, f)[2]
    enum = destinations(db, f, excluded).get((field, body.crew_id))
    if enum is None:
        raise HTTPException(422, "Для этой работы нет однозначной привязки бригады в CRM")
    url = os.getenv("GANTT_MOVE_TEST_URL", "")
    token = os.getenv("GANTT_MOVE_TEST_TOKEN")
    if not token or not _is_amo_url(url):
        raise HTTPException(503, "Тестовый контур не настроен")
    try:
        with httpx.Client(
            base_url=url, headers={"Authorization": "Bearer " + token}, timeout=8, trust_env=False
        ) as client:
            fresh = transfer(client, w, deal, body.start, enum, cfg)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, OverflowError):
        raise HTTPException(
            502, "Нет подтверждения от CRM. Проверьте состояние перед повтором"
        ) from None
    apply_lead(db, fresh, cfg, excluded, datetime.now(timezone.utc))
    if w.removed_at or w.start_date != body.start or w.crew_id != body.crew_id:
        raise HTTPException(409, "Проверьте работу в CRM и обновите Гант")
    db.commit()
    return {"ok": True}


def transfer(client, w, deal, start, enum, cfg):
    path = f"/api/v4/leads/{w.lead_id}"
    f = cfg.fields

    day_field, duration_field, crew_field = move_fields(w, f)

    def read():
        lead = client.get(path).raise_for_status().json()
        values = _Values(lead)
        if (
            lead["id"] != w.lead_id
            or lead.get("is_deleted")
            or lead.get("pipeline_id") not in cfg.pipeline_ids
            or (w.kind == "mount" and values.raw(f.mount_fact))
            or parse_days(values.raw(duration_field)) != w.days
        ):
            raise HTTPException(409, "Работа изменилась или имеет фактическую дату")
        return lead, values.day(day_field), values.select(crew_field)[1]

    lead, old, previous = read()
    if (old, previous) == (start, enum):
        return lead
    if (
        (old, previous) != (w.start_date, w.crew_enum_id)
        or not deal.amo_updated_at
        or int(deal.amo_updated_at.timestamp()) != lead.get("updated_at")
    ):
        raise HTTPException(409, "В CRM есть более свежие данные")
    fields = []
    if start != old:
        stamp = int(datetime.combine(start, time(12), ZONE).timestamp())
        fields.append({"field_id": day_field, "values": [{"value": stamp}]})
    if enum != previous:
        fields.append({"field_id": crew_field, "values": [{"enum_id": enum}]})
    client.patch(path, json={"custom_fields_values": fields}).raise_for_status()
    fresh, day, crew = read()
    if (day, crew) != (start, enum):
        raise HTTPException(409, "CRM не подтвердила перенос")
    return fresh
