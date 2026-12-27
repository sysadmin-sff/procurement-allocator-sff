"""Payment schedule, ADR-0110."""

from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.gantt.access import require_gantt_admin
from app.gantt.config import LEAD_URL_TEMPLATE, PIPELINE_IDS, ZONE
from app.gantt.models import GanttDeal, GanttSyncState, GanttWork
from app.gantt.payment_report import Sort, Tab, positive_slots, report
from app.gantt.timeline import finish_of, responsible_options

router = APIRouter(prefix="/payments", dependencies=[Depends(require_gantt_admin)])


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: Literal["comment", "method1", "method2", "method3", "method4", "method5"]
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
            fields = dict(amounts or {})
            budget = fields.pop("budget", None)
            finish = fields.pop("finish", None)
            concrete_end = fields.pop("concrete_end", None)
            paid_in_full = fields.pop("paid_in_full", None) == "1"
            rows[lead_id] = dict(
                lead_id=lead_id,
                number=number or str(lead_id),
                name=name,
                url=LEAD_URL_TEMPLATE.format(lead_id=lead_id),
                amounts=fields if amounts is not None else None,
                budget=budget,
                paid_in_full=paid_in_full,
                finish=date.fromisoformat(finish) if finish else None,
                concrete_end=date.fromisoformat(concrete_end) if concrete_end else None,
                statuses=statuses or {},
                responsible_id=owner or 0,
                notes=notes or {},
                concrete=None,
                mount=None,
                end=None,
            )
        row = rows[lead_id]
        row[work.kind] = work.start_date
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
        if row["finish"]:
            row["end"] = row["finish"]
        elif not row["mount"] and row["concrete_end"]:
            row["end"] = row["concrete_end"]
        row["archived"] = (
            max(d for d in (row["mount"], row["concrete"], row["end"]) if d).year < 2026
        )
        row["responsible"] = names[row["responsible_id"]]
        slots = positive_slots(row["amounts"])
        row["fully_paid"] = bool(slots) and all(
            row["statuses"].get(slot) == "paid" for slot in slots
        )
    today = datetime.now(ZONE).date()

    def priority(row):
        states = [row["statuses"].get(slot) for slot in positive_slots(row["amounts"])]
        group = 0 if "waiting" in states else 1 if {"unpaid", "unset"}.intersection(states) else 2
        if row["fully_paid"]:
            group = 3
        distance = min(
            abs((day - today).days) for day in (row["mount"], row["concrete"], row["end"]) if day
        )
        return group, distance, row["lead_id"]

    return sorted(rows.values(), key=priority)


@router.get("/dashboard")
def dashboard(
    db: Session = Depends(get_db),
    period: int = Query(0, ge=0, le=2),
    tab: Tab = "all",
    owner: int | None = None,
    sort: Sort = "period",
    start: date | None = None,
    end: date | None = None,
    archive: bool = False,
    include_paid: bool = False,
    search: str = Query("", max_length=150),
):
    if (start is None) != (end is None) or (start and start > end):
        raise HTTPException(422, "Проверьте границы периода")
    data = report(
        schedule(db),
        datetime.now(ZONE).date(),
        period=period,
        tab=tab,
        owner=owner,
        sort=sort,
        start=start,
        end=end,
        archive=archive,
        include_paid=include_paid,
        search=search,
    )
    state = db.get(GanttSyncState, "poll")
    return {
        **data,
        "synced": state.last_success_at if state else None,
        "sync_error": not state or state.last_status not in ("ok", "running"),
    }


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
