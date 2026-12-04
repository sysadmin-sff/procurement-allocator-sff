"""Metrics of visits v1 (ADR-0053 В§2, В§4, В§5; sales credit вЂ” ADR-0062).

Counts come from SQL over `measurements_visit_outcomes` joined to
`measurements_visits`; ratios are finished in Python with `Decimal`. The unit
is a duplicate group (В§1): its first visit carries the group's outcome, the
group is completed if any of its visits is.
"""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import BigInteger, Date, and_, cast, distinct, func, or_, select, union_all
from sqlalchemy.orm import Session

from app.measurements.config import MeasurementsSettings
from app.measurements.models import (
    MeasurementsAmoEvent,
    MeasurementsLead,
    MeasurementsSyncState,
    MeasurementsVisit,
    MeasurementsVisitOutcome,
)
from app.measurements.outcomes import WON
from app.measurements.stale import count_stale_outcomes
from app.measurements.zone import TIMEZONE_NAME, ZONE

GROUP_BY = ("week", "month")
MAX_RANGE_DAYS = 366
VISITS_LIMIT_DEFAULT = 200
VISITS_LIMIT_MAX = 1000
_TWO_PLACES = Decimal("0.01")

_OUTCOMES = MeasurementsVisitOutcome.__table__
_VISITS = MeasurementsVisit.__table__
_LEADS = MeasurementsLead.__table__
_EVENTS = MeasurementsAmoEvent.__table__
_DAY = _OUTCOMES.c.local_date
"""The New York day of a visit, materialized by the worker."""
_KNOWN_MEASURER = _OUTCOMES.c.measurer_key.is_not(None)
"""Only visits of measurers from `measurer_map` count anywhere (ADR-0059):
a task whose responsible is outside the map is left out of the company
total, the measurer list and the visits list."""
SALE_PIPELINE_ID: int = MeasurementsSettings.model_fields["pipeline_sales_id"].default
"""A sale is the lead's first move to В«РџРµСЂРµРґР°С‚СЊ РІ РѕС‚РґРµР» РјРѕРЅС‚Р°Р¶Р°В» (142) of the
Sales pipeline (ADR-0062)."""


class InvalidRange(ValueError):
    """Becomes a 422 in the API."""


def ratio(numerator: int, denominator: Decimal | int) -> str | None:
    if not denominator:
        return None
    value = Decimal(numerator) / Decimal(denominator)
    return str(value.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP))


def percent(numerator: int, denominator: int) -> int | None:
    """Whole percent, ROUND_HALF_UP; None for a zero denominator."""
    if not denominator:
        return None
    value = Decimal(numerator * 100) / Decimal(denominator)
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def today_new_york(now: datetime) -> date:
    return now.astimezone(ZONE).date()


def validate_range(date_from: date, date_to: date) -> None:
    """Checked on the requested range, before alignment (В§5)."""
    if date_from > date_to:
        raise InvalidRange("from is after to")
    if (date_to - date_from).days + 1 > MAX_RANGE_DAYS:
        raise InvalidRange(f"range is longer than {MAX_RANGE_DAYS} days")


def align(date_from: date, date_to: date, group_by: str) -> tuple[date, date]:
    if group_by == "week":
        return (
            date_from - timedelta(days=date_from.weekday()),
            date_to + timedelta(days=6 - date_to.weekday()),
        )
    if group_by == "month":
        last = monthrange(date_to.year, date_to.month)[1]
        return date_from.replace(day=1), date_to.replace(day=last)
    raise InvalidRange("group_by must be week or month")


def _next_period(start: date, group_by: str) -> date:
    if group_by == "week":
        return start + timedelta(days=7)
    return (start.replace(day=28) + timedelta(days=4)).replace(day=1)


def periods(start: date, end: date, group_by: str) -> list[tuple[date, date]]:
    found = []
    current = start
    while current <= end:
        following = _next_period(current, group_by)
        found.append((current, following - timedelta(days=1)))
        current = following
    return found


def elapsed_days(start: date, end: date, today: date) -> int:
    """D of В§2: the full length of a past period, days up to today inclusive
    for the period containing today, 0 for a future one."""
    if today > end:
        return (end - start).days + 1
    if today < start:
        return 0
    return (today - start).days + 1


@dataclass(frozen=True)
class _Columns:
    names: tuple[str, ...]
    expressions: tuple


def _conducted(rows):
    """M1: the group's first visit, completed, not В«not heldВ»/В«declinedВ»."""
    funnel = rows.c.result_source == "funnel"
    site_visit = rows.c.result_source == "site_visit"
    # site_visit: the result field decides; without it the funnel fallback
    # (ADR-0060) вЂ” only В«not heldВ» there excludes the visit, as for legacy ones.
    site_visit_held = or_(
        and_(rows.c.site_visit_outcome.is_not(None), rows.c.site_visit_outcome != "declined"),
        and_(
            rows.c.site_visit_outcome.is_(None),
            func.coalesce(rows.c.funnel_outcome, "") != "not_held",
        ),
    )
    return and_(
        ~rows.c.is_duplicate,
        rows.c.completed,
        or_(
            and_(funnel, rows.c.funnel_outcome != "not_held"),
            and_(site_visit, site_visit_held),
        ),
    )


def _aggregates(rows, now: datetime) -> _Columns:
    first = ~rows.c.is_duplicate
    funnel = rows.c.result_source == "funnel"
    site_visit = rows.c.result_source == "site_visit"
    past = rows.c.scheduled_at < now
    completed = rows.c.completed
    conducted = _conducted(rows)
    planned = and_(
        first,
        ~completed,
        func.coalesce(rows.c.funnel_outcome, "") != "not_held",
        func.coalesce(rows.c.site_visit_outcome, "") != "declined",
    )
    without_result = and_(first, site_visit, rows.c.site_visit_outcome.is_(None), past)
    columns = {
        "conducted_total": func.count().filter(conducted),
        "conducted_primary": func.count().filter(and_(conducted, rows.c.kind == "primary")),
        "conducted_additional": func.count().filter(and_(conducted, rows.c.kind == "additional")),
        "conducted_legacy": func.count().filter(and_(conducted, rows.c.kind == "legacy")),
        "upcoming": func.count().filter(and_(planned, ~past)),
        "overdue": func.count().filter(and_(planned, past)),
        "visit_days": func.count(distinct(rows.c.day)).filter(conducted),
        "without_result_completed": func.count().filter(and_(without_result, completed)),
        "without_result_not_completed": func.count().filter(and_(without_result, ~completed)),
        "no_outcome": func.count().filter(
            and_(first, funnel, completed, rows.c.funnel_outcome == "no_data", past)
        ),
        "duplicates": func.count().filter(rows.c.is_duplicate),
        "sales": func.count().filter(and_(conducted, rows.c.sold_at.is_not(None))),
    }
    return _Columns(tuple(columns), tuple(columns.values()))


def _visit_rows():
    """Visits of known measurers with the columns of the M1 rule."""
    group_completed = func.bool_or(_VISITS.c.is_completed).over(
        partition_by=_OUTCOMES.c.group_task_id
    )
    return (
        select(
            _OUTCOMES.c.task_id,
            _OUTCOMES.c.lead_id,
            _DAY.label("day"),
            _OUTCOMES.c.measurer_key,
            _OUTCOMES.c.is_duplicate,
            _OUTCOMES.c.result_source,
            _OUTCOMES.c.funnel_outcome,
            _OUTCOMES.c.site_visit_outcome,
            _VISITS.c.kind,
            _VISITS.c.scheduled_at,
            group_completed.label("completed"),
        )
        .select_from(_OUTCOMES.join(_VISITS, _VISITS.c.task_id == _OUTCOMES.c.task_id))
        .where(_VISITS.c.deleted_at.is_(None), _KNOWN_MEASURER)
    )


def _sales_cte():
    """The moment of each lead's sale (ADR-0062 В§1): the earliest move to
    Sales/142; without such an event, `closed_at` of a lead now in Sales/142."""
    status = _EVENTS.c.value_after[(0, "lead_status")]
    from_events = select(
        _EVENTS.c.lead_id.label("lead_id"), _EVENTS.c.occurred_at.label("sold_at")
    ).where(
        _EVENTS.c.event_type == "lead_status_changed",
        _EVENTS.c.lead_id.is_not(None),
        cast(status["pipeline_id"].astext, BigInteger) == SALE_PIPELINE_ID,
        cast(status["id"].astext, BigInteger) == WON,
    )
    from_snapshot = select(
        _LEADS.c.lead_id.label("lead_id"), _LEADS.c.closed_at.label("sold_at")
    ).where(
        _LEADS.c.pipeline_id == SALE_PIPELINE_ID,
        _LEADS.c.status_id == WON,
        _LEADS.c.closed_at.is_not(None),
    )
    moments = union_all(from_events, from_snapshot).subquery("sale_moments")
    return (
        select(moments.c.lead_id, func.min(moments.c.sold_at).label("sold_at"))
        .group_by(moments.c.lead_id)
        .cte("sales")
    )


def _credits_cte():
    """One visit per sold lead (ADR-0062 В§2): its last conducted visit not
    later than the sale. Not bounded by the requested period."""
    visits = _visit_rows().cte("all_visit_rows")
    sales = _sales_cte()
    ranked = (
        select(
            visits.c.task_id,
            sales.c.sold_at,
            func.row_number()
            .over(
                partition_by=visits.c.lead_id,
                order_by=(visits.c.scheduled_at.desc(), visits.c.task_id.desc()),
            )
            .label("place"),
        )
        .select_from(visits.join(sales, sales.c.lead_id == visits.c.lead_id))
        .where(_conducted(visits), visits.c.scheduled_at <= sales.c.sold_at)
        .subquery("ranked_credits")
    )
    return select(ranked.c.task_id, ranked.c.sold_at).where(ranked.c.place == 1).cte("sale_credits")


def _rows_cte(start: date, end: date, measurer: str | None):
    visits = _visit_rows().where(_DAY.between(start, end))
    if measurer is not None:
        visits = visits.where(_OUTCOMES.c.measurer_key == measurer)
    period = visits.subquery("period_rows")
    credits = _credits_cte()
    return (
        select(period, credits.c.sold_at)
        .select_from(period.outerjoin(credits, credits.c.task_id == period.c.task_id))
        .cte("metric_rows")
    )


_COMPANY = object()
"""Key of the company's block, distinct from the measurer key None."""


def _counts(
    db: Session, rows, now: datetime, group_by: str, by_period: bool, by_measurer: bool
) -> dict:
    columns = _aggregates(rows, now)
    keys = []
    if by_period:
        keys.append(cast(func.date_trunc(group_by, rows.c.day), Date).label("period"))
    if by_measurer:
        keys.append(rows.c.measurer_key)
    statement = select(*keys, *columns.expressions).select_from(rows)
    if keys:
        statement = statement.group_by(*keys)
    found = {}
    for row in db.execute(statement):
        period = row.period if by_period else None
        measurer = row.measurer_key if by_measurer else _COMPANY
        found[(period, measurer)] = dict(zip(columns.names, row[len(keys) :], strict=True))
    return found


_ZERO = {
    name: 0
    for name in (
        "conducted_total",
        "conducted_primary",
        "conducted_additional",
        "conducted_legacy",
        "upcoming",
        "overdue",
        "visit_days",
        "without_result_completed",
        "without_result_not_completed",
        "no_outcome",
        "duplicates",
        "sales",
    )
}


def _block(counts: dict | None, days: int) -> dict:
    counts = counts or _ZERO
    conducted = counts["conducted_total"]
    return {
        "conducted": {
            "total": conducted,
            "primary": counts["conducted_primary"],
            "additional": counts["conducted_additional"],
            "legacy": counts["conducted_legacy"],
        },
        "planned": {"upcoming": counts["upcoming"], "overdue": counts["overdue"]},
        "visit_days": counts["visit_days"],
        "sales": counts["sales"],
        "sales_percent": percent(counts["sales"], conducted),
        "per_visit_day": ratio(conducted, counts["visit_days"]),
        "per_week_avg": ratio(conducted * 7, days),
        "data_quality": {
            "without_site_visit_result": {
                "completed": counts["without_result_completed"],
                "not_completed": counts["without_result_not_completed"],
            },
            "no_outcome": counts["no_outcome"],
            "duplicates": counts["duplicates"],
        },
    }


def _measurer_order(key: str | None) -> tuple[bool, str]:
    return key is None, key or ""


def _section(counts: dict, period: date | None, measurers: list[str | None], days: int) -> dict:
    return {
        "company": _block(counts.get((period, _COMPANY)), days),
        "measurers": [
            {"measurer_key": key, **_block(counts.get((period, key)), days)} for key in measurers
        ],
    }


def data_as_of(db: Session) -> datetime | None:
    """Latest successful stream read, always in UTC: the DB session's time zone
    must not show through the API."""
    value = db.scalar(select(func.max(MeasurementsSyncState.last_success_at)))
    return None if value is None else value.astimezone(timezone.utc)


def compute_metrics(
    db: Session,
    *,
    date_from: date,
    date_to: date,
    group_by: str,
    measurer: str | None,
    now: datetime,
) -> dict:
    validate_range(date_from, date_to)
    start, end = align(date_from, date_to, group_by)
    today = today_new_york(now)
    rows = _rows_cte(start, end, measurer)

    counts = {}
    for by_period in (True, False):
        for by_measurer in (True, False):
            counts.update(_counts(db, rows, now, group_by, by_period, by_measurer))

    if measurer is not None:
        measurers = [measurer]
    else:
        present = {key for _period, key in counts if key is not _COMPANY}
        measurers = sorted(present, key=_measurer_order)

    period_list = []
    total_days = 0
    for period_start, period_end in periods(start, end, group_by):
        days = elapsed_days(period_start, period_end, today)
        total_days += days
        period_list.append(
            {
                "period_start": period_start.isoformat(),
                "period_end": period_end.isoformat(),
                "days": days,
                "is_partial": period_start <= today <= period_end,
                **_section(counts, period_start, measurers, days),
            }
        )

    return {
        "timezone": TIMEZONE_NAME,
        "requested": {"from": date_from.isoformat(), "to": date_to.isoformat()},
        "from": start.isoformat(),
        "to": end.isoformat(),
        "group_by": group_by,
        "data_as_of": data_as_of(db),
        "outcomes_stale": count_stale_outcomes(db),
        "periods": period_list,
        "total": {
            "days": total_days,
            "is_partial": start <= today <= end,
            **_section(counts, None, measurers, total_days),
        },
    }


_TENTH = Decimal("0.1")


def share(numerator: Decimal | int, denominator: Decimal | int) -> Decimal | None:
    """Percent with one decimal, ROUND_HALF_UP; None for a zero denominator."""
    if not denominator:
        return None
    value = Decimal(numerator) * 100 / Decimal(denominator)
    return value.quantize(_TENTH, rounding=ROUND_HALF_UP)


def _money_block(
    evaluated: list[Decimal | None], sold: list[Decimal | None], conducted: int
) -> dict:
    evaluated_cost = sum((cost for cost in evaluated if cost is not None), Decimal(0))
    sold_cost = sum((cost for cost in sold if cost is not None), Decimal(0))
    return {
        "evaluated_leads": len(evaluated),
        "evaluated_cost": evaluated_cost,
        "evaluated_without_cost": sum(1 for cost in evaluated if cost is None),
        "sold": len(sold),
        "sold_cost": sold_cost,
        "sold_without_cost": sum(1 for cost in sold if cost is None),
        "conversion_count": share(len(sold), conducted),
        "conversion_cost": share(sold_cost, evaluated_cost),
    }


def compute_sales_report(db: Session, *, body: dict, measurer: str | None) -> dict:
    """Structure Cost figures for the PDF (ADR-0064) over the rows of `body`,
    the `compute_metrics` response of the same filter (its aligned range).

    «Оценено» — the leads of conducted visits, each lead once per measurer
    and once for the company; «Продано» — the leads whose sale is credited to
    a conducted visit of the range (ADR-0062). A lead without Structure Cost
    adds nothing to a sum and is counted in `*_without_cost`."""
    rows = _rows_cte(date.fromisoformat(body["from"]), date.fromisoformat(body["to"]), measurer)
    statement = (
        select(
            rows.c.measurer_key,
            rows.c.lead_id,
            rows.c.day,
            rows.c.scheduled_at,
            rows.c.task_id,
            rows.c.sold_at,
            _LEADS.c.deal_number,
            _LEADS.c.structure_cost,
        )
        .select_from(rows.outerjoin(_LEADS, _LEADS.c.lead_id == rows.c.lead_id))
        .where(_conducted(rows))
        .order_by(rows.c.day, rows.c.scheduled_at, rows.c.task_id)
    )
    found = list(db.execute(statement))

    def evaluated(selected) -> list[Decimal | None]:
        costs = {}
        for row in selected:
            costs.setdefault(row.lead_id, row.structure_cost)
        return list(costs.values())

    sold_rows = [row for row in found if row.sold_at is not None]
    conducted = {
        item["measurer_key"]: item["conducted"]["total"] for item in body["total"]["measurers"]
    }
    return {
        "company": _money_block(
            evaluated(found),
            [row.structure_cost for row in sold_rows],
            body["total"]["company"]["conducted"]["total"],
        ),
        "measurers": {
            key: _money_block(
                evaluated(row for row in found if row.measurer_key == key),
                [row.structure_cost for row in sold_rows if row.measurer_key == key],
                total,
            )
            for key, total in conducted.items()
        },
        "sold": [
            {
                "measurer_key": row.measurer_key,
                "lead_id": row.lead_id,
                "deal_number": row.deal_number,
                "structure_cost": row.structure_cost,
                "visit_day": row.day,
            }
            for row in sold_rows
        ],
    }


def conversion_gap(report: dict) -> tuple[str, str, Decimal] | None:
    """(best, worst measurer key, how many times higher) by conversion by
    count, for the PDF's sentence; None with fewer than two measurers having
    one or a zero lowest conversion."""
    rated = [
        (block["conversion_count"], key)
        for key, block in report["measurers"].items()
        if block["conversion_count"] is not None
    ]
    if len(rated) < 2:
        return None
    rated.sort(key=lambda item: item[0], reverse=True)
    (best, best_key), (worst, worst_key) = rated[0], rated[-1]
    if not worst or best == worst:
        return None
    return best_key, worst_key, (best / worst).quantize(_TENTH, rounding=ROUND_HALF_UP)


def list_visits(
    db: Session,
    *,
    date_from: date,
    date_to: date,
    measurer: str | None,
    kind: str | None,
    limit: int,
) -> list[dict]:
    """Per-visit detail without alignment. Identifiers and outcomes only (В§5)."""
    validate_range(date_from, date_to)
    credits = _credits_cte()
    statement = (
        select(
            _OUTCOMES.c.task_id,
            _OUTCOMES.c.lead_id,
            _DAY.label("local_date"),
            _OUTCOMES.c.measurer_key,
            _VISITS.c.kind,
            _OUTCOMES.c.result_source,
            # The result field first; the funnel gives legacy outcomes and the
            # fallback of a site_visit visit without a result (ADR-0060).
            func.coalesce(_OUTCOMES.c.site_visit_outcome, _OUTCOMES.c.funnel_outcome).label(
                "outcome"
            ),
            and_(
                _OUTCOMES.c.result_source == "site_visit",
                _OUTCOMES.c.site_visit_outcome.is_(None),
                _OUTCOMES.c.funnel_outcome.is_not(None),
            ).label("outcome_by_funnel"),
            _VISITS.c.is_completed,
            _OUTCOMES.c.is_duplicate,
            _LEADS.c.deal_number,
            _LEADS.c.structure_cost,
            # ADR-0062: the visit the lead's sale is credited to.
            credits.c.task_id.is_not(None).label("sale_credited"),
            cast(credits.c.sold_at.op("AT TIME ZONE")(TIMEZONE_NAME), Date).label("sold_on"),
        )
        .select_from(
            _OUTCOMES.join(_VISITS, _VISITS.c.task_id == _OUTCOMES.c.task_id)
            .outerjoin(_LEADS, _LEADS.c.lead_id == _OUTCOMES.c.lead_id)
            .outerjoin(credits, credits.c.task_id == _OUTCOMES.c.task_id)
        )
        .where(_VISITS.c.deleted_at.is_(None), _DAY.between(date_from, date_to), _KNOWN_MEASURER)
        .order_by(_DAY, _VISITS.c.scheduled_at, _OUTCOMES.c.task_id)
        .limit(limit)
    )
    if measurer is not None:
        statement = statement.where(_OUTCOMES.c.measurer_key == measurer)
    if kind is not None:
        statement = statement.where(_VISITS.c.kind == kind)
    return [dict(row._mapping) for row in db.execute(statement)]
