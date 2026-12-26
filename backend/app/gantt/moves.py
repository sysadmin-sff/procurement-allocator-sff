"""Scoped test transfers and role-based live transfers (ADR-0086)."""

import logging
import os
import uuid
from datetime import date, datetime, time, timezone
from typing import Literal

import httpx
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.cookies import CSRF_HEADER, SESSION_COOKIE
from app.core.database import get_db
from app.gantt.access import can_edit_gantt, require_gantt_edit
from app.gantt.config import (
    SHIFT_KINDS,
    ZONE,
    ExtraFields,
    GanttSettings,
    _is_amo_url,
    shift_blocks,
)
from app.gantt.history import Attempt
from app.gantt.models import GanttCrew, GanttCrewBinding, GanttDeal, GanttSettingsRow, GanttWork
from app.gantt.rules import _Values, build_works, decode_html, norm_text, parse_days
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


ExtraKind = Literal["dop_mount", "dop_concrete", "shift_mount", "shift_concrete"]


class CreateExtra(BaseModel):
    model_config = ConfigDict(extra="forbid")
    extra: ExtraKind
    slot: int = Field(strict=True, ge=1, le=3)
    start: date
    days: int = Field(strict=True, ge=1)
    crew_id: uuid.UUID | None = None
    comment: str = Field(default="", max_length=255)
    version: datetime


class ExtraOption(BaseModel):
    extra: ExtraKind
    slot: int | None
    crews: dict[uuid.UUID, str]


def extra_blocks(f, kind):
    if kind in SHIFT_KINDS:
        return shift_blocks(f, kind)
    if kind == "dop_concrete":
        return [
            ExtraFields(
                f.dop_concrete_date,
                f.dop_concrete_days,
                f.dop_concrete_partner,
                f.dop_concrete_comment,
            )
        ]
    return [
        ExtraFields(*ids)
        for ids in zip(f.dop_date, f.dop_days, f.dop_crew, f.dop_comment, strict=True)
    ]


def first_slot(raw, f, kind):
    occupied = {
        int(field["field_id"])
        for field in raw or []
        for entry in field.get("values") or []
        if entry.get("value") not in (None, "") or entry.get("enum_id") is not None
    }
    for number, block in enumerate(extra_blocks(f, kind), 1):
        if occupied.isdisjoint(block):
            return number
    return None


MAIN_FOR_EXTRA = {"dop_mount": "mount", "dop_concrete": "concrete", **SHIFT_KINDS}


def main_works(raw, f, excluded):
    return {
        draft.kind: draft
        for draft in build_works({"custom_fields_values": raw}, f, excluded)
        if draft.kind in MAIN_FOR_EXTRA.values() and not draft.flags
    }


def require_main(works, extra):
    if MAIN_FOR_EXTRA[extra] not in works:
        kind = "по монтажу" if MAIN_FOR_EXTRA[extra] == "mount" else "по бетону"
        raise HTTPException(409, f"В сделке нет основной работы {kind} с датой и длительностью")


def extra_options(db, user, work, deal):
    if (
        not can_edit_gantt(user)
        or work.kind not in ("mount", "concrete")
        or work.removed_at
        or work.flags
        or deal.deleted_at
        or not deal.amo_updated_at
    ):
        return None
    if os.getenv("GANTT_OWNER_MOVES") == "proxy":
        if not writer_ready():
            return None
    elif work.lead_id not in allowed_ids() or user.effective_role not in ("admin", "superadmin"):
        return None
    f = GanttSettings(_env_file=None).fields
    settings = db.get(GanttSettingsRow, 1)
    excluded = settings.no_concrete_values if settings else []
    mains = main_works(deal.raw, f, excluded)
    choices = destinations(db, f, excluded)
    crews = db.scalars(select(GanttCrew).order_by(GanttCrew.name)).all()
    options = []
    for kind, main in MAIN_FOR_EXTRA.items():
        if main not in mains:
            continue
        slot = first_slot(deal.raw, f, kind)
        if slot is None:
            options.append(ExtraOption(extra=kind, slot=None, crews={}))
        else:
            field = extra_blocks(f, kind)[slot - 1].crew
            options.append(
                ExtraOption(
                    extra=kind,
                    slot=slot,
                    crews={c.id: c.name for c in crews if (field, c.id) in choices},
                )
            )
    return options


def allowed_ids():
    if os.getenv("GANTT_MOVES_ENABLED") != "1":
        return set()
    return {int(v) for v in os.getenv("GANTT_MOVE_TEST_IDS", "").split(",") if v.isdecimal()}


def move_fields(w, f):
    if w.kind == "mount" and w.seq == 0:
        return f.mount_plan, f.mount_days, f.crew
    if w.kind == "concrete" and w.seq == 0:
        return f.concrete_start, f.concrete_days, f.concrete_partner
    if w.kind in SHIFT_KINDS and 1 <= w.seq <= 2:
        block = shift_blocks(f, w.kind)[w.seq - 1]
        return block.date, block.days, None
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
        if w.kind in SHIFT_KINDS:
            bar.move_crew_ids = [source.id]
            bar.movable = True
            continue
        bar.move_crew_ids = [c.id for c in crews if (field, c.id) in choices]
        if source.kind == "plan" and w.crew_id is None and w.crew_enum_id is None:
            bar.move_crew_ids.append(source.id)
        bar.movable = bool(bar.move_crew_ids)


def move_work(
    work_id: uuid.UUID,
    body: Move | ResizeDays | ResizeEnd | CreateExtra,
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
    creating = isinstance(body, CreateExtra)
    if creating:
        if w.kind not in ("mount", "concrete"):
            raise HTTPException(422, "Откройте основную работу")
        require_main(main_works(deal.raw, f, excluded), body.extra)
        if first_slot(deal.raw, f, body.extra) != body.slot:
            raise HTTPException(409, "Список допработ изменился. Обновите сделку")
        start, days, crew_id, enum = body.start, body.days, body.crew_id, None
        if body.extra in SHIFT_KINDS:
            if crew_id is not None:
                raise HTTPException(422, "Перенос наследует бригаду основной работы")
            parent = db.scalar(
                select(GanttWork).filter_by(
                    lead_id=lead_id, kind=SHIFT_KINDS[body.extra], seq=0, removed_at=None
                )
            )
            if not parent or parent.flags:
                raise HTTPException(409, "Основная работа изменилась. Обновите сделку")
            crew_id, enum = parent.crew_id, parent.crew_enum_id
        elif crew_id:
            field = extra_blocks(f, body.extra)[body.slot - 1].crew
            enum = destinations(db, f, excluded).get((field, crew_id))
            if enum is None:
                raise HTTPException(422, "Бригада недоступна для этой допработы")
    elif isinstance(body, Move):
        start = body.start
        target = db.get(GanttCrew, body.crew_id)
        if w.kind in SHIFT_KINDS and crew_id is not None:
            if body.crew_id != crew_id:
                raise HTTPException(422, "Перенос наследует бригаду основной работы")
        elif target and target.kind == "plan":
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
            if creating:
                fresh = create_extra(client, deal, w, body, enum, cfg, excluded, audit)
            else:
                fresh = transfer(client, w, deal, start, enum, cfg, days, audit)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, OverflowError) as exc:
        logger.warning("Gantt preflight work=%s error=%s", work_id, type(exc).__name__)
        raise HTTPException(
            502, "Не удалось прочитать данные amoCRM. Изменение не отправлено."
        ) from None
    apply_lead(db, fresh, cfg, excluded, datetime.now(timezone.utc))
    if creating:
        w = db.scalar(
            select(GanttWork).filter_by(
                lead_id=lead_id,
                kind=body.extra,
                seq=0 if body.extra == "dop_concrete" else body.slot,
            )
        )
    if not w or w.removed_at or w.start_date != start or w.crew_id != crew_id or w.days != days:
        raise HTTPException(409, "Проверьте работу в CRM и обновите Гант")
    audit.confirm()
    db.commit()
    return {"ok": True}


def transfer(client, w, deal, start, enum, cfg, days=None, audit=None):
    days = w.days if days is None else days
    path = f"/api/v4/leads/{w.lead_id}"
    f = cfg.fields

    day_field, duration_field, crew_field = move_fields(w, f)
    if w.kind in SHIFT_KINDS:
        crew_field = f.crew if w.kind == "shift_mount" else f.concrete_partner
        if enum != w.crew_enum_id:
            raise HTTPException(422, "Для переноса нельзя менять бригаду")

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
    if enum != previous and w.kind not in SHIFT_KINDS:
        fields.append({"field_id": crew_field, "values": [{"enum_id": enum}]})
    if days != w.days:
        # amoCRM custom_fields_values uses a string for both numeric and text.
        fields.append({"field_id": duration_field, "values": [{"value": str(days)}]})
    fresh, day, crew = patch_and_read(
        client, path, w.lead_id, lead, fields, audit, lambda: read(days)
    )
    if (day, crew) != (start, enum):
        raise HTTPException(409, "Изменение не совпало с данными amoCRM. Проверьте сделку.")
    return fresh


def create_extra(client, deal, w, body, enum, cfg, excluded, audit):
    path = f"/api/v4/leads/{deal.lead_id}"
    f = cfg.fields

    def read():
        lead = client.get(path).raise_for_status().json()
        if (
            lead["id"] != deal.lead_id
            or lead.get("is_deleted")
            or lead.get("pipeline_id") not in cfg.pipeline_ids
            or not isinstance(lead.get("custom_fields_values"), list)
        ):
            raise HTTPException(409, "Проверьте сделку в amoCRM")
        return lead

    lead = read()
    if (
        not deal.amo_updated_at
        or int(deal.amo_updated_at.timestamp()) != lead.get("updated_at")
        or first_slot(lead["custom_fields_values"], f, body.extra) != body.slot
    ):
        raise HTTPException(409, "Данные допработ изменились. Обновите сделку")
    mains = main_works(lead["custom_fields_values"], f, excluded)
    require_main(mains, body.extra)
    source = mains.get(w.kind)
    if not source or (source.start_date, source.days, source.crew_enum_id) != (
        w.start_date,
        w.days,
        w.crew_enum_id,
    ):
        raise HTTPException(409, "Основная работа изменилась. Обновите сделку")
    day, duration, crew, comment_field = extra_blocks(f, body.extra)[body.slot - 1]
    stamp = int(datetime.combine(body.start, time(12), ZONE).timestamp())
    fields = [
        {"field_id": day, "values": [{"value": stamp}]},
        {"field_id": duration, "values": [{"value": str(body.days)}]},
    ]
    if body.extra in SHIFT_KINDS:
        parent = mains[SHIFT_KINDS[body.extra]]
        if enum != parent.crew_enum_id:
            raise HTTPException(409, "Бригада изменилась. Обновите сделку")
        crew = parent.crew_field_id
    elif enum is not None:
        fields.append({"field_id": crew, "values": [{"enum_id": enum}]})

    comment = body.comment.strip()
    if comment:
        fields.append({"field_id": comment_field, "values": [{"value": comment}]})

    def verify():
        fresh = read()
        values = _Values(fresh)
        if comment and values.text(comment_field) != decode_html(comment):
            raise HTTPException(409, "Комментарий не подтверждён. Проверьте сделку в amoCRM")
        if (values.day(day), parse_days(values.raw(duration)), values.select(crew)[1]) != (
            body.start,
            body.days,
            enum,
        ):
            raise HTTPException(409, "Допработа не подтверждена. Проверьте сделку в amoCRM")
        return fresh

    return patch_and_read(client, path, deal.lead_id, lead, fields, audit, verify)


def patch_and_read(client, path, lead_id, lead, fields, audit, readback):
    if audit:
        audit.start(lead, fields)
    stage = "patch"
    try:
        client.patch(path, json={"custom_fields_values": fields}).raise_for_status()
        stage = "readback"
        result = readback()
    except (httpx.HTTPError, ValueError, KeyError, TypeError, OverflowError) as exc:
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        logger.warning(
            "Gantt %s lead=%s fields=%s status=%s error=%s",
            stage,
            lead_id,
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
    return result
