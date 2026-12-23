"""Scoped test transfers and role-based live transfers (ADR-0086)."""

import logging
import os
import uuid
from datetime import date, datetime, time, timezone

import httpx
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.cookies import CSRF_HEADER, SESSION_COOKIE
from app.core.database import get_db
from app.gantt.access import can_edit_gantt, require_gantt_edit
from app.gantt.config import ZONE, GanttSettings, _is_amo_url
from app.gantt.history import Attempt
from app.gantt.models import GanttCrew, GanttCrewBinding, GanttDeal, GanttSettingsRow, GanttWork
from app.gantt.rules import _Values, norm_text, parse_days
from app.gantt.store import apply_lead
from app.gantt.timeline import PLAN_FOR_KIND

logger = logging.getLogger(__name__)


class Move(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: date
    crew_id: uuid.UUID
    version: datetime


class ResizeDays(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: int = Field(strict=True, ge=1)
    version: datetime


class ResizeEnd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    finish: date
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


SOCKET = "/run/gantt/move.sock"


def writer_client():
    return httpx.Client(
        transport=httpx.HTTPTransport(uds=SOCKET), base_url="http://writer", timeout=40
    )


def writer_ready():
    try:
        with writer_client() as client:
            return client.get("/health", timeout=1).status_code == 200
    except httpx.HTTPError:
        return False


def forward_move(request, work_id, body):
    try:
        with writer_client() as client:
            client.cookies.set(SESSION_COOKIE, request.cookies[SESSION_COOKIE])
            response = client.post(
                f"/move/{work_id}",
                headers={CSRF_HEADER: request.headers[CSRF_HEADER]},
                json=body.model_dump(mode="json"),
            )
            if response.status_code in (401, 403, 409, 422, 502, 503):
                raise HTTPException(response.status_code, response.json()["detail"])
            response.raise_for_status()
            if response.json() == {"ok": True}:
                return {"ok": True}
    except (httpx.HTTPError, ValueError, KeyError):
        pass
    raise HTTPException(502, "Сервис записи не ответил. Проверьте сделку в amoCRM перед повтором.")


def configure_moves(db, timeline, user):
    if not can_edit_gantt(user):
        return
    ids = allowed_ids()
    live = os.getenv("GANTT_OWNER_MOVES") == "proxy"
    if live:
        if not writer_ready():
            return
    elif not ids or user.effective_role not in ("admin", "superadmin"):
        return
    f = GanttSettings(_env_file=None).fields
    settings = db.get(GanttSettingsRow, 1)
    choices = destinations(db, f, settings.no_concrete_values if settings else [])
    crews = [c for section in timeline.sections for c in section.crews]
    bars = {b.work_id: (c, b) for c in crews for b in c.bars if live or b.lead_id in ids}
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
        source, bar = bars[w.id]
        bar.resizable = True
        bar.move_crew_ids = [c.id for c in crews if (field, c.id) in choices]
        if source.kind == "plan" and w.crew_id is None and w.crew_enum_id is None:
            bar.move_crew_ids.append(source.id)
        bar.movable = bool(bar.move_crew_ids)


def move_work(
    work_id: uuid.UUID,
    body: Move | ResizeDays | ResizeEnd,
    request: Request,
    db: Session = Depends(get_db),
    user=Depends(require_gantt_edit),
):
    ids = allowed_ids()
    mode = os.getenv("GANTT_OWNER_MOVES")
    live = mode == "writer"
    if mode in ("proxy", "writer"):
        # Both API and writer have already enforced require_gantt_edit.
        if mode == "proxy":
            return forward_move(request, work_id, body)
    elif not ids or user.effective_role not in ("admin", "superadmin"):
        raise HTTPException(403, "Перенос выключен")
    lead_id = db.scalar(select(GanttWork.lead_id).where(GanttWork.id == work_id))
    if lead_id is None or (not live and lead_id not in ids):
        raise HTTPException(403, "Нет доступа к сделке")
    deal = db.get(GanttDeal, lead_id, with_for_update=True)
    w = db.get(GanttWork, work_id, with_for_update=True)
    if not w or w.flags or w.removed_at:
        raise HTTPException(403, "Перенос недоступен для этой работы")
    if w.lead_id != lead_id or not w.days or not w.start_date:
        raise HTTPException(409, "Работа изменилась")
    if not deal or deal.deleted_at or w.updated_at != body.version:
        raise HTTPException(409, "Работа изменилась. Обновите Гант")
    cfg = GanttSettings(_env_file=None)
    f = cfg.fields
    settings = db.get(GanttSettingsRow, 1)
    excluded = settings.no_concrete_values if settings else []
    start, crew_id, enum, days = w.start_date, w.crew_id, w.crew_enum_id, w.days
    if isinstance(body, Move):
        start = body.start
        target = db.get(GanttCrew, body.crew_id)
        if target and target.kind == "plan":
            # The plan row is virtual. A horizontal move keeps the CRM crew empty.
            if target.plan_for != PLAN_FOR_KIND[w.kind] or crew_id is not None or enum is not None:
                raise HTTPException(422, "Можно менять дату только в своей строке ПЛАН")
        else:
            crew_id = body.crew_id
            field = move_fields(w, f)[2]
            enum = destinations(db, f, excluded).get((field, crew_id))
            if enum is None:
                raise HTTPException(422, "Для этой работы нет однозначной привязки бригады в CRM")
    elif isinstance(body, ResizeEnd):
        days = (body.finish - start).days + 1
    else:
        days = body.days
    if days < 1 or days > (date.max - start).days + 1:
        raise HTTPException(422, "Проверьте длительность и дату окончания работы")
    if live:
        url = os.getenv("MEASUREMENTS_AMO_BASE_URL", "")
        token = os.getenv("MEASUREMENTS_AMO_ACCESS_TOKEN")
    else:
        url = os.getenv("GANTT_MOVE_TEST_URL", "")
        token = os.getenv("GANTT_MOVE_TEST_TOKEN")
    if not token or not _is_amo_url(url):
        raise HTTPException(503, "Интеграция amoCRM не настроена")
    try:
        with httpx.Client(
            base_url=url, headers={"Authorization": "Bearer " + token}, timeout=8, trust_env=False
        ) as client:
            if live:
                account = client.get("/api/v4/account").raise_for_status().json()
                if str(account.get("id")) != "32002014":
                    raise HTTPException(503, "Неверный аккаунт amoCRM")
            audit = Attempt(db, user, deal)
            fresh = transfer(client, w, deal, start, enum, cfg, days, audit)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, OverflowError) as exc:
        logger.warning("Gantt preflight work=%s error=%s", work_id, type(exc).__name__)
        raise HTTPException(
            502, "Не удалось прочитать данные amoCRM. Изменение не отправлено."
        ) from None
    apply_lead(db, fresh, cfg, excluded, datetime.now(timezone.utc))
    if w.removed_at or w.start_date != start or w.crew_id != crew_id or w.days != days:
        raise HTTPException(409, "Проверьте работу в CRM и обновите Гант")
    audit.confirm()
    db.commit()
    return {"ok": True}


def transfer(client, w, deal, start, enum, cfg, days=None, audit=None):
    days = w.days if days is None else days
    path = f"/api/v4/leads/{w.lead_id}"
    f = cfg.fields

    day_field, duration_field, crew_field = move_fields(w, f)

    def read(expected_days):
        lead = client.get(path).raise_for_status().json()
        values = _Values(lead)
        if (
            lead["id"] != w.lead_id
            or lead.get("is_deleted")
            or lead.get("pipeline_id") not in cfg.pipeline_ids
            or (w.kind == "mount" and values.raw(f.mount_fact))
            or parse_days(values.raw(duration_field)) != expected_days
        ):
            raise HTTPException(409, "Работа изменилась или имеет фактическую дату")
        return lead, values.day(day_field), values.select(crew_field)[1]

    lead, old, previous = read(w.days)
    if (old, previous, w.days) == (start, enum, days):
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
    if days != w.days:
        # amoCRM custom_fields_values uses a string for both numeric and text.
        fields.append({"field_id": duration_field, "values": [{"value": str(days)}]})
    if audit:
        audit.start(lead, fields)
    stage = "patch"
    try:
        client.patch(path, json={"custom_fields_values": fields}).raise_for_status()
        stage = "readback"
        fresh, day, crew = read(days)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, OverflowError) as exc:
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        logger.warning(
            "Gantt %s lead=%s fields=%s status=%s error=%s",
            stage,
            w.lead_id,
            [field["field_id"] for field in fields],
            status,
            type(exc).__name__,
        )
        if stage == "patch" and status in (400, 401, 403, 404, 422, 429):
            if audit:
                audit.reject()
            raise HTTPException(502, f"amoCRM отклонила изменение (HTTP {status}).") from None
        detail = (
            "Запрос отправлен, но не удалось перечитать сделку."
            if stage == "readback"
            else "Нет ответа на запрос записи."
        )
        raise HTTPException(502, detail + " Проверьте сделку в amoCRM перед повтором.") from None
    if (day, crew) != (start, enum):
        raise HTTPException(409, "Изменение не совпало с данными amoCRM. Проверьте сделку.")
    return fresh
