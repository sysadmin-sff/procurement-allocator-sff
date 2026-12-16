"""Periods, lanes, counters and overlaps (design §6.3, spec §5.6–§5.8).

Pure functions. Lanes are assigned over every active work of a crew, not only
the visible ones, so a bar keeps its lane while the view moves; lanes unused in
the window are then compacted.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

Period = Literal["week", "month", "quarter"]

MONTHS = (
    "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
)  # fmt: skip
MONTHS_SHORT = (
    "янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек",
)  # fmt: skip
QUARTERS = ("I", "II", "III", "IV")


def _month_end(year: int, month: int) -> date:
    first_next = date(year + month // 12, month % 12 + 1, 1)
    return first_next - timedelta(days=1)


def period_bounds(period: Period, anchor: date) -> tuple[date, date]:
    if period == "week":
        start = anchor - timedelta(days=anchor.weekday())
        return start, start + timedelta(days=6)
    if period == "month":
        return anchor.replace(day=1), _month_end(anchor.year, anchor.month)
    first_month = (anchor.month - 1) // 3 * 3 + 1
    return date(anchor.year, first_month, 1), _month_end(anchor.year, first_month + 2)


def period_label(period: Period, start: date) -> str:
    if period == "month":
        return f"{MONTHS[start.month - 1]} {start.year}"
    if period == "quarter":
        return f"{QUARTERS[(start.month - 1) // 3]} кв. {start.year}"
    end = start + timedelta(days=6)
    if start.year != end.year:
        return (
            f"{start.day} {MONTHS_SHORT[start.month - 1]} {start.year} – "
            f"{end.day} {MONTHS_SHORT[end.month - 1]} {end.year}"
        )
    if start.month != end.month:
        return (
            f"{start.day} {MONTHS_SHORT[start.month - 1]} – "
            f"{end.day} {MONTHS_SHORT[end.month - 1]} {end.year}"
        )
    return f"{start.day}–{end.day} {MONTHS_SHORT[start.month - 1]} {start.year}"


@dataclass(frozen=True)
class LayoutWork:
    id: str
    crew_id: str
    start: date
    finish: date


@dataclass(frozen=True)
class LayoutCrew:
    id: str
    counts: bool
    """True only for real crews: plan and test rows stay out of counters and overlaps."""


@dataclass
class BarLayout:
    work_id: str
    lane: int
    col_start: int
    col_end: int
    cut_left: bool
    cut_right: bool
    overlap: bool


@dataclass
class CrewLayout:
    crew_id: str
    lanes: int
    busy_days: int
    bars: list[BarLayout] = field(default_factory=list)


@dataclass
class TimelineLayout:
    window_start: date
    window_end: date
    crews: list[CrewLayout]
    per_day: list[int]
    period_crew_days: int


def _order(work: LayoutWork) -> tuple:
    return work.start, work.finish, work.id


def assign_lanes(works: Sequence[LayoutWork]) -> dict[str, int]:
    """Greedy: the first lane whose last work ended strictly before this start."""
    lane_end: list[date] = []
    lanes: dict[str, int] = {}
    for work in sorted(works, key=_order):
        lane = next((i for i, end in enumerate(lane_end) if end < work.start), None)
        if lane is None:
            lane = len(lane_end)
            lane_end.append(work.finish)
        else:
            lane_end[lane] = work.finish
        lanes[work.id] = lane
    return lanes


def _overlapping(works: Sequence[LayoutWork]) -> set[str]:
    found: set[str] = set()
    ordered = sorted(works, key=_order)
    for i, first in enumerate(ordered):
        for second in ordered[i + 1 :]:
            if second.start > first.finish:
                break
            found.update((first.id, second.id))
    return found


def _days(start: date, end: date) -> set[date]:
    return (
        {start + timedelta(days=i) for i in range((end - start).days + 1)}
        if start <= end
        else set()
    )


def build_layout(
    crews: Sequence[LayoutCrew],
    works: Sequence[LayoutWork],
    period: tuple[date, date],
    window: tuple[date, date],
) -> TimelineLayout:
    window_start, window_end = window
    period_start, period_end = period
    width = (window_end - window_start).days + 1
    by_crew: dict[str, list[LayoutWork]] = defaultdict(list)
    for work in works:
        by_crew[work.crew_id].append(work)

    per_day = [0] * width
    period_crew_days = 0
    result: list[CrewLayout] = []
    for crew in crews:
        crew_works = by_crew.get(crew.id, [])
        lanes = assign_lanes(crew_works)
        overlap = _overlapping(crew_works) if crew.counts else set()
        visible = [w for w in crew_works if w.start <= window_end and w.finish >= window_start]
        compact = {lane: i for i, lane in enumerate(sorted({lanes[w.id] for w in visible}))}

        bars = [
            BarLayout(
                work_id=w.id,
                lane=compact[lanes[w.id]],
                col_start=(max(w.start, window_start) - window_start).days,
                col_end=(min(w.finish, window_end) - window_start).days,
                cut_left=w.start < window_start,
                cut_right=w.finish > window_end,
                overlap=w.id in overlap,
            )
            for w in sorted(visible, key=_order)
        ]

        period_busy: set[date] = set()
        window_busy: set[date] = set()
        for w in crew_works:
            period_busy |= _days(max(w.start, period_start), min(w.finish, period_end))
            window_busy |= _days(max(w.start, window_start), min(w.finish, window_end))
        if crew.counts:
            period_crew_days += len(period_busy)
            for day in window_busy:
                per_day[(day - window_start).days] += 1

        result.append(
            CrewLayout(
                crew_id=crew.id, lanes=max(1, len(compact)), busy_days=len(period_busy), bars=bars
            )
        )

    return TimelineLayout(
        window_start=window_start,
        window_end=window_end,
        crews=result,
        per_day=per_day,
        period_crew_days=period_crew_days,
    )
