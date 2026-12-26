"""Gantt settings API, Gantt roles (ADR-0075).

Crews, sections, status groups and general settings are edited here; amo is
never written. Changes apply to the next timeline request, except
`no_concrete_values`, which the sync reads when it next applies a deal.
"""

import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.gantt.access import require_gantt_admin, require_gantt_edit
from app.gantt.history import watch_settings
from app.gantt.models import (
    GanttCrew,
    GanttCrewBinding,
    GanttSection,
    GanttSettingsRow,
    GanttStatusGroup,
    GanttStatusGroupMember,
    GanttStatusValue,
)
from app.gantt.rules import norm_text
from app.gantt.timeline import TRACK_FROM_DEFAULT

settings_router = APIRouter(
    prefix="/gantt/settings",
    tags=["gantt"],
    dependencies=[Depends(require_gantt_edit), Depends(watch_settings)],
)

admin_router = APIRouter(dependencies=[Depends(require_gantt_admin)])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


def _upper(value: str) -> str:
    return value.upper()


Color = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$"), AfterValidator(_upper)]


# --- Output -----------------------------------------------------------------


class SectionOut(BaseModel):
    id: uuid.UUID
    name: str
    sort: int
    key: str | None
    """`mount` / `concrete`: filled by the sync, can be renamed but not deleted."""


class BindingOut(BaseModel):
    field_id: int
    enum_id: int
    amo_label: str
    missing_since: datetime | None


class CrewOut(BaseModel):
    id: uuid.UUID
    name: str
    section_id: uuid.UUID | None
    sort: int
    kind: str
    plan_for: str | None
    hidden: bool
    needs_review: bool
    bindings: list[BindingOut]


class MemberOut(BaseModel):
    status_norm: str
    status_label: str


class GroupOut(BaseModel):
    id: uuid.UUID
    name: str
    bg: str
    fg: str
    sort: int
    role: str
    hide_on_gantt: bool
    show_in_legend: bool
    members: list[MemberOut]


class GeneralOut(BaseModel):
    show_overlaps: bool
    no_concrete_values: list[str]
    track_from: date


class GeneralPatchOut(GeneralOut):
    applies_after_sync: bool


class StatusValueOut(BaseModel):
    field_id: int
    enum_id: int
    label: str
    missing_since: datetime | None


class CrewListOut(BaseModel):
    sections: list[SectionOut]
    crews: list[CrewOut]


class SettingsOut(CrewListOut):
    groups: list[GroupOut]
    general: GeneralOut
    status_values: list[StatusValueOut]


# --- Input ------------------------------------------------------------------


class CrewOrderItem(BaseModel):
    id: uuid.UUID
    section_id: uuid.UUID | None
    sort: int


class CrewPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
        | None
    ) = None
    hidden: bool | None = None
    needs_review: bool | None = None


class SectionIn(BaseModel):
    name: Name


class GroupIn(BaseModel):
    name: Name
    bg: Color
    fg: Color
    sort: int | None = None
    show_in_legend: bool = True
    hide_on_gantt: bool = False


class GroupPatch(BaseModel):
    name: Name | None = None
    bg: Color | None = None
    fg: Color | None = None
    sort: int | None = None
    show_in_legend: bool | None = None
    hide_on_gantt: bool | None = None


class GeneralPatch(BaseModel):
    show_overlaps: bool | None = None
    no_concrete_values: list[str] | None = None
    track_from: date | None = None
    """Any day of the month: stored as the first of that month."""


# --- Helpers ----------------------------------------------------------------

SERVICE_GROUP_FIELDS = {"name", "bg", "fg", "show_in_legend"}


def _crew_out(crew: GanttCrew, bindings: list[GanttCrewBinding]) -> CrewOut:
    return CrewOut(
        id=crew.id,
        name=crew.name,
        section_id=crew.section_id,
        sort=crew.sort,
        kind=crew.display_kind,
        plan_for=crew.plan_for,
        hidden=crew.hidden,
        needs_review=crew.needs_review,
        bindings=[
            BindingOut(
                field_id=b.field_id,
                enum_id=b.enum_id,
                amo_label=b.amo_label,
                missing_since=b.missing_since,
            )
            for b in bindings
        ],
    )


def _crew_bindings(db: Session, crew_id: uuid.UUID) -> list[GanttCrewBinding]:
    return list(
        db.scalars(
            select(GanttCrewBinding)
            .where(GanttCrewBinding.crew_id == crew_id)
            .order_by(GanttCrewBinding.field_id, GanttCrewBinding.enum_id)
        )
    )


def _group_out(db: Session, group: GanttStatusGroup) -> GroupOut:
    members = db.scalars(
        select(GanttStatusGroupMember)
        .where(GanttStatusGroupMember.group_id == group.id)
        .order_by(GanttStatusGroupMember.status_label)
    )
    return GroupOut(
        id=group.id,
        name=group.name,
        bg=group.bg,
        fg=group.fg,
        sort=group.sort,
        role=group.role,
        hide_on_gantt=group.hide_on_gantt,
        show_in_legend=group.show_in_legend,
        members=[
            MemberOut(status_norm=m.status_norm, status_label=m.status_label) for m in members
        ],
    )


def _settings_row(db: Session) -> GanttSettingsRow:
    row = db.get(GanttSettingsRow, 1)
    if row is None:
        row = GanttSettingsRow(
            id=1, show_overlaps=False, no_concrete_values=[], track_from=TRACK_FROM_DEFAULT
        )
        db.add(row)
    return row


def _get_or_404(db: Session, model, key, what: str):
    item = db.get(model, key)
    if item is None:
        raise HTTPException(status_code=404, detail=f"{what} not found")
    return item


def _section_name_taken(db: Session, name: str, exclude: uuid.UUID | None = None) -> bool:
    query = select(GanttSection.id).where(func.lower(GanttSection.name) == name.lower())
    if exclude is not None:
        query = query.where(GanttSection.id != exclude)
    return db.scalar(query) is not None


# --- Endpoints ----------------------------------------------------------------


@settings_router.get("/crews", response_model=CrewListOut)
def get_crews(db: Session = Depends(get_db)) -> CrewListOut:
    bindings: dict[uuid.UUID, list[GanttCrewBinding]] = {}
    for binding in db.scalars(
        select(GanttCrewBinding).order_by(GanttCrewBinding.field_id, GanttCrewBinding.enum_id)
    ):
        bindings.setdefault(binding.crew_id, []).append(binding)
    return CrewListOut(
        sections=[
            SectionOut(id=s.id, name=s.name, sort=s.sort, key=s.key)
            for s in db.scalars(select(GanttSection).order_by(GanttSection.sort, GanttSection.name))
        ],
        crews=[
            _crew_out(crew, bindings.get(crew.id, []))
            for crew in db.scalars(select(GanttCrew).order_by(GanttCrew.sort, GanttCrew.name))
        ],
    )


@settings_router.get("", response_model=SettingsOut, dependencies=[Depends(require_gantt_admin)])
def get_settings(db: Session = Depends(get_db)) -> SettingsOut:
    row = _settings_row(db)
    directory = get_crews(db)
    return SettingsOut(
        sections=directory.sections,
        crews=directory.crews,
        groups=[
            _group_out(db, group)
            for group in db.scalars(select(GanttStatusGroup).order_by(GanttStatusGroup.sort))
        ],
        general=GeneralOut(
            show_overlaps=row.show_overlaps,
            no_concrete_values=list(row.no_concrete_values),
            track_from=row.track_from,
        ),
        status_values=[
            StatusValueOut(
                field_id=v.field_id, enum_id=v.enum_id, label=v.label, missing_since=v.missing_since
            )
            for v in db.scalars(
                select(GanttStatusValue).order_by(
                    GanttStatusValue.field_id, GanttStatusValue.sort, GanttStatusValue.enum_id
                )
            )
        ],
    )


@settings_router.put("/crews/order", response_model=list[CrewOut])
def put_crew_order(items: list[CrewOrderItem], db: Session = Depends(get_db)) -> list[CrewOut]:
    """The client sends the full arrangement it shows; crews it leaves out keep theirs."""
    crews = []
    for item in items:
        crew = _get_or_404(db, GanttCrew, item.id, "Crew")
        if item.section_id is not None:
            _get_or_404(db, GanttSection, item.section_id, "Section")
        crew.section_id = item.section_id
        crew.sort = item.sort
        crews.append(crew)
    db.commit()
    return [_crew_out(crew, _crew_bindings(db, crew.id)) for crew in crews]


@settings_router.patch("/crews/{crew_id}", response_model=CrewOut)
def patch_crew(crew_id: uuid.UUID, body: CrewPatch, db: Session = Depends(get_db)) -> CrewOut:
    crew = _get_or_404(db, GanttCrew, crew_id, "Crew")
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    for key, value in changes.items():
        setattr(crew, key, value)
    db.commit()
    return _crew_out(crew, _crew_bindings(db, crew.id))


@admin_router.post("/sections", response_model=SectionOut, status_code=201)
def post_section(body: SectionIn, db: Session = Depends(get_db)) -> SectionOut:
    if _section_name_taken(db, body.name):
        raise HTTPException(status_code=409, detail="Section name is taken")
    sort = (db.scalar(select(func.max(GanttSection.sort))) or 0) + 1
    section = GanttSection(id=uuid.uuid4(), name=body.name, sort=sort)
    db.add(section)
    db.commit()
    return SectionOut(id=section.id, name=section.name, sort=section.sort, key=section.key)


class SectionPatch(BaseModel):
    name: Name | None = None
    sort: int | None = None


@admin_router.patch("/sections/{section_id}", response_model=SectionOut)
def patch_section(
    section_id: uuid.UUID, body: SectionPatch, db: Session = Depends(get_db)
) -> SectionOut:
    section = _get_or_404(db, GanttSection, section_id, "Section")
    if body.name is not None:
        if _section_name_taken(db, body.name, exclude=section.id):
            raise HTTPException(status_code=409, detail="Section name is taken")
        section.name = body.name
    if body.sort is not None:
        section.sort = body.sort
    db.commit()
    return SectionOut(id=section.id, name=section.name, sort=section.sort, key=section.key)


@admin_router.delete("/sections/{section_id}", status_code=204)
def delete_section(section_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    section = _get_or_404(db, GanttSection, section_id, "Section")
    if section.key is not None:
        raise HTTPException(status_code=409, detail="The sync fills this section")
    used = db.scalar(
        select(func.count()).select_from(GanttCrew).where(GanttCrew.section_id == section.id)
    )
    if used:
        raise HTTPException(status_code=409, detail="Section has crews")
    db.delete(section)
    db.commit()
    return Response(status_code=204)


@admin_router.post("/groups", response_model=GroupOut, status_code=201)
def post_group(body: GroupIn, db: Session = Depends(get_db)) -> GroupOut:
    sort = body.sort
    if sort is None:
        sort = (db.scalar(select(func.max(GanttStatusGroup.sort))) or 0) + 1
    group = GanttStatusGroup(
        id=uuid.uuid4(),
        name=body.name,
        bg=body.bg,
        fg=body.fg,
        sort=sort,
        role="normal",
        hide_on_gantt=body.hide_on_gantt,
        show_in_legend=body.show_in_legend,
    )
    db.add(group)
    db.commit()
    return _group_out(db, group)


@admin_router.patch("/groups/{group_id}", response_model=GroupOut)
def patch_group(group_id: uuid.UUID, body: GroupPatch, db: Session = Depends(get_db)) -> GroupOut:
    group = _get_or_404(db, GanttStatusGroup, group_id, "Group")
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if group.role != "normal" and set(changes) - SERVICE_GROUP_FIELDS:
        raise HTTPException(
            status_code=422, detail="A service group changes only its name, colours and legend"
        )
    for key, value in changes.items():
        setattr(group, key, value)
    db.commit()
    return _group_out(db, group)


@admin_router.delete("/groups/{group_id}", status_code=204)
def delete_group(group_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    group = _get_or_404(db, GanttStatusGroup, group_id, "Group")
    if group.role != "normal":
        raise HTTPException(status_code=409, detail="A service group cannot be deleted")
    db.delete(group)
    db.commit()
    return Response(status_code=204)


@admin_router.put("/groups/{group_id}/members", response_model=GroupOut)
def put_group_members(
    group_id: uuid.UUID, labels: list[str], db: Session = Depends(get_db)
) -> GroupOut:
    """The full member list of a group; a status already in another group moves here."""
    group = _get_or_404(db, GanttStatusGroup, group_id, "Group")
    if group.role != "normal":
        raise HTTPException(status_code=422, detail="A service group has no members")
    wanted: dict[str, str] = {}
    for label in labels:
        key = norm_text(label)
        if key and key not in wanted:
            wanted[key] = " ".join(label.split())
    for member in db.scalars(
        select(GanttStatusGroupMember).where(GanttStatusGroupMember.group_id == group.id)
    ):
        if member.status_norm not in wanted:
            db.delete(member)
    db.flush()
    existing = {
        m.status_norm: m
        for m in db.scalars(
            select(GanttStatusGroupMember).where(GanttStatusGroupMember.status_norm.in_(wanted))
        )
    }
    for key, label in wanted.items():
        member = existing.get(key)
        if member is None:
            db.add(
                GanttStatusGroupMember(
                    id=uuid.uuid4(), group_id=group.id, status_norm=key, status_label=label
                )
            )
        else:
            member.group_id = group.id
            member.status_label = label
    db.commit()
    return _group_out(db, group)


@admin_router.patch("/general", response_model=GeneralPatchOut)
def patch_general(body: GeneralPatch, db: Session = Depends(get_db)) -> GeneralPatchOut:
    row = _settings_row(db)
    if body.show_overlaps is not None:
        row.show_overlaps = body.show_overlaps
    if body.no_concrete_values is not None:
        values: list[str] = []
        for value in body.no_concrete_values:
            text = " ".join(value.split())
            if text and text not in values:
                values.append(text)
        row.no_concrete_values = values
    if body.track_from is not None:
        row.track_from = body.track_from.replace(day=1)
    db.commit()
    return GeneralPatchOut(
        show_overlaps=row.show_overlaps,
        no_concrete_values=list(row.no_concrete_values),
        track_from=row.track_from,
        applies_after_sync=body.no_concrete_values is not None,
    )


class DayOff(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    marked: bool


@settings_router.put("/days-off/{day}", response_model=DayOff)
def set_day_off(day: date, body: DayOff, db: Session = Depends(get_db)) -> DayOff:
    if day.weekday() >= 5:
        raise HTTPException(422, "Суббота и воскресенье уже отмечены как выходные")
    settings = db.get(GanttSettingsRow, 1, with_for_update=True)
    dates = set(settings.days_off)
    if body.marked:
        dates.add(day.isoformat())
    else:
        dates.discard(day.isoformat())
    settings.days_off = sorted(dates)
    db.commit()
    return body


settings_router.include_router(admin_router)
