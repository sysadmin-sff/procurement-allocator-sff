"""Builds the timeline response from the database (design §6.3, §8.1).

Everything the screen shows is computed here: ПЛАН substitution, status
groups and colours, filters, lanes and counters. The frontend only draws.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.gantt.config import LEAD_URL_TEMPLATE, PIPELINE_IDS
from app.gantt.layout import (
    LayoutCrew,
    LayoutWork,
    Period,
    build_layout,
    period_bounds,
    period_label,
)
from app.gantt.models import (
    GanttCrew,
    GanttDeal,
    GanttSection,
    GanttSettingsRow,
    GanttStatusGroup,
    GanttStatusGroupMember,
    GanttStatusValue,
    GanttSyncState,
    GanttWork,
)
from app.gantt.rules import norm_text
from app.gantt.statuses import GroupDef, resolve_group
from app.gantt.store import FIELD_MISSING_PREFIX
from app.measurements.models import MeasurementsAmoUser

WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
MAIN_KINDS = ("mount", "concrete")
PLAN_FOR_KIND = {
    "mount": "mount",
    "concrete": "concrete",
    "dop_concrete": "concrete",
    "dop_mount": "dop",
    "shift_mount": "dop",
    "shift_concrete": "concrete",
}
LABEL_SUFFIX = {"mount": "", "concrete": " бетон", "dop_concrete": " доп бетон"}


@dataclass
class TimelineParams:
    period: Period = "month"
    anchor: date | None = None
    section_ids: list[uuid.UUID] = field(default_factory=list)
    crew_ids: list[uuid.UUID] = field(default_factory=list)
    group_ids: list[uuid.UUID] = field(default_factory=list)
    regions: list[str] = field(default_factory=list)
    responsible_id: int | None = None
    work_type: Literal["all", "main", "dop"] = "all"
    include_hidden: bool = False


class PeriodOut(BaseModel):
    kind: str
    start: date
    end: date
    label: str


class DayOut(BaseModel):
    date: date
    day: int
    weekday: str
    is_weekend: bool
    is_day_off: bool
    is_today: bool


class BarOut(BaseModel):
    responsible_id: int | None
    deal_statuses: tuple[str | None, str | None]
    movable: bool = False
    resizable: bool = False
    move_crew_ids: list[uuid.UUID] = []
    version: datetime | None = None
    work_id: uuid.UUID
    lead_id: int
    label: str
    kind: str
    lane: int
    col_start: int
    col_end: int
    start: date
    finish: date
    days: int
    cut_left: bool
    cut_right: bool
    overlap: bool
    group_id: uuid.UUID
    bg: str
    fg: str
    status: str | None
    comment: str | None
    materials_status: str | None
    deal_url: str


class CrewOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    needs_review: bool
    lanes: int
    busy_days: int
    bars: list[BarOut]


class SectionOut(BaseModel):
    id: uuid.UUID | None
    """None is «Нет в справочнике»: crews without a section."""
    name: str
    crews: list[CrewOut]


class LegendOut(BaseModel):
    group_id: uuid.UUID
    name: str
    bg: str
    fg: str


class ResponsibleOut(BaseModel):
    id: int
    name: str


def responsible_name(user_id: int | None, name: str | None) -> str:
    if not user_id:
        return "Не указан"
    return name or f"amoCRM №{user_id}"


def responsible_options(db: Session, ids: set[int]) -> list[ResponsibleOut]:
    names = dict(
        db.execute(
            select(MeasurementsAmoUser.amo_user_id, MeasurementsAmoUser.name).where(
                MeasurementsAmoUser.amo_user_id.in_(ids)
            )
        ).all()
    )
    options = [ResponsibleOut(id=uid, name=responsible_name(uid, names.get(uid))) for uid in ids]
    return sorted(options, key=lambda o: (o.id == 0, o.name.casefold(), o.id))


class TimelineOut(BaseModel):
    responsibles: list[ResponsibleOut]
    period: PeriodOut
    days: list[DayOut]
    sections: list[SectionOut]
    per_day: list[int]
    period_crew_days: int
    legend: list[LegendOut]
    show_overlaps: bool
    regions: list[str]
    synced_at: datetime | None
    problems_count: int
    track_from: date


@dataclass
class ActiveWork:
    work: GanttWork
    deal: GanttDeal
    crew_id: uuid.UUID
    finish: date
    group: GroupDef


def work_label(work: GanttWork, deal: GanttDeal) -> str:
    base = deal.deal_number or str(deal.lead_id)
    if work.kind == "shift_mount":
        return f"{base} перенос {work.seq}"
    if work.kind == "shift_concrete":
        return f"{base} перенос бетон {work.seq}"
    suffix = f" доп {work.seq}" if work.kind == "dop_mount" else LABEL_SUFFIX[work.kind]
    return base + suffix


def deal_url(lead_id: int) -> str:
    return LEAD_URL_TEMPLATE.format(lead_id=lead_id)


def finish_of(work: GanttWork) -> date:
    return work.start_date + timedelta(days=work.days - 1)


TRACK_FROM_DEFAULT = date(2026, 10, 1)


def track_from_of(db: Session) -> date:
    row = db.get(GanttSettingsRow, 1)
    return row.track_from if row is not None else TRACK_FROM_DEFAULT


def is_tracked(work: GanttWork, track_from: date) -> bool:
    """False for a work that ended before tracking started. Without a date it cannot
    be judged and stays tracked; without valid days its start decides."""
    if work.start_date is None:
        return True
    if work.days is None or work.days < 1:
        return work.start_date >= track_from
    return finish_of(work) >= track_from


def load_groups(db: Session) -> list[GroupDef]:
    members: dict[uuid.UUID, set[str]] = defaultdict(set)
    for member in db.scalars(select(GanttStatusGroupMember)):
        members[member.group_id].add(member.status_norm)
    return [
        GroupDef(
            id=g.id,
            name=g.name,
            bg=g.bg,
            fg=g.fg,
            sort=g.sort,
            role=g.role,
            hide_on_gantt=g.hide_on_gantt,
            show_in_legend=g.show_in_legend,
            members=frozenset(members[g.id]),
        )
        for g in db.scalars(select(GanttStatusGroup).order_by(GanttStatusGroup.sort))
    ]


def _visible_deal_filter():
    return (
        GanttWork.removed_at.is_(None),
        GanttDeal.deleted_at.is_(None),
        GanttDeal.pipeline_id.in_(PIPELINE_IDS),
    )


def flagged_works(db: Session) -> list[tuple[GanttWork, GanttDeal]]:
    rows = db.execute(
        select(GanttWork, GanttDeal)
        .join(GanttDeal, GanttDeal.lead_id == GanttWork.lead_id)
        .where(*_visible_deal_filter(), func.jsonb_array_length(GanttWork.flags) > 0)
        .order_by(GanttWork.lead_id, GanttWork.kind, GanttWork.seq)
    ).all()
    track_from = track_from_of(db)
    return [(work, deal) for work, deal in rows if is_tracked(work, track_from)]


def new_statuses(db: Session, groups: list[GroupDef]) -> list[str]:
    known = set().union(*(group.members for group in groups)) if groups else set()
    labels = db.scalars(
        select(GanttStatusValue.label)
        .where(GanttStatusValue.missing_since.is_(None))
        .order_by(GanttStatusValue.field_id, GanttStatusValue.sort, GanttStatusValue.enum_id)
    ).all()
    seen: set[str] = set()
    out: list[str] = []
    for label in labels:
        key = norm_text(label)
        if key and key not in known and key not in seen:
            seen.add(key)
            out.append(label)
    return out


def missing_amo_fields(db: Session) -> list[str]:
    """Names of configured amo fields the last reference cycle did not find."""
    state = db.get(GanttSyncState, "reference")
    if state is None or state.last_status != "config_error":
        return []
    return sorted(
        key.removeprefix(FIELD_MISSING_PREFIX)
        for key in (state.counters or {})
        if key.startswith(FIELD_MISSING_PREFIX)
    )


def problems_count(db: Session, groups: list[GroupDef]) -> int:
    review = db.scalar(
        select(func.count()).select_from(GanttCrew).where(GanttCrew.needs_review.is_(True))
    )
    return (
        len(flagged_works(db))
        + review
        + len(new_statuses(db, groups))
        + len(missing_amo_fields(db))
    )


def _active_works(
    db: Session, groups: list[GroupDef], plan_ids: dict[str, uuid.UUID], track_from: date
) -> list[ActiveWork]:
    rows = db.execute(
        select(GanttWork, GanttDeal)
        .join(GanttDeal, GanttDeal.lead_id == GanttWork.lead_id)
        .where(
            *_visible_deal_filter(),
            GanttWork.start_date.is_not(None),
            GanttWork.days.is_not(None),
            func.jsonb_array_length(GanttWork.flags) == 0,
        )
    ).all()
    out = []
    for work, deal in rows:
        if not is_tracked(work, track_from):
            continue
        group = resolve_group(work.status_text, groups)
        if group.hide_on_gantt:
            continue
        crew_id = work.crew_id or plan_ids[PLAN_FOR_KIND[work.kind]]
        out.append(ActiveWork(work, deal, crew_id, finish_of(work), group))
    return out


def load_timeline(db: Session, params: TimelineParams, today: date) -> TimelineOut:
    settings = db.get(GanttSettingsRow, 1)
    show_overlaps = bool(settings and settings.show_overlaps)
    track_from = settings.track_from if settings is not None else TRACK_FROM_DEFAULT
    anchor = max(params.anchor or today, track_from)
    period_start, period_end = period_bounds(params.period, anchor)
    window = (period_start, period_end)
    groups = load_groups(db)

    sections = db.scalars(select(GanttSection).order_by(GanttSection.sort)).all()
    crews = db.scalars(select(GanttCrew).order_by(GanttCrew.sort, GanttCrew.name)).all()
    plan_ids = {crew.plan_for: crew.id for crew in crews if crew.kind == "plan"}

    all_active = _active_works(db, groups, plan_ids, track_from)
    visible_ids = {c.id for c in crews if params.include_hidden or not c.hidden}
    owners = {
        item.deal.responsible_user_id or 0 for item in all_active if item.crew_id in visible_ids
    }
    shown_crews = [
        crew
        for crew in crews
        if crew.id in visible_ids
        and (not params.section_ids or crew.section_id in params.section_ids)
        and (not params.crew_ids or crew.id in params.crew_ids)
    ]
    shown_ids = {crew.id for crew in shown_crews}

    active = [item for item in all_active if item.crew_id in shown_ids]
    regions = sorted(
        {
            item.deal.region
            for item in active
            if item.deal.region
            and item.work.start_date <= period_end
            and item.finish >= period_start
        }
    )
    if params.responsible_id is not None:
        active = [
            item for item in active if (item.deal.responsible_user_id or 0) == params.responsible_id
        ]
    if params.work_type == "main":
        active = [item for item in active if item.work.kind in MAIN_KINDS]
    elif params.work_type == "dop":
        active = [item for item in active if item.work.kind not in MAIN_KINDS]
    if params.group_ids:
        active = [item for item in active if item.group.id in params.group_ids]
    if params.regions:
        active = [item for item in active if item.deal.region in params.regions]

    by_id = {str(item.work.id): item for item in active}
    layout = build_layout(
        [LayoutCrew(id=str(crew.id), counts=crew.kind != "plan") for crew in shown_crews],
        [
            LayoutWork(
                id=key, crew_id=str(item.crew_id), start=item.work.start_date, finish=item.finish
            )
            for key, item in by_id.items()
        ],
        (period_start, period_end),
        window,
    )

    crew_out: dict[uuid.UUID, CrewOut] = {}
    for crew, crew_layout in zip(shown_crews, layout.crews, strict=True):
        bars = []
        for bar in crew_layout.bars:
            item = by_id[bar.work_id]
            work, deal = item.work, item.deal
            bars.append(
                BarOut(
                    responsible_id=deal.responsible_user_id,
                    deal_statuses=(deal.mount_status_text, deal.concrete_status_text),
                    work_id=work.id,
                    version=work.updated_at,
                    lead_id=deal.lead_id,
                    label=work_label(work, deal),
                    kind=work.kind,
                    lane=bar.lane,
                    col_start=bar.col_start,
                    col_end=bar.col_end,
                    start=work.start_date,
                    finish=item.finish,
                    days=work.days,
                    cut_left=bar.cut_left,
                    cut_right=bar.cut_right,
                    overlap=bar.overlap and show_overlaps,
                    group_id=item.group.id,
                    bg=item.group.bg,
                    fg=item.group.fg,
                    status=work.status_text,
                    comment=work.comment,
                    materials_status=deal.materials_status if work.kind == "mount" else None,
                    deal_url=deal_url(deal.lead_id),
                )
            )
        crew_out[crew.id] = CrewOut(
            id=crew.id,
            name=crew.name,
            kind=crew.display_kind,
            needs_review=crew.needs_review,
            lanes=crew_layout.lanes,
            busy_days=crew_layout.busy_days,
            bars=bars,
        )

    section_out = [
        SectionOut(
            id=section.id,
            name=section.name,
            crews=[crew_out[c.id] for c in shown_crews if c.section_id == section.id],
        )
        for section in sections
    ]
    section_out.append(
        SectionOut(
            id=None,
            name="Нет в справочнике",
            crews=[crew_out[c.id] for c in shown_crews if c.section_id is None],
        )
    )

    days_off = set(settings.days_off) if settings else set()
    days = []
    for index in range((window[1] - window[0]).days + 1):
        day = window[0] + timedelta(days=index)
        days.append(
            DayOut(
                date=day,
                day=day.day,
                weekday=WEEKDAYS[day.weekday()],
                is_weekend=day.weekday() >= 5,
                is_day_off=day.isoformat() in days_off,
                is_today=day == today,
            )
        )

    poll = db.get(GanttSyncState, "poll")
    return TimelineOut(
        period=PeriodOut(
            kind=params.period,
            start=period_start,
            end=period_end,
            label=period_label(params.period, period_start),
        ),
        days=days,
        sections=[section for section in section_out if section.crews],
        per_day=layout.per_day,
        period_crew_days=layout.period_crew_days,
        legend=[
            LegendOut(group_id=g.id, name=g.name, bg=g.bg, fg=g.fg)
            for g in groups
            if g.show_in_legend and not g.hide_on_gantt
        ],
        show_overlaps=show_overlaps,
        regions=regions,
        responsibles=responsible_options(db, owners),
        synced_at=poll.last_success_at if poll else None,
        problems_count=problems_count(db, groups),
        track_from=track_from,
    )
