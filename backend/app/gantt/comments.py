"""Live deal comments shared by all works, ADR-0089."""

import os
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.cookies import CSRF_HEADER, SESSION_COOKIE
from app.core.database import get_db
from app.gantt.access import require_gantt_edit, require_gantt_view
from app.gantt.config import PIPELINE_IDS, GanttSettings, _is_amo_url
from app.gantt.history import COMMENTS, Attempt
from app.gantt.models import GanttDeal, GanttSettingsRow, GanttWork
from app.gantt.moves import writer_client
from app.gantt.rules import _Values
from app.gantt.store import apply_lead

router = APIRouter(dependencies=[Depends(require_gantt_view)])
Key = Literal["permit", "mount", "concrete"]
FIELDS: dict[Key, int] = COMMENTS
PATH = "/works/{work_id}/comments"
REFRESH_PATH = "/works/{work_id}/refresh"


class Comments(BaseModel):
    permit: str
    mount: str
    concrete: str


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    before: str
    after: str


class Changes(BaseModel):
    model_config = ConfigDict(extra="forbid")
    changes: dict[Key, Edit] = Field(min_length=1, max_length=3)


def _forward(request: Request, work_id: UUID, body: Changes | None) -> Comments:
    try:
        with writer_client() as client:
            client.cookies.set(SESSION_COOKIE, request.cookies[SESSION_COOKIE])
            path = PATH.format(work_id=work_id)
            if body is None:
                result = client.get(path)
            else:
                result = client.patch(
                    path,
                    json=body.model_dump(),
                    headers={CSRF_HEADER: request.headers[CSRF_HEADER]},
                )
            if result.status_code in (401, 403, 404, 409, 422, 502, 503):
                raise HTTPException(result.status_code, result.json()["detail"])
            result.raise_for_status()
            return Comments.model_validate(result.json())
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        raise HTTPException(502, "Нет ответа сервиса. Проверьте комментарии в amoCRM.") from None


def _read(client, path, lead_id):
    lead = client.get(path).raise_for_status().json()
    if (
        lead.get("id") != lead_id
        or lead.get("is_deleted")
        or lead.get("pipeline_id") not in PIPELINE_IDS
    ):
        raise HTTPException(409, "Сделка больше недоступна в Ганте.")
    values = _Values(lead)
    return lead, {
        key: str(values.raw(fid) or "").replace("\r\n", "\n") for key, fid in FIELDS.items()
    }


def _exchange(client, lead_id, body, audit=None):
    if str(client.get("/api/v4/account").raise_for_status().json().get("id")) != "32002014":
        raise HTTPException(503, "Неверный аккаунт amoCRM")
    path = f"/api/v4/leads/{lead_id}"
    lead, current = _read(client, path, lead_id)
    if body is None:
        return lead, Comments(**current)
    patch = []
    for key, edit in body.changes.items():
        if key == "permit" and ("\n" in edit.after or "\r" in edit.after):
            raise HTTPException(422, "Комментарий Permit должен занимать одну строку.")
        if current[key] == edit.after:
            continue
        if current[key] != edit.before:
            raise HTTPException(409, "Комментарий уже изменили в amoCRM. Обновите данные.")
        patch.append(
            {"field_id": FIELDS[key], "values": [{"value": edit.after}] if edit.after else None}
        )
    if patch:
        if audit:
            audit.start(lead, patch)
        try:
            client.patch(path, json={"custom_fields_values": patch}).raise_for_status()
        except httpx.HTTPStatusError as exc:
            if audit and exc.response.status_code in (400, 401, 403, 404, 422, 429):
                audit.reject()
            raise
        lead, current = _read(client, path, lead_id)
        if any(current[k] != edit.after for k, edit in body.changes.items()):
            raise HTTPException(409, "Запись не подтверждена. Проверьте комментарии в amoCRM.")
    return lead, Comments(**current)


def _handle(work_id, request, db, body=None, user=None, *, refresh=False):
    mode = os.getenv("GANTT_OWNER_MOVES")
    if mode == "proxy":
        return _forward(request, work_id, body)
    if mode != "writer":
        raise HTTPException(503, "Сервис комментариев отключён.")
    url = os.getenv("MEASUREMENTS_AMO_BASE_URL", "")
    token = os.getenv("MEASUREMENTS_AMO_ACCESS_TOKEN")
    if not token or not _is_amo_url(url):
        raise HTTPException(503, "Интеграция amoCRM не настроена.")
    query = (
        select(GanttDeal)
        .join(GanttWork, GanttWork.lead_id == GanttDeal.lead_id)
        .where(
            GanttWork.id == work_id,
            GanttWork.removed_at.is_(None),
            GanttDeal.deleted_at.is_(None),
            GanttDeal.pipeline_id.in_(PIPELINE_IDS),
        )
    )
    deal = db.scalar(query.with_for_update(of=GanttDeal) if body or refresh else query)
    if not deal:
        raise HTTPException(404, "Работа недоступна.")
    try:
        with httpx.Client(
            base_url=url, headers={"Authorization": "Bearer " + token}, timeout=8, trust_env=False
        ) as client:
            audit = Attempt(db, user, deal) if body else None
            lead, comments = _exchange(client, deal.lead_id, body, audit)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(
            502,
            "Не удалось загрузить сделку из amoCRM."
            if refresh
            else "Не удалось подтвердить данные. Проверьте комментарии в amoCRM.",
        ) from None
    if body or refresh:
        settings = db.get(GanttSettingsRow, 1)
        apply_lead(
            db,
            lead,
            GanttSettings(_env_file=None),
            settings.no_concrete_values if settings else [],
            datetime.now(timezone.utc),
        )
        if audit:
            audit.confirm()
        db.commit()
    return comments


@router.post(REFRESH_PATH, dependencies=[Depends(require_gantt_edit)])
def refresh_work(work_id: UUID, request: Request, db: Session = Depends(get_db)):
    if os.getenv("GANTT_OWNER_MOVES") == "proxy":
        try:
            with writer_client() as client:
                client.cookies.set(SESSION_COOKIE, request.cookies[SESSION_COOKIE])
                result = client.post(
                    REFRESH_PATH.format(work_id=work_id),
                    headers={CSRF_HEADER: request.headers[CSRF_HEADER]},
                )
                if result.status_code in (401, 403, 404, 409, 422, 502, 503):
                    raise HTTPException(result.status_code, result.json()["detail"])
                result.raise_for_status()
                if result.json() == {"ok": True}:
                    return {"ok": True}
        except (httpx.HTTPError, KeyError, ValueError, TypeError):
            pass
        raise HTTPException(502, "Не удалось обновить сделку из amoCRM.")
    _handle(work_id, request, db, refresh=True)
    return {"ok": True}


@router.get(PATH)
def read_comments(
    work_id: UUID, request: Request, response: Response, db: Session = Depends(get_db)
) -> Comments:
    response.headers["Cache-Control"] = "no-store"
    return _handle(work_id, request, db)


@router.patch(PATH)
def save_comments(
    work_id: UUID,
    body: Changes,
    request: Request,
    db: Session = Depends(get_db),
    user=Depends(require_gantt_edit),
) -> Comments:
    return _handle(work_id, request, db, body, user)
