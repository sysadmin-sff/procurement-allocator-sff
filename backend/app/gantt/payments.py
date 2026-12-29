"""Payment schedule, ADR-0110."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.auth.dependencies import payment_pm_id
from app.core.database import get_db
from app.gantt.access import require_gantt_view
from app.gantt.config import LEAD_URL_TEMPLATE, PIPELINE_IDS, ZONE
from app.gantt.models import GanttDeal, GanttSyncState, GanttWork
from app.gantt.payment_pm import ADMINS
from app.gantt.payment_report import Sort, Tab, positive_slots, report
from app.gantt.timeline import finish_of, responsible_options
from app.models import User


def require_payments(user: User = Depends(require_gantt_view)) -> int | None:
    if user.effective_role in ("admin", "superadmin"):
        return None
    pm = payment_pm_id(user)
    if pm is None:
        raise HTTPException(403, "Нет доступа к расписанию оплат")
    return pm


PaymentScope = Annotated[int | None, Depends(require_payments)]
router = APIRouter(prefix="/payments", dependencies=[Depends(require_payments)])


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: str = Field(pattern=r"^(comment|(method|plan|paid)[1-5])$")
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


def scheduled_for(pm: int | None):
    if pm is None:
        return SCHEDULED
    # ADR-0120: consult the previous PM only while an administrator owns the lead.
    assigned = or_(
        GanttDeal.responsible_user_id == pm,
        and_(
            GanttDeal.responsible_user_id.in_(ADMINS),
            GanttDeal.payment_notes["_pm"].astext == str(pm),
        ),
    )
    return (*SCHEDULED, assigned)


@router.get("")
def schedule(db: Session = Depends(get_db), pm: PaymentScope = None):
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
        .where(*scheduled_for(pm))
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
                notes={k: v for k, v in (notes or {}).items() if not k.startswith("_")},
                previous_pm=int((notes or {}).get("_pm", 0)),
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
        o.id: o.name
        for o in responsible_options(
            db, {r[k] for r in rows.values() for k in ("responsible_id", "previous_pm")}
        )
    }
    for row in rows.values():
        if row["finish"]:
            row["end"] = row["finish"]
        elif not row["mount"] and row["concrete_end"]:
            row["end"] = row["concrete_end"]
        row["archived"] = (
            max(d for d in (row["mount"], row["concrete"], row["end"]) if d).year < 2026
        )
        previous_pm = row.pop("previous_pm")
        if row["responsible_id"] in ADMINS:
            row["crm_owner"] = names[row["responsible_id"]]
            row["responsible_id"] = previous_pm
        row["responsible"] = (
            names[row["responsible_id"]] if row["responsible_id"] else "PM не определён"
        )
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
    pm: PaymentScope = None,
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
    if pm is not None and owner not in (None, pm):
        raise HTTPException(403, "Можно выбрать только свои сделки")
    data = report(
        schedule(db, pm),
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
def edit(lead_id: int, change: Edit, pm: PaymentScope, db: Session = Depends(get_db)):
    value = change.after.strip()
    if change.field.startswith("method") and len(value) > 80:
        raise HTTPException(422, "Способ оплаты длиннее 80 символов")
    deal = db.scalar(
        select(GanttDeal)
        .join(GanttWork, GanttWork.lead_id == GanttDeal.lead_id)
        .where(GanttDeal.lead_id == lead_id, *scheduled_for(pm))
        .with_for_update(of=GanttDeal)
        .execution_options(populate_existing=True)
    )
    if not deal:
        raise HTTPException(404, "Сделки нет в расписании")
    if change.field.startswith(("plan", "paid")):
        slot = change.field[-1]
        amount = (deal.payment_amounts or {}).get(slot)
        if not amount or not positive_slots({slot: amount}):
            raise HTTPException(409, "У чека больше нет суммы. Обновите расписание.")
        paid = (deal.payment_statuses or {}).get(slot) == "paid"
        if paid != change.field.startswith("paid"):
            raise HTTPException(409, "Статус чека изменился. Обновите расписание.")
        if value:
            try:
                day = date.fromisoformat(value)
            except ValueError:
                raise HTTPException(422, "Проверьте дату платежа") from None
            if day.isoformat() != value or (paid and day > datetime.now(ZONE).date()):
                raise HTTPException(422, "Проверьте дату. Поступление не может быть в будущем.")
    notes = deal.payment_notes or {}
    if notes.get(change.field, "") != change.before:
        raise HTTPException(409, "Поле изменено другим пользователем. Обновите расписание.")
    deal.payment_notes = {**notes, change.field: value}
    db.commit()
    return Response(status_code=204)
