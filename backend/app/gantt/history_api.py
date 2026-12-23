from datetime import date, datetime, time, timedelta
from typing import Literal
from uuid import UUID

from fastapi import Depends, HTTPException, Query, Response
from sqlalchemy import select

from app.core.database import get_db
from app.gantt.access import require_gantt_edit
from app.gantt.config import ZONE
from app.gantt.history import WORKS
from app.gantt.models import GanttHistory, GanttHistoryCursor, GanttWork


def summarize(items):
    stats = {}
    for item in items:
        if item["state"] != "ok":
            continue
        key = item["actor"]
        line = stats.setdefault(
            key,
            dict(
                actor=key,
                name=item["name"],
                deals=set(),
                fields=0,
                earlier=0,
                later=0,
                crews=0,
                days=0,
                comments=0,
                assigned=0,
                cleared=0,
                saves=0,
                events=0,
                settings=0,
            ),
        )
        if item["lead_id"] is None:
            line["settings"] += 1
            continue
        line["deals"].add(item["lead_id"])
        line["saves" if item["source"] == "gantt" else "events"] += 1
        for d in item["changes"]:
            line["fields"] += 1
            if d["kind"] == "date":
                a, b = d["before"], d["after"]
                if not a or not b:
                    line["assigned" if b else "cleared"] += 1
                elif a != "Скрыто" and b != "Скрыто":
                    line["later" if b > a else "earlier"] += 1
            elif d["kind"] in ("crew", "days", "comment"):
                line[{"crew": "crews", "days": "days", "comment": "comments"}[d["kind"]]] += 1
    for line in stats.values():
        line["deals"] = len(line["deals"])
    return sorted(stats.values(), key=lambda line: -line["fields"])


def history(
    response: Response,
    user=Depends(require_gantt_edit),
    db=Depends(get_db),
    lead_id: int | None = Query(None, gt=0, le=9223372036854775807),
    work_id: UUID | None = None,
    start: date | None = None,
    end: date | None = None,
    period: Literal["today", "week", "month"] = "today",
    source: Literal["gantt", "amo"] | None = None,
    actor: str | None = None,
    kind: str | None = None,
    work: str | None = None,
    crew: str | None = None,
    number: str | None = None,
    page: int = Query(1, ge=1),
):
    response.headers["Cache-Control"] = "no-store"
    admin = user.effective_role in ("admin", "superadmin")
    if not admin and not lead_id:
        raise HTTPException(403, "Выберите сделку")
    if work_id:
        obj = db.get(GanttWork, work_id)
        if not obj or obj.lead_id != lead_id:
            raise HTTPException(404, "Работа не найдена")
        work = WORKS[obj.kind + (str(obj.seq) if obj.kind == "dop_mount" else "")]
    end = end or datetime.now(ZONE).date()
    if end.year < 2000 or end == date.max:
        raise HTTPException(422, "Проверьте дату")
    start = start or end - timedelta(days={"today": 0, "week": 6, "month": 29}[period])
    if not 0 <= (end - start).days <= 365:
        raise HTTPException(422, "Выберите период до 366 дней")
    query = select(GanttHistory).where(
        GanttHistory.at >= datetime.combine(start, time.min, ZONE),
        GanttHistory.at < datetime.combine(end + timedelta(days=1), time.min, ZONE),
        GanttHistory.state.in_(["ok", "pending"]),
    )
    if lead_id:
        query = query.where(GanttHistory.lead_id == lead_id)
    if number:
        query = query.where(
            (GanttHistory.number == number)
            | (
                GanttHistory.lead_id
                == (int(number) if number.isdecimal() and len(number) < 19 else -1)
            )
        )
    if source:
        query = query.where(GanttHistory.source == source)
    if actor:
        query = query.where(GanttHistory.actor == actor)
    items = []
    for row in db.scalars(query.order_by(GanttHistory.at.desc(), GanttHistory.id)):
        if crew and not any(
            d["kind"] == "crew"
            and crew.casefold() in f"{d['before'] or ''} {d['after'] or ''}".casefold()
            for d in row.changes
        ):
            continue
        changes = [
            d
            for d in row.changes
            if (not kind or d["kind"] == kind)
            and (not work or d["work"] == work or (work_id and d["work"] == "Сделка"))
        ]
        if changes:
            items.append(
                dict(
                    id=row.id,
                    at=row.at,
                    source=row.source,
                    name=row.name,
                    actor=row.actor,
                    lead_id=row.lead_id,
                    number=row.number,
                    changes=changes,
                    state=row.state,
                )
            )
    cursor = db.get(GanttHistoryCursor, 1)
    return dict(
        items=items[(page - 1) * 50 : page * 50],
        total=len(items),
        start=start,
        end=end,
        summary=summarize(items) if admin else None,
        works=list(WORKS.values()),
        since=cursor.since if cursor else None,
        until=cursor.until if cursor else None,
    )
