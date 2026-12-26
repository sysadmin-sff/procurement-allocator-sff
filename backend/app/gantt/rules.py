"""A raw amo lead → the gantt's work items (design §6.1, spec §4.1, §5).

Pure functions: no database, no clock. A block of fields that is partly filled
becomes a flagged work instead of vanishing (design §6.1 «Неполные работы»).
"""

import html
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timezone

from app.gantt.config import SHIFT_KINDS, ZONE, GanttFieldIds, shift_blocks

SHIFT_STATUS = "Работы по переносу"
DOP_STATUS = "Доп работы"
FLAG_INCOMPLETE = "incomplete"
FLAG_INVALID_DAYS = "invalid_days"

_SPACES = re.compile(r"[\s ​-‍﻿]+")
_DAYS_TEXT = re.compile(r"^(\d+)(?:[.,]0+)?\s*(?:д[а-я]*\.?)?$", re.IGNORECASE)
_NUMBER = re.compile(r"^-?\d+(?:[.,]\d+)?$")


def decode_html(value: str) -> str:
    """amo sends entities (`Хесус (Cast&amp;Pour)`, spec §2.2)."""
    return html.unescape(value).replace(" ", " ").strip()


def norm_text(value: str | None) -> str:
    """Comparison key: case, ё/е, every kind of space (spec §6.2)."""
    if value is None:
        return ""
    value = value.lower().replace("ё", "е")
    return _SPACES.sub(" ", value).strip()


def parse_days(value) -> int | None:
    """A whole number of days > 0 from a number or a text field; else None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        return int(value) if value.is_integer() and value > 0 else None
    match = _DAYS_TEXT.match(_SPACES.sub(" ", str(value)).strip())
    if not match:
        return None
    days = int(match.group(1))
    return days if days > 0 else None


@dataclass(frozen=True)
class DealSnapshot:
    lead_id: int
    responsible_user_id: int | None
    name: str | None
    deal_number: str | None
    pipeline_id: int | None
    status_id: int | None
    region: str | None
    materials_status: str | None
    mount_status: str | None
    mount_status_enum_id: int | None
    concrete_status: str | None
    concrete_status_enum_id: int | None
    amo_updated_at: datetime | None


@dataclass(frozen=True)
class WorkDraft:
    kind: str
    seq: int
    crew_field_id: int
    crew_enum_id: int | None
    crew_label: str | None
    start_date: date | None
    days: int | None
    comment: str | None
    status_text: str | None
    flags: tuple[str, ...]


class _Values:
    """First value of each custom field of a lead, by field id."""

    def __init__(self, lead: dict):
        self._by_id: dict[int, dict] = {}
        for field in lead.get("custom_fields_values") or []:
            values = field.get("values") or []
            if values:
                self._by_id[int(field["field_id"])] = values[0]

    def raw(self, field_id: int):
        entry = self._by_id.get(field_id)
        return None if entry is None else entry.get("value")

    def text(self, field_id: int) -> str | None:
        raw = self.raw(field_id)
        if raw is None:
            return None
        text = decode_html(str(raw))
        return text or None

    def select(self, field_id: int) -> tuple[str | None, int | None]:
        entry = self._by_id.get(field_id)
        if entry is None:
            return None, None
        enum_id = entry.get("enum_id")
        return self.text(field_id), int(enum_id) if enum_id is not None else None

    def day(self, field_id: int) -> date | None:
        raw = self.raw(field_id)
        if raw in (None, ""):
            return None
        try:
            return datetime.fromtimestamp(int(raw), ZONE).date()
        except (TypeError, ValueError, OverflowError, OSError):
            return None


def _days(raw) -> tuple[int | None, bool]:
    """(days, invalid): an unreadable text is invalid; 0 or a negative is just missing."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None, False
    days = parse_days(raw)
    if days is not None:
        return days, False
    looks_numeric = isinstance(raw, (int, float)) or _NUMBER.match(str(raw).strip())
    return None, not looks_numeric


def _work(
    kind: str,
    seq: int,
    crew_field_id: int,
    crew: tuple[str | None, int | None],
    start: date | None,
    days_raw,
    comment: str | None,
    status: str | None,
) -> WorkDraft | None:
    days, invalid = _days(days_raw)
    # A work starts with a date or a duration (parity GANTT_SPEC §4.1): a crew
    # alone is «not scheduled yet», and clearing date and days removes the work.
    touched = start is not None or days_raw not in (None, "")
    if not touched:
        return None
    if invalid:
        flags: tuple[str, ...] = (FLAG_INVALID_DAYS,)
    elif start is None or days is None:
        flags = (FLAG_INCOMPLETE,)
    else:
        flags = ()
    return WorkDraft(
        kind=kind,
        seq=seq,
        crew_field_id=crew_field_id,
        crew_enum_id=crew[1],
        crew_label=crew[0],
        start_date=start,
        days=days,
        comment=comment,
        status_text=status,
        flags=flags,
    )


def extract_deal(lead: dict, fields: GanttFieldIds) -> DealSnapshot:
    values = _Values(lead)
    mount_status, mount_enum = values.select(fields.mount_status)
    concrete_status, concrete_enum = values.select(fields.concrete_status)
    updated = lead.get("updated_at")
    name = lead.get("name")
    return DealSnapshot(
        lead_id=int(lead["id"]),
        responsible_user_id=lead.get("responsible_user_id") or None,
        name=decode_html(name) if name else None,
        deal_number=values.text(fields.deal_number),
        pipeline_id=lead.get("pipeline_id"),
        status_id=lead.get("status_id"),
        region=values.select(fields.region)[0],
        materials_status=values.select(fields.materials_status)[0],
        mount_status=mount_status,
        mount_status_enum_id=mount_enum,
        concrete_status=concrete_status,
        concrete_status_enum_id=concrete_enum,
        amo_updated_at=datetime.fromtimestamp(updated, timezone.utc) if updated else None,
    )


def build_works(lead: dict, fields: GanttFieldIds, no_concrete: Iterable[str]) -> list[WorkDraft]:
    values = _Values(lead)
    skip = {norm_text(value) for value in no_concrete}
    out: list[WorkDraft | None] = []

    out.append(
        _work(
            "mount",
            0,
            fields.crew,
            values.select(fields.crew),
            values.day(fields.mount_fact) or values.day(fields.mount_plan),
            values.raw(fields.mount_days),
            None,
            values.select(fields.mount_status)[0],
        )
    )

    partner = values.select(fields.concrete_partner)
    if norm_text(partner[0]) not in skip:
        out.append(
            _work(
                "concrete",
                0,
                fields.concrete_partner,
                partner,
                values.day(fields.concrete_start),
                values.raw(fields.concrete_days),
                None,
                values.select(fields.concrete_status)[0],
            )
        )

    for index in range(3):
        out.append(
            _work(
                "dop_mount",
                index + 1,
                fields.dop_crew[index],
                values.select(fields.dop_crew[index]),
                values.day(fields.dop_date[index]),
                values.raw(fields.dop_days[index]),
                values.text(fields.dop_comment[index]),
                DOP_STATUS,
            )
        )

    dop_partner = values.select(fields.dop_concrete_partner)
    if norm_text(dop_partner[0]) not in skip:
        out.append(
            _work(
                "dop_concrete",
                0,
                fields.dop_concrete_partner,
                dop_partner,
                values.day(fields.dop_concrete_date),
                values.raw(fields.dop_concrete_days),
                values.text(fields.dop_concrete_comment),
                DOP_STATUS,
            )
        )

    for kind, main in SHIFT_KINDS.items():
        crew_field = fields.crew if main == "mount" else fields.concrete_partner
        crew = values.select(crew_field)
        if main == "concrete" and norm_text(crew[0]) in skip:
            continue
        for seq, block in enumerate(shift_blocks(fields, kind), 1):
            out.append(
                _work(
                    kind,
                    seq,
                    crew_field,
                    crew,
                    values.day(block.date),
                    values.raw(block.days),
                    values.text(block.comment),
                    SHIFT_STATUS,
                )
            )

    return [work for work in out if work is not None]
