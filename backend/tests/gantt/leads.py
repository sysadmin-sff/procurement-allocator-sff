"""Builds raw amo leads for gantt tests.

`make_lead(**values)` keys are `GanttFieldIds` attribute names; the per-block
dop fields take a suffix: `dop_crew_2`, `dop_date_2`, `dop_days_2`,
`dop_comment_2`. A select value is `(label, enum_id)`, a date is a `date`
(stored as the unix time of New York midnight, as amo does), anything else is
sent as is.
"""

from datetime import date, datetime, time

from app.gantt.config import ZONE, GanttFieldIds

FIELDS = GanttFieldIds()
GANTT_PIPELINE = 8740506


def field_id(key: str) -> int:
    for name, ids in FIELDS.model_dump().items():
        if isinstance(ids, tuple) and key.startswith(name + "_"):
            return getattr(FIELDS, name)[int(key.rsplit("_", 1)[1]) - 1]
    return getattr(FIELDS, key)


def ny_ts(day: date) -> int:
    return int(datetime.combine(day, time(0, 0), tzinfo=ZONE).timestamp())


def _value(raw) -> dict:
    if isinstance(raw, tuple):
        label, enum_id = raw
        return {"value": label, "enum_id": enum_id, "enum_code": None}
    if isinstance(raw, date):
        return {"value": ny_ts(raw)}
    return {"value": raw}


def make_lead(
    lead_id: int = 1,
    *,
    pipeline_id: int = GANTT_PIPELINE,
    status_id: int = 70752546,
    updated_at: int = 1_790_000_000,
    name: str = "Deal",
    **values,
) -> dict:
    return {
        "id": lead_id,
        "name": name,
        "pipeline_id": pipeline_id,
        "status_id": status_id,
        "updated_at": updated_at,
        "is_deleted": False,
        "custom_fields_values": [
            {"field_id": field_id(key), "values": [_value(raw)]}
            for key, raw in values.items()
            if raw is not None
        ],
    }


SELECT_FIELD_NAMES = (
    "crew",
    "concrete_partner",
    "dop_crew",
    "dop_concrete_partner",
    "materials_status",
    "mount_status",
    "concrete_status",
    "region",
)


def all_custom_fields(fields=FIELDS, **enums_by_name) -> list[dict]:
    """A `/leads/custom_fields` answer holding every configured field; selects get
    `enums_by_name[name]` (list of (enum_id, label)) or one placeholder value."""
    out = []
    for name, value in fields.model_dump().items():
        for field_id in value if isinstance(value, tuple) else (value,):
            if name in SELECT_FIELD_NAMES:
                pairs = enums_by_name.get(name, [(field_id * 10, f"{name} {field_id}")])
                enums = [{"id": e, "value": label, "sort": i} for i, (e, label) in enumerate(pairs)]
                out.append({"id": field_id, "type": "select", "enums": enums})
            else:
                out.append({"id": field_id, "type": "text"})
    return out
