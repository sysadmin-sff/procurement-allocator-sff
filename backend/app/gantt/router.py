"""Read-only gantt API (ADR-0065, design §8.1)."""

import uuid
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import Text, func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.gantt.access import require_gantt_admin, require_gantt_view
from app.gantt.comments import router as comments_router
from app.gantt.config import ZONE
from app.gantt.history_api import history
from app.gantt.layout import Period
from app.gantt.models import (
    GanttCrew,
    GanttDeal,
    GanttSettingsRow,
    GanttSyncLog,
    GanttSyncState,
    GanttWork,
)
from app.gantt.moves import ExtraOption, configure_moves, extra_options, move_work
from app.gantt.payments import router as payments_router
from app.gantt.statuses import resolve_group
from app.gantt.timeline import (
    TimelineOut,
    TimelineParams,
    deal_url,
    finish_of,
    flagged_works,
    load_groups,
    load_timeline,
    missing_amo_fields,
    new_statuses,
    responsible_name,
    work_label,
)
from app.measurements.models import MeasurementsAmoUser, MeasurementsPipelineStatus

router = APIRouter(
    prefix="/gantt",
    tags=["gantt"],
    dependencies=[Depends(require_gantt_view)],
)


router.include_router(payments_router)
router.add_api_route("/history", history, methods=["GET"])


def today_new_york() -> date:
    return datetime.now(ZONE).date()


class GanttAccessOut(BaseModel):
    access: bool


class DealStatusOut(BaseModel):
    label: str | None
    bg: str
    fg: str


class WorkCardOut(BaseModel):
    responsible_name: str
    mount_status: DealStatusOut
    concrete_status: DealStatusOut
    extra_options: list[ExtraOption] | None
    version: datetime
    work_id: uuid.UUID
    lead_id: int
    label: str
    kind: str
    start: date | None
    finish: date | None
    days: int | None
    status: str | None
    group_name: str
    bg: str
    fg: str
    comment: str | None
    materials_status: str | None
    deal_name: str | None
    deal_number: str | None
    stage: str | None
    region: str | None
    crew_name: str | None
    flags: list[str]
    deal_url: str


class ProblemWorkOut(BaseModel):
    work_id: uuid.UUID
    lead_id: int
    label: str
    kind: str
    flags: list[str]
    deal_url: str


class ProblemCrewOut(BaseModel):
    id: uuid.UUID
    name: str


class ProblemsOut(BaseModel):
    works: list[ProblemWorkOut]
    crews_needs_review: list[ProblemCrewOut]
    new_statuses: list[str]
    missing_fields: list[str]
    """Configured amo fields not found (or not a select any more): works that
    depend on them may be missing from the gantt."""


class StreamOut(BaseModel):
    stream: str
    watermark_at: datetime | None
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    last_status: str | None
    last_http_status: int | None
    consecutive_failures: int
    heartbeat_at: datetime | None
    counters: dict[str, int]


class SyncLogOut(BaseModel):
    started_at: datetime
    source: str
    result: str
    duration_ms: int
    leads_seen: int
    works_changed: int
    error_class: str | None


class GanttStatusOut(BaseModel):
    last_sync_at: datetime | None
    streams: list[StreamOut]
    recent: list[SyncLogOut]


@router.get("/revision")
def revision(db: Session = Depends(get_db)):
    poll = select(GanttSyncState.last_success_at).where(GanttSyncState.stream == "poll")
    stamp, calendar = db.execute(
        select(poll.scalar_subquery(), func.hashtext(GanttSettingsRow.days_off.cast(Text))).where(
            GanttSettingsRow.id == 1
        )
    ).one()
    return {"revision": f"{stamp}|{calendar}"}


@router.get("/access", response_model=GanttAccessOut)
def get_access() -> GanttAccessOut:
    """Reaching this body already means access: the router dependency has passed."""
    return GanttAccessOut(access=True)


@router.get("/timeline", response_model=TimelineOut)
def get_timeline(
    period: Period = "month",
    anchor: date | None = None,
    section_id: list[uuid.UUID] = Query(default=[]),
    crew_id: list[uuid.UUID] = Query(default=[]),
    group_id: list[uuid.UUID] = Query(default=[]),
    region: list[str] = Query(default=[]),
    responsible_id: int | None = Query(default=None, ge=0),
    work_type: Literal["all", "main", "dop"] = "all",
    include_hidden: bool = False,
    user=Depends(require_gantt_view),
    db: Session = Depends(get_db),
) -> TimelineOut:
    params = TimelineParams(
        period=period,
        anchor=anchor,
        section_ids=section_id,
        crew_ids=crew_id,
        group_ids=group_id,
        regions=region,
        responsible_id=responsible_id,
        work_type=work_type,
        include_hidden=include_hidden,
    )
    result = load_timeline(db, params, today_new_york())
    configure_moves(db, result, user)
    return result


router.add_api_route("/works/{work_id}/move", move_work, methods=["POST"])


@router.get("/works/{work_id}", response_model=WorkCardOut)
def get_work(
    work_id: uuid.UUID, db: Session = Depends(get_db), user=Depends(require_gantt_view)
) -> WorkCardOut:
    work = db.get(GanttWork, work_id)
    deal = db.get(GanttDeal, work.lead_id) if work else None
    if work is None or deal is None:
        raise HTTPException(status_code=404, detail="Work not found")
    groups = load_groups(db)

    def deal_status(label: str | None) -> DealStatusOut:
        colors = resolve_group(label, groups)
        return DealStatusOut(label=label, bg=colors.bg, fg=colors.fg)

    group = resolve_group(work.status_text, groups)
    crew = db.get(GanttCrew, work.crew_id) if work.crew_id else None
    stage = db.get(MeasurementsPipelineStatus, (deal.pipeline_id, deal.status_id))
    complete = work.start_date is not None and work.days is not None
    owner = (
        db.get(MeasurementsAmoUser, deal.responsible_user_id) if deal.responsible_user_id else None
    )
    return WorkCardOut(
        responsible_name=responsible_name(deal.responsible_user_id, owner.name if owner else None),
        mount_status=deal_status(deal.mount_status_text),
        concrete_status=deal_status(deal.concrete_status_text),
        version=work.updated_at,
        extra_options=extra_options(db, user, work, deal),
        work_id=work.id,
        lead_id=deal.lead_id,
        label=work_label(work, deal),
        kind=work.kind,
        start=work.start_date,
        finish=finish_of(work) if complete else None,
        days=work.days,
        status=work.status_text,
        group_name=group.name,
        bg=group.bg,
        fg=group.fg,
        comment=work.comment,
        materials_status=deal.materials_status if work.kind == "mount" else None,
        deal_name=deal.name,
        deal_number=deal.deal_number,
        stage=f"{stage.pipeline_name} › {stage.status_name}" if stage else None,
        region=deal.region,
        crew_name=crew.name if crew else None,
        flags=list(work.flags),
        deal_url=deal_url(deal.lead_id),
    )


@router.get("/problems", response_model=ProblemsOut)
def get_problems(db: Session = Depends(get_db)) -> ProblemsOut:
    crews = db.scalars(
        select(GanttCrew).where(GanttCrew.needs_review.is_(True)).order_by(GanttCrew.name)
    ).all()
    return ProblemsOut(
        works=[
            ProblemWorkOut(
                work_id=work.id,
                lead_id=deal.lead_id,
                label=work_label(work, deal),
                kind=work.kind,
                flags=list(work.flags),
                deal_url=deal_url(deal.lead_id),
            )
            for work, deal in flagged_works(db)
        ],
        crews_needs_review=[ProblemCrewOut(id=c.id, name=c.name) for c in crews],
        new_statuses=new_statuses(db, load_groups(db)),
        missing_fields=missing_amo_fields(db),
    )


@router.get("/status", dependencies=[Depends(require_gantt_admin)], response_model=GanttStatusOut)
def get_status(db: Session = Depends(get_db)) -> GanttStatusOut:
    streams = db.scalars(select(GanttSyncState).order_by(GanttSyncState.stream)).all()
    poll = db.get(GanttSyncState, "poll")
    recent = db.scalars(select(GanttSyncLog).order_by(GanttSyncLog.started_at.desc()).limit(50))
    return GanttStatusOut(
        last_sync_at=poll.last_success_at if poll else None,
        streams=[
            StreamOut(
                stream=s.stream,
                watermark_at=s.watermark_at,
                last_attempt_at=s.last_attempt_at,
                last_success_at=s.last_success_at,
                last_status=s.last_status,
                last_http_status=s.last_http_status,
                consecutive_failures=s.consecutive_failures,
                heartbeat_at=s.heartbeat_at,
                counters={k: v for k, v in (s.counters or {}).items() if isinstance(v, int)},
            )
            for s in streams
        ],
        recent=[SyncLogOut.model_validate(log, from_attributes=True) for log in recent],
    )


router.include_router(comments_router)
