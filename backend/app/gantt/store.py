"""Writes amo data into the gantt tables (design §5.2, §6.4).

Crews are bound to amo select values by enum id. The first fill of a section
creates its crews in amo order; a value that appears later goes to the end of
its section marked `needs_review`. Sync never changes the order, section or
name of an existing crew: those belong to the admin.
"""

import uuid
from collections import Counter
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.gantt.config import GanttFieldIds, GanttSettings
from app.gantt.models import (
    GanttCrew,
    GanttCrewBinding,
    GanttDeal,
    GanttSection,
    GanttStatusValue,
    GanttWork,
)
from app.gantt.payment_fields import payment_fields
from app.gantt.payment_pm import remember_pm
from app.gantt.rules import WorkDraft, build_works, decode_html, extract_deal, norm_text

MOUNT_SECTION = "mount"
NUMBER_LENGTH = 64
LABEL_LENGTH = 255
CONCRETE_SECTION = "concrete"


def clip(value: str | None, length: int = LABEL_LENGTH) -> str | None:
    """amo text cut to its column: one over-long value must not fail the sync."""
    return value[:length] if value is not None else None


def crew_field_sections(fields: GanttFieldIds) -> dict[int, str]:
    sections = {fields.crew: MOUNT_SECTION, fields.concrete_partner: CONCRETE_SECTION}
    sections.update({field_id: MOUNT_SECTION for field_id in fields.dop_crew})
    sections[fields.dop_concrete_partner] = CONCRETE_SECTION
    return sections


def _section_id(db: Session, key: str) -> uuid.UUID | None:
    """By the fixed key, never by the name an admin may change."""
    return db.scalar(select(GanttSection.id).where(GanttSection.key == key))


def _find_by_name(db: Session, label: str) -> uuid.UUID | None:
    key = norm_text(label)
    for crew in db.scalars(select(GanttCrew).where(GanttCrew.kind != "plan")):
        if norm_text(crew.name) == key:
            return crew.id
    for binding in db.scalars(select(GanttCrewBinding)):
        if norm_text(decode_html(binding.amo_label)) == key:
            return binding.crew_id
    return None


def _create_crew(db: Session, section_name: str, label: str, needs_review: bool) -> uuid.UUID:
    section_id = _section_id(db, section_name)
    last = db.scalar(select(func.max(GanttCrew.sort)).where(GanttCrew.section_id == section_id))
    crew = GanttCrew(
        id=uuid.uuid4(),
        name=label,
        section_id=section_id,
        sort=(last if last is not None else -1) + 1,
        kind="crew",
        plan_for=None,
        hidden=False,
        needs_review=needs_review,
    )
    db.add(crew)
    db.flush()
    return crew.id


def _bind(
    db: Session,
    field_id: int,
    enum_id: int,
    label: str,
    section_name: str,
    *,
    first_fill: bool,
    counters: Counter,
) -> uuid.UUID:
    label = clip(label)
    binding = db.get(GanttCrewBinding, (field_id, enum_id))
    if binding is not None:
        binding.amo_label = label
        binding.missing_since = None
        return binding.crew_id
    crew_id = _find_by_name(db, label)
    if crew_id is None:
        crew_id = _create_crew(db, section_name, label, needs_review=not first_fill)
        counters["crews_created"] += 1
    db.add(GanttCrewBinding(field_id=field_id, enum_id=enum_id, crew_id=crew_id, amo_label=label))
    db.flush()
    counters["bindings_created"] += 1
    return crew_id


def resolve_crew(
    db: Session, field_id: int, enum_id: int | None, label: str | None, fields: GanttFieldIds
) -> uuid.UUID | None:
    """The crew of a select value seen on a lead; None means «no crew» (a ПЛАН row)."""
    if enum_id is None:
        return None
    section = crew_field_sections(fields).get(field_id, MOUNT_SECTION)
    return _bind(
        db,
        field_id,
        enum_id,
        label or str(enum_id),
        section,
        first_fill=False,
        counters=Counter(),
    )


def _section_is_empty(db: Session, section_name: str) -> bool:
    section_id = _section_id(db, section_name)
    return not db.scalar(
        select(func.count())
        .select_from(GanttCrew)
        .where(GanttCrew.section_id == section_id, GanttCrew.kind != "plan")
    )


def _mark_missing(db: Session, model, field_id: int, seen: set[int], now: datetime) -> None:
    for row in db.scalars(select(model).where(model.field_id == field_id)):
        if row.enum_id in seen:
            row.missing_since = None
        elif row.missing_since is None:
            row.missing_since = now


FIELD_MISSING_PREFIX = "field_missing:"
"""Counter key prefix on the reference stream: `field_missing:<name>` → field id."""

SELECT_FIELDS = frozenset(
    {
        "crew",
        "concrete_partner",
        "dop_crew",
        "dop_concrete_partner",
        "materials_status",
        "mount_status",
        "concrete_status",
        "region",
    }
)


def missing_fields(custom_fields: list[dict], fields: GanttFieldIds) -> dict[str, int]:
    """Configured fields absent from `/leads/custom_fields`, or selects that lost
    their values list (type changed), by name: `dop_days_2` for the second dop
    block (design §5.1: a recreated field must not make works vanish silently)."""
    by_id = {int(field["id"]): field for field in custom_fields}
    out: dict[str, int] = {}
    for name, value in fields.model_dump().items():
        ids = value if isinstance(value, tuple) else (value,)
        for index, field_id in enumerate(ids, start=1):
            label = f"{name}_{index}" if isinstance(value, tuple) else name
            field = by_id.get(field_id)
            if field is None or (
                name in SELECT_FIELDS and not isinstance(field.get("enums"), list)
            ):
                out[label] = field_id
    return out


def sync_reference(
    db: Session, custom_fields: list[dict], fields: GanttFieldIds, now: datetime
) -> Counter:
    """Crews and status values from `/leads/custom_fields`. A field absent from the
    response (including an empty response) is left untouched."""
    counters: Counter = Counter()
    by_id = {int(field["id"]): field for field in custom_fields}
    sections = crew_field_sections(fields)
    main_fields = (fields.crew, fields.concrete_partner)
    dop_fields = (*fields.dop_crew, fields.dop_concrete_partner)

    for field_id in (*main_fields, *dop_fields):
        field = by_id.get(field_id)
        if field is None:
            continue
        section = sections[field_id]
        first_fill = field_id in main_fields and _section_is_empty(db, section)
        enums = sorted(field.get("enums") or [], key=lambda e: (e.get("sort") or 0, e["id"]))
        for enum in enums:
            _bind(
                db,
                field_id,
                int(enum["id"]),
                decode_html(str(enum["value"])),
                section,
                first_fill=first_fill,
                counters=counters,
            )
        db.flush()
        _mark_missing(db, GanttCrewBinding, field_id, {int(e["id"]) for e in enums}, now)

    for field_id in (fields.mount_status, fields.concrete_status):
        field = by_id.get(field_id)
        if field is None:
            continue
        enums = field.get("enums") or []
        for enum in enums:
            value = db.get(GanttStatusValue, (field_id, int(enum["id"])))
            if value is None:
                value = GanttStatusValue(field_id=field_id, enum_id=int(enum["id"]), label="")
                db.add(value)
                counters["status_values_created"] += 1
            value.label = clip(decode_html(str(enum["value"])))
            value.sort = enum.get("sort")
        db.flush()
        _mark_missing(db, GanttStatusValue, field_id, {int(e["id"]) for e in enums}, now)

    db.flush()
    return counters


def _gantt_field_ids(fields: GanttFieldIds) -> set[int]:
    ids: set[int] = set()
    for value in fields.model_dump().values():
        ids.update(value if isinstance(value, tuple) else (value,))
    return ids


def _work_values(db: Session, draft: WorkDraft, fields: GanttFieldIds) -> dict:
    return {
        "crew_id": resolve_crew(
            db, draft.crew_field_id, draft.crew_enum_id, draft.crew_label, fields
        ),
        "crew_enum_id": draft.crew_enum_id,
        "start_date": draft.start_date,
        "days": draft.days,
        "comment": draft.comment,
        "status_text": clip(draft.status_text),
        "flags": list(draft.flags),
        "removed_at": None,
    }


def _remove_all(db: Session, lead_id: int, now: datetime) -> int:
    changed = 0
    for work in db.scalars(select(GanttWork).where(GanttWork.lead_id == lead_id)):
        if work.removed_at is None:
            work.removed_at = now
            work.updated_at = now
            changed += 1
    return changed


def apply_lead(
    db: Session,
    lead: dict,
    settings: GanttSettings,
    no_concrete: Sequence[str],
    now: datetime,
) -> int:
    """Upserts one lead and its works; returns how many works were created, changed
    or removed. Leads outside the gantt pipelines are stored only if already known;
    their works stay and are hidden when the timeline is read."""
    fields = settings.fields
    snapshot = extract_deal(lead, fields)
    deal = db.get(GanttDeal, snapshot.lead_id, with_for_update=True)
    in_pipelines = snapshot.pipeline_id in settings.pipeline_ids
    drafts = build_works(lead, fields, no_concrete) if in_pipelines else []

    if deal is None:
        if not drafts or lead.get("is_deleted"):
            return 0
        deal = GanttDeal(lead_id=snapshot.lead_id, synced_at=now)
        db.add(deal)
    elif (
        deal.amo_updated_at is not None
        and snapshot.amo_updated_at is not None
        and snapshot.amo_updated_at < deal.amo_updated_at
    ):
        return 0

    deal.deal_number = clip(snapshot.deal_number, NUMBER_LENGTH)
    deal.name = snapshot.name
    if "responsible_user_id" in lead:
        remember_pm(deal, snapshot)
        deal.responsible_user_id = snapshot.responsible_user_id
    deal.pipeline_id = snapshot.pipeline_id
    deal.status_id = snapshot.status_id
    deal.region = clip(snapshot.region)
    deal.materials_status = clip(snapshot.materials_status)
    deal.mount_status_enum_id = snapshot.mount_status_enum_id
    deal.mount_status_text = clip(snapshot.mount_status)
    deal.concrete_status_enum_id = snapshot.concrete_status_enum_id
    deal.concrete_status_text = clip(snapshot.concrete_status)
    deal.payment_amounts, deal.payment_statuses = payment_fields(lead)
    wanted = _gantt_field_ids(fields)
    deal.raw = [
        value
        for value in lead.get("custom_fields_values") or []
        if int(value.get("field_id", 0)) in wanted
    ]
    deal.amo_updated_at = snapshot.amo_updated_at
    deal.synced_at = now
    db.flush()

    if lead.get("is_deleted"):
        deal.deleted_at = now
        return _remove_all(db, deal.lead_id, now)
    deal.deleted_at = None
    if not in_pipelines:
        return 0

    existing = {
        (work.kind, work.seq): work
        for work in db.scalars(select(GanttWork).where(GanttWork.lead_id == deal.lead_id))
    }
    changed = 0
    for draft in drafts:
        values = _work_values(db, draft, fields)
        work = existing.pop((draft.kind, draft.seq), None)
        if work is None:
            db.add(
                GanttWork(
                    id=uuid.uuid4(),
                    lead_id=deal.lead_id,
                    kind=draft.kind,
                    seq=draft.seq,
                    updated_at=now,
                    **values,
                )
            )
            changed += 1
        elif any(getattr(work, key) != value for key, value in values.items()):
            for key, value in values.items():
                setattr(work, key, value)
            work.updated_at = now
            changed += 1
    for work in existing.values():
        if work.removed_at is None:
            work.removed_at = now
            work.updated_at = now
            changed += 1
    db.flush()
    return changed
