"""Period, lanes, counters, overlaps (design §6.3, spec §5.6–§5.8)."""

from datetime import date, timedelta

from app.gantt.layout import (
    LayoutCrew,
    LayoutWork,
    assign_lanes,
    build_layout,
    period_bounds,
    period_label,
)

D = date


def w(id_, crew, start, finish):
    return LayoutWork(id=id_, crew_id=crew, start=start, finish=finish)


DEC = (D(2026, 12, 1), D(2026, 12, 31))


def layout(works, crews=None, period=DEC, window=None):
    crews = crews or [LayoutCrew(id="c1", counts=True)]
    return build_layout(crews, works, period, window or period)


def bars(result, crew="c1"):
    [crew_layout] = [c for c in result.crews if c.crew_id == crew]
    return {bar.work_id: bar for bar in crew_layout.bars}, crew_layout


def test_period_bounds():
    assert period_bounds("week", D(2026, 12, 16)) == (D(2026, 12, 14), D(2026, 12, 20))
    assert period_bounds("month", D(2028, 2, 10)) == (D(2028, 2, 1), D(2028, 2, 29))
    assert period_bounds("quarter", D(2026, 11, 3)) == (D(2026, 10, 1), D(2026, 12, 31))
    assert period_bounds("quarter", D(2027, 1, 1)) == (D(2027, 1, 1), D(2027, 3, 31))


def test_period_label():
    assert period_label("month", D(2026, 12, 1)) == "Декабрь 2026"
    assert period_label("week", D(2026, 12, 14)) == "14–20 дек 2026"
    assert period_label("week", D(2026, 12, 28)) == "28 дек 2026 – 3 янв 2027"
    assert period_label("quarter", D(2026, 10, 1)) == "IV кв. 2026"


def test_lanes_greedy():
    lanes = assign_lanes(
        [
            w("A", "c1", D(2026, 12, 1), D(2026, 12, 5)),
            w("B", "c1", D(2026, 12, 3), D(2026, 12, 7)),
            w("C", "c1", D(2026, 12, 6), D(2026, 12, 8)),
        ]
    )
    assert lanes == {"A": 0, "B": 1, "C": 0}


def test_touching_works_new_lane():
    lanes = assign_lanes(
        [w("A", "c1", D(2026, 12, 1), D(2026, 12, 5)), w("B", "c1", D(2026, 12, 5), D(2026, 12, 6))]
    )
    assert lanes == {"A": 0, "B": 1}


def test_lane_stable_across_windows():
    works = [
        w("A", "c1", D(2026, 11, 20), D(2026, 12, 3)),
        w("B", "c1", D(2026, 11, 25), D(2026, 12, 10)),
        w("C", "c1", D(2026, 12, 5), D(2026, 12, 6)),
    ]
    nov = (D(2026, 11, 1), D(2026, 11, 30))
    in_nov, _ = bars(layout(works, period=nov))
    in_dec, _ = bars(layout(works))
    assert (in_nov["A"].lane, in_nov["B"].lane) == (0, 1)
    assert (in_dec["A"].lane, in_dec["B"].lane, in_dec["C"].lane) == (0, 1, 0)


def test_unused_lanes_compacted():
    works = [
        w("A", "c1", D(2026, 11, 1), D(2026, 11, 30)),
        w("B", "c1", D(2026, 11, 20), D(2026, 12, 2)),
    ]
    by_id, crew = bars(layout(works))
    assert set(by_id) == {"B"}
    assert by_id["B"].lane == 0
    assert crew.lanes == 1


def test_crew_without_works_has_one_lane():
    _, crew = bars(layout([]))
    assert (crew.lanes, crew.busy_days, crew.bars) == (1, 0, [])


def test_cut_flags():
    by_id, _ = bars(layout([w("A", "c1", D(2026, 11, 28), D(2026, 12, 3))]))
    bar = by_id["A"]
    assert (bar.col_start, bar.col_end, bar.cut_left, bar.cut_right) == (0, 2, True, False)
    by_id, _ = bars(layout([w("B", "c1", D(2026, 12, 30), D(2027, 1, 2))]))
    assert (by_id["B"].col_start, by_id["B"].col_end, by_id["B"].cut_right) == (29, 30, True)


def test_busy_days_union_and_period():
    works = [
        w("A", "c1", D(2026, 12, 1), D(2026, 12, 5)),
        w("B", "c1", D(2026, 12, 3), D(2026, 12, 7)),
    ]
    _, crew = bars(layout(works))
    assert crew.busy_days == 7
    _, crew = bars(layout([w("C", "c1", D(2026, 11, 29), D(2026, 12, 2))]))
    assert crew.busy_days == 2


def test_counters_use_period_but_per_day_uses_window():
    window = (D(2026, 11, 30), D(2027, 1, 1))
    result = layout([w("A", "c1", D(2026, 11, 30), D(2026, 12, 1))], window=window)
    assert result.window_start == D(2026, 11, 30)
    assert len(result.per_day) == 33
    assert result.per_day[:3] == [1, 1, 0]
    assert result.period_crew_days == 1


def test_plan_and_test_crews_excluded_from_counts():
    crews = [LayoutCrew(id="c1", counts=True), LayoutCrew(id="plan", counts=False)]
    works = [
        w("A", "c1", D(2026, 12, 1), D(2026, 12, 2)),
        w("P", "plan", D(2026, 12, 1), D(2026, 12, 4)),
    ]
    result = layout(works, crews=crews)
    assert result.per_day[:4] == [1, 1, 0, 0]
    assert result.period_crew_days == 2
    _, plan = bars(result, "plan")
    assert plan.busy_days == 4


def test_two_crews_same_day_counted_twice():
    crews = [LayoutCrew(id="c1", counts=True), LayoutCrew(id="c2", counts=True)]
    works = [
        w("A", "c1", D(2026, 12, 1), D(2026, 12, 1)),
        w("B", "c2", D(2026, 12, 1), D(2026, 12, 1)),
    ]
    result = layout(works, crews=crews)
    assert result.per_day[0] == 2
    assert [c.crew_id for c in result.crews] == ["c1", "c2"]


def test_overlap_flag():
    crews = [LayoutCrew(id="c1", counts=True), LayoutCrew(id="plan", counts=False)]
    works = [
        w("A", "c1", D(2026, 12, 1), D(2026, 12, 5)),
        w("B", "c1", D(2026, 12, 5), D(2026, 12, 6)),
        w("C", "c1", D(2026, 12, 10), D(2026, 12, 11)),
        w("P1", "plan", D(2026, 12, 1), D(2026, 12, 5)),
        w("P2", "plan", D(2026, 12, 2), D(2026, 12, 3)),
    ]
    result = layout(works, crews=crews)
    by_id, _ = bars(result)
    assert (by_id["A"].overlap, by_id["B"].overlap, by_id["C"].overlap) == (True, True, False)
    plan, _ = bars(result, "plan")
    assert not plan["P1"].overlap and not plan["P2"].overlap


def test_overlap_detected_outside_window():
    works = [
        w("A", "c1", D(2026, 11, 20), D(2026, 12, 2)),
        w("B", "c1", D(2026, 11, 25), D(2026, 11, 26)),
    ]
    by_id, _ = bars(layout(works))
    assert by_id["A"].overlap is True


def test_single_day_work():
    by_id, crew = bars(layout([w("A", "c1", D(2026, 12, 9), D(2026, 12, 9))]))
    assert (by_id["A"].col_start, by_id["A"].col_end) == (8, 8)
    assert crew.busy_days == 1


def test_window_length_matches_days():
    window = (D(2026, 12, 14), D(2026, 12, 14) + timedelta(days=6))
    assert len(layout([], window=window, period=window).per_day) == 7
