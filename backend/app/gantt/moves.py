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
from app.gantt.rules import _Values, parse_days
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


def move_work(
    work_id: uuid.UUID,
    body: Move,
    db: Session = Depends(get_db),
    user=Depends(require_gantt_view),
):
    ids = allowed_ids()
    if not ids:
        raise HTTPException(403, "Перенос выключен")
    lead_id = db.scalar(select(GanttWork.lead_id).where(GanttWork.id == work_id))
    if lead_id not in ids:
        raise HTTPException(403, "Нет доступа к сделке")
    deal = db.get(GanttDeal, lead_id, with_for_update=True)
    w = db.get(GanttWork, work_id, with_for_update=True)
    if not w or w.lead_id not in ids or w.kind != "mount" or w.removed_at:
        raise HTTPException(403, "Перенос недоступен для этой работы")
    if w.lead_id != lead_id or not w.days or not w.start_date:
        raise HTTPException(409, "Работа изменилась")
    if not deal or deal.deleted_at or w.updated_at != body.version:
        raise HTTPException(409, "Работа изменилась. Обновите Гант")
    cfg = GanttSettings(_env_file=None)
    f = cfg.fields
    crew = db.get(GanttCrew, body.crew_id)
    bindings = db.scalars(
        select(GanttCrewBinding).filter_by(
            crew_id=body.crew_id, field_id=f.crew, missing_since=None
        )
    ).all()
    if not crew or crew.hidden or len(bindings) != 1:
        raise HTTPException(422, "Выберите монтажную бригаду с одной действующей привязкой")
    url = os.getenv("GANTT_MOVE_TEST_URL", "")
    token = os.getenv("GANTT_MOVE_TEST_TOKEN")
    if not token or not _is_amo_url(url):
        raise HTTPException(503, "Тестовый контур не настроен")
    try:
        with httpx.Client(
            base_url=url, headers={"Authorization": "Bearer " + token}, timeout=8, trust_env=False
        ) as client:
            fresh = transfer(client, w, deal, body.start, bindings[0].enum_id, cfg)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, OverflowError):
        raise HTTPException(
            502, "Нет подтверждения от CRM. Проверьте состояние перед повтором"
        ) from None
    settings = db.get(GanttSettingsRow, 1)
    apply_lead(
        db, fresh, cfg, settings.no_concrete_values if settings else [], datetime.now(timezone.utc)
    )
    db.commit()
    return {"ok": True}


def transfer(client, w, deal, start, enum, cfg):
    path = f"/api/v4/leads/{w.lead_id}"
    f = cfg.fields

    def read():
        lead = client.get(path).raise_for_status().json()
        values = _Values(lead)
        if (
            lead["id"] != w.lead_id
            or lead.get("is_deleted")
            or lead.get("pipeline_id") not in cfg.pipeline_ids
            or values.raw(f.mount_fact)
            or parse_days(values.raw(f.mount_days)) != w.days
        ):
            raise HTTPException(409, "Работа изменилась или имеет фактическую дату")
        return lead, values.day(f.mount_plan), values.select(f.crew)[1]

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
        fields.append({"field_id": f.mount_plan, "values": [{"value": stamp}]})
    if enum != previous:
        fields.append({"field_id": f.crew, "values": [{"enum_id": enum}]})
    client.patch(path, json={"custom_fields_values": fields}).raise_for_status()
    fresh, day, crew = read()
    if (day, crew) != (start, enum):
        raise HTTPException(409, "CRM не подтвердила перенос")
    return fresh
