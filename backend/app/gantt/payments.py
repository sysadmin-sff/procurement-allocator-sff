"""Payment schedule, ADR-0110."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import require_role
from app.core.database import get_db
from app.gantt.config import LEAD_URL_TEMPLATE, PIPELINE_IDS, ZONE
from app.gantt.models import GanttDeal, GanttWork
from app.gantt.timeline import finish_of, responsible_options

router = APIRouter(prefix="/payments", dependencies=[Depends(require_role("superadmin"))])


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: Literal["comment", "method1", "method2", "method3"]
    before: str = Field(max_length=4000)
    after: str = Field(max_length=4000)


SCHEDULED = (
    GanttDeal.deleted_at.is_(None),
    GanttDeal.status_id.is_distinct_from(143),  # Closed and lost in amoCRM.
    GanttDeal.pipeline_id.in_(PIPELINE_IDS),
    GanttWork.removed_at.is_(None),
    GanttWork.kind.in_(("mount", "concrete")),
    GanttWork.start_date.is_not(None),
)


@router.get("")
def schedule(db: Session = Depends(get_db)):
    rows = {}
    unknown_end = set()
    query = (
        select(
            GanttDeal.lead_id,
            GanttDeal.deal_number,
            GanttDeal.name,
            GanttDeal.payment_amounts,
            GanttDeal.payment_notes,
            GanttDeal.payment_statuses,
            GanttDeal.responsible_user_id,
            GanttWork,
        )
        .join(GanttWork, GanttWork.lead_id == GanttDeal.lead_id)
        .where(*SCHEDULED)
        .order_by(GanttWork.start_date.desc(), GanttDeal.lead_id)
    )
    for lead_id, number, name, amounts, notes, statuses, owner, work in db.execute(query):
        if lead_id not in rows:
            rows[lead_id] = dict(
                lead_id=lead_id,
                number=number or str(lead_id),
                name=name,
                url=LEAD_URL_TEMPLATE.format(lead_id=lead_id),
                amounts=amounts,
                statuses=statuses or {},
                responsible_id=owner or 0,
                notes=notes or {},
                concrete=None,
                mount=None,
                end=None,
            )
        row = rows[lead_id]
        row[work.kind] = work.start_date
        last_day = finish_of(work) if work.days else work.start_date
        row["archived"] = row.get("archived", True) and last_day.year < 2026
        if work.days:
            row["end"] = max(row["end"] or work.start_date, finish_of(work))
        else:
            unknown_end.add(lead_id)
    for lead_id in unknown_end:
        rows[lead_id]["end"] = None
    names = {
        o.id: o.name for o in responsible_options(db, {r["responsible_id"] for r in rows.values()})
    }
    for row in rows.values():
        row["responsible"] = names[row["responsible_id"]]
        row["fully_paid"] = bool(row["amounts"]) and all(
            row["statuses"].get(slot) == "paid" for slot in row["amounts"]
        )
    today = datetime.now(ZONE).date()

    def priority(row):
        states = row["statuses"].values()
        group = 0 if "waiting" in states else 1 if {"unpaid", "unset"}.intersection(states) else 2
        if row["fully_paid"]:
            group = 3
        distance = min(
            abs((day - today).days) for day in (row["mount"], row["concrete"], row["end"]) if day
        )
        return group, distance, row["lead_id"]

    return sorted(rows.values(), key=priority)


@router.patch("/{lead_id}", status_code=204)
def edit(lead_id: int, change: Edit, db: Session = Depends(get_db)):
    value = change.after.strip()
    if change.field != "comment" and len(value) > 80:
        raise HTTPException(422, "Способ оплаты длиннее 80 символов")
    deal = db.scalar(
        select(GanttDeal)
        .join(GanttWork, GanttWork.lead_id == GanttDeal.lead_id)
        .where(GanttDeal.lead_id == lead_id, *SCHEDULED)
        .with_for_update(of=GanttDeal)
        .execution_options(populate_existing=True)
    )
    if not deal:
        raise HTTPException(404, "Сделки нет в расписании")
    notes = deal.payment_notes or {}
    if notes.get(change.field, "") != change.before:
        raise HTTPException(409, "Поле изменено другим пользователем. Обновите расписание.")
    deal.payment_notes = {**notes, change.field: value}
    db.commit()
    return Response(status_code=204)
