"""Read-only timeline API (design §8.1, §6.3)."""

from datetime import date, datetime, timezone

import pytest

from app.gantt.config import GanttSettings
from app.gantt.models import GanttCrew, GanttCrewBinding, GanttSettingsRow, GanttSyncState
from app.gantt.store import apply_lead, sync_reference
from app.gantt.timeline import TimelineParams, load_timeline
from tests.gantt.leads import FIELDS, make_lead

NOW = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
SETTINGS = GanttSettings(_env_file=None)
NO_CONCRETE = ["Клиент делает самостоятельно"]
DEC = {"period": "month", "anchor": "2026-12-01"}


def select_field(field_id, *enums):
    return {
        "id": field_id,
        "enums": [{"id": e, "value": label, "sort": i} for i, (e, label) in enumerate(enums)],
    }


@pytest.fixture
def seeded(api_db):
    db, _ = api_db
    sync_reference(
        db,
        [
            select_field(FIELDS.crew, (10, "Бригада 1"), (11, "Бригада 2"), (12, "Бригада - Тест")),
            select_field(FIELDS.concrete_partner, (21, "Рори")),
            select_field(FIELDS.mount_status, (901, "Утвержден"), (902, "Инспекция не пройдена")),
        ],
        FIELDS,
        NOW,
    )

    def add(lead_id, **values):
        values.setdefault("deal_number", f"#{lead_id}")
        apply_lead(db, make_lead(lead_id, **values), SETTINGS, NO_CONCRETE, NOW)

    add(
        1,
        crew=("Бригада 1", 10),
        mount_plan=date(2026, 12, 1),
        mount_days=5,
        mount_status=("Утвержден", 901),
        materials_status=("Заказано", 51),
        region=("2 - North", 41),
    )
    add(
        2,
        crew=("Бригада 1", 10),
        mount_plan=date(2026, 12, 3),
        mount_days=3,
        mount_status=("Утвержден", 901),
        region=("3 - Miami", 42),
    )
    add(3, mount_plan=date(2026, 12, 10), mount_days=2)  # no crew → ПЛАН (М)
    add(4, dop_date_1=date(2026, 12, 20), dop_days_1="2", dop_comment_1="Рескрин")  # → ПЛАН (Д)
    add(
        5,
        crew=("Бригада 2", 11),
        mount_plan=date(2026, 12, 5),
        mount_days=1,
        mount_status=("Не делаем", 903),
    )
    add(6, crew=("Бригада - Тест", 12), mount_plan=date(2026, 12, 5), mount_days=1)
    add(7, concrete_partner=("Рори", 21), concrete_start=date(2026, 11, 29), concrete_days=4)
    add(8, dop_date_2=date(2026, 12, 5), dop_days_2="много")  # flagged
    db.flush()
    return db


def crews_by_name(body):
    return {crew["name"]: crew for section in body["sections"] for crew in section["crews"]}


def test_timeline_month_basic(seeded, login):
    response = login().get("/gantt/timeline", params=DEC)
    assert response.status_code == 200
    body = response.json()
    assert body["period"] == {
        "kind": "month",
        "start": "2026-12-01",
        "end": "2026-12-31",
        "label": "Декабрь 2026",
    }
    assert len(body["days"]) == 31
    assert body["days"][0] == {
        "date": "2026-12-01",
        "day": 1,
        "weekday": "Вт",
        "is_weekend": False,
        "is_day_off": False,
        "is_today": False,
    }
    assert [s["name"] for s in body["sections"]] == ["Бетон", "Монтаж"]
    crews = crews_by_name(body)
    first = crews["Бригада 1"]
    assert first["lanes"] == 2
    assert first["busy_days"] == 5
    bars = {bar["label"]: bar for bar in first["bars"]}
    assert (bars["#1"]["lane"], bars["#2"]["lane"]) == (0, 1)
    assert (bars["#1"]["col_start"], bars["#1"]["col_end"]) == (0, 4)
    assert bars["#1"]["finish"] == "2026-12-05"
    assert (bars["#1"]["bg"], bars["#1"]["fg"]) == ("#43A047", "#FFFFFF")
    assert bars["#1"]["status"] == "Утвержден"
    assert bars["#1"]["materials_status"] == "Заказано"
    assert bars["#1"]["deal_url"] == "https://screenfactory.amocrm.ru/leads/detail/1"
    assert body["per_day"][:3] == [2, 2, 1]  # Бригада 1 + Рори; ПЛАН excluded
    assert body["period_crew_days"] == 5 + 2 + 1  # Бригада 1, Рори, Бригада - Тест
    assert body["show_overlaps"] is False
    assert "overlap" not in bars["#1"] or bars["#1"]["overlap"] is False


def test_concrete_cut_left_and_label(seeded, login):
    body = login().get("/gantt/timeline", params=DEC).json()
    [bar] = crews_by_name(body)["Рори"]["bars"]
    assert bar["label"] == "#7 бетон"
    assert (bar["cut_left"], bar["col_start"], bar["col_end"]) == (True, 0, 1)


def test_plan_substitution(seeded, login):
    crews = crews_by_name(login().get("/gantt/timeline", params=DEC).json())
    assert [b["label"] for b in crews["ПЛАН (М)"]["bars"]] == ["#3"]
    [dop] = crews["ПЛАН (Д)"]["bars"]
    assert (dop["label"], dop["comment"], dop["status"]) == ("#4 доп 1", "Рескрин", "Доп работы")
    assert dop["bg"] == "#1E88E5"
    assert crews["ПЛАН (Б)"]["bars"] == []


def test_hidden_status_not_shown(seeded, login):
    crews = crews_by_name(login().get("/gantt/timeline", params=DEC).json())
    assert crews["Бригада 2"]["bars"] == []


def test_legacy_test_crew_uses_only_hidden_flag(seeded, login):
    crew = seeded.query(GanttCrew).filter_by(name="Бригада - Тест").one()
    crew.kind = "test"
    seeded.commit()
    client = login()
    shown = client.get("/gantt/timeline", params=DEC).json()
    legacy = client.get("/gantt/timeline", params={**DEC, "include_test": "false"}).json()
    assert crews_by_name(legacy)["Бригада - Тест"]["kind"] == "crew"
    assert legacy["per_day"] == shown["per_day"]
    crew.hidden = True
    seeded.commit()
    hidden = client.get("/gantt/timeline", params=DEC).json()
    assert "Бригада - Тест" not in crews_by_name(hidden)
    assert shown["per_day"][4] == 2
    assert hidden["per_day"][4] == 1
    assert len(crews_by_name(shown)["Бригада - Тест"]["bars"]) == 1


def test_flagged_work_not_shown_but_counted_in_problems(seeded, login):
    client = login()
    body = client.get("/gantt/timeline", params=DEC).json()
    labels = [b["label"] for c in crews_by_name(body).values() for b in c["bars"]]
    assert "#8 доп 2" not in labels
    problems = client.get("/gantt/problems").json()
    assert [(w["label"], w["flags"]) for w in problems["works"]] == [("#8 доп 2", ["invalid_days"])]
    assert problems["new_statuses"] == ["Инспекция не пройдена"]
    assert body["problems_count"] == 2


def test_lead_leaving_pipelines_not_shown(seeded, login):
    lead = make_lead(
        1,
        pipeline_id=8740490,
        updated_at=1_790_000_500,
        deal_number="#1",
        crew=("Бригада 1", 10),
        mount_plan=date(2026, 12, 1),
        mount_days=5,
    )
    apply_lead(seeded, lead, SETTINGS, NO_CONCRETE, NOW)
    crews = crews_by_name(login().get("/gantt/timeline", params=DEC).json())
    assert [b["label"] for b in crews["Бригада 1"]["bars"]] == ["#2"]


def test_filters_section_and_work_type(seeded, login):
    client = login()
    body = client.get("/gantt/timeline", params=DEC).json()
    concrete = next(s for s in body["sections"] if s["name"] == "Бетон")
    only = client.get("/gantt/timeline", params={**DEC, "section_id": concrete["id"]}).json()
    assert [s["name"] for s in only["sections"]] == ["Бетон"]
    assert only["per_day"][0] == 1
    dop = client.get("/gantt/timeline", params={**DEC, "work_type": "dop"}).json()
    labels = [b["label"] for c in crews_by_name(dop).values() for b in c["bars"]]
    assert labels == ["#4 доп 1"]
    assert dop["period_crew_days"] == 0


def test_region_filter_and_regions_list(seeded, login):
    client = login()
    body = client.get("/gantt/timeline", params=DEC).json()
    assert body["regions"] == ["2 - North", "3 - Miami"]
    miami = client.get("/gantt/timeline", params={**DEC, "region": "3 - Miami"}).json()
    labels = [b["label"] for c in crews_by_name(miami).values() for b in c["bars"]]
    assert labels == ["#2"]


def test_group_filter(seeded, login):
    client = login()
    body = client.get("/gantt/timeline", params=DEC).json()
    dop_group = next(g for g in body["legend"] if g["name"] == "Доп. работы")
    only = client.get("/gantt/timeline", params={**DEC, "group_id": dop_group["group_id"]}).json()
    labels = [b["label"] for c in crews_by_name(only).values() for b in c["bars"]]
    assert labels == ["#4 доп 1"]


def test_legend_excludes_hidden_group(seeded, login):
    names = [g["name"] for g in login().get("/gantt/timeline", params=DEC).json()["legend"]]
    assert "Не показывать" not in names
    assert names[0] == "Назначено"


def test_overlaps_shown_when_enabled(seeded, login):
    seeded.get(GanttSettingsRow, 1).show_overlaps = True
    seeded.flush()
    body = login().get("/gantt/timeline", params=DEC).json()
    bars = {b["label"]: b for b in crews_by_name(body)["Бригада 1"]["bars"]}
    assert bars["#1"]["overlap"] is True and bars["#2"]["overlap"] is True
    seeded.get(GanttSettingsRow, 1).show_overlaps = False
    seeded.flush()


def test_needs_review_crew_flag(seeded, login):
    binding = seeded.get(GanttCrewBinding, (FIELDS.crew, 11))
    seeded.get(GanttCrew, binding.crew_id).needs_review = True
    seeded.flush()
    crews = crews_by_name(login().get("/gantt/timeline", params=DEC).json())
    assert crews["Бригада 2"]["needs_review"] is True


def test_synced_at_from_poll(seeded, login):
    seeded.add(
        GanttSyncState(stream="poll", last_success_at=NOW, consecutive_failures=0, counters={})
    )
    seeded.flush()
    assert (
        login()
        .get("/gantt/timeline", params=DEC)
        .json()["synced_at"]
        .startswith("2026-12-14T12:00")
    )


def test_today_flag_new_york(seeded):
    body = load_timeline(
        seeded, TimelineParams(period="week", anchor=date(2026, 12, 14)), date(2026, 12, 16)
    )
    assert [d["is_today"] for d in body.model_dump()["days"]] == [
        False,
        False,
        True,
        False,
        False,
        False,
        False,
    ]
    assert body.period.label == "14–20 дек 2026"


def test_work_card_has_deal_url(seeded, login):
    client = login()
    body = client.get("/gantt/timeline", params=DEC).json()
    bar = next(b for b in crews_by_name(body)["Бригада 1"]["bars"] if b["label"] == "#1")
    card = client.get(f"/gantt/works/{bar['work_id']}").json()
    assert card["deal_url"] == "https://screenfactory.amocrm.ru/leads/detail/1"
    assert card["crew_name"] == "Бригада 1"
    assert card["deal_name"] == "Deal"
    assert card["region"] == "2 - North"
    assert card["start"] == "2026-12-01" and card["finish"] == "2026-12-05"
    assert client.get("/gantt/works/00000000-0000-0000-0000-000000000000").status_code == 404


def test_status_endpoint(seeded, login):
    body = login("admin").get("/gantt/status").json()
    assert set(body) == {"last_sync_at", "streams", "recent"}


def test_missing_amo_fields_are_a_problem(api_db, login):
    db, _ = api_db
    db.add(
        GanttSyncState(
            stream="reference",
            last_status="config_error",
            counters={"field_missing:region": 531277, "transport_retries": 0},
        )
    )
    db.flush()
    client = login()

    problems = client.get("/gantt/problems").json()
    body = client.get("/gantt/timeline", params=DEC).json()

    assert problems["missing_fields"] == ["region"]
    assert body["problems_count"] == 1


def test_works_before_tracking_start_are_ignored(seeded, login):
    """Tracking starts at gantt_settings.track_from, 2026-10-01 (START_MONTH of the old gantt)."""
    db = seeded

    def add(lead_id, **values):
        apply_lead(
            db, make_lead(lead_id, deal_number=f"#{lead_id}", **values), SETTINGS, NO_CONCRETE, NOW
        )

    add(20, crew=("Бригада 1", 10), mount_plan=date(2026, 9, 10))  # old, incomplete
    add(21, crew=("Бригада 1", 10), mount_plan=date(2026, 9, 25), mount_days=3)  # ends 27.09
    add(22, crew=("Бригада 1", 10), mount_plan=date(2026, 9, 29), mount_days=5)  # ends 03.10
    add(23, crew=("Бригада 1", 10), mount_plan=date(2026, 10, 5))  # tracked, incomplete
    db.flush()
    client = login()

    problems = client.get("/gantt/problems").json()
    assert sorted(w["label"] for w in problems["works"]) == ["#23", "#8 доп 2"]

    body = client.get("/gantt/timeline", params={"period": "month", "anchor": "2026-10-01"}).json()
    bars = {b["label"]: b for b in crews_by_name(body)["Бригада 1"]["bars"]}
    assert set(bars) == {"#22"}
    assert bars["#22"]["cut_left"] is True
    assert body["problems_count"] == 3  # #23, #8 доп 2, new status


def test_anchor_before_tracking_start_is_clamped(seeded, login):
    body = login().get("/gantt/timeline", params={"period": "month", "anchor": "2026-08-15"}).json()
    assert body["track_from"] == "2026-10-01"
    assert body["period"]["start"] == "2026-10-01"


def test_shared_days_off_are_visual_only(seeded, login, restore_seeds):
    path = "/gantt/settings/days-off/2026-12-02"
    pm = login("project_manager")
    before = pm.get("/gantt/timeline", params=DEC).json()
    revision = pm.get("/gantt/revision").json()
    for role in ("employee", "gantt_viewer"):
        assert login(role).put(path, json={"marked": True}).status_code == 403
    assert pm.put("/gantt/settings/days-off/2026-12-05", json={"marked": True}).status_code == 422
    for _ in range(2):
        assert pm.put(path, json={"marked": True}).status_code == 200
    assert pm.get("/gantt/revision").json() != revision
    viewer = login("gantt_viewer")
    before["days"][1]["is_day_off"] = True
    assert pm.get("/gantt/timeline", params=DEC).json() == before
    assert viewer.get("/gantt/timeline", params=DEC).json()["days"][1]["is_day_off"]
    admin = login("admin")
    assert admin.put(path, json={"marked": False}).status_code == 200
    assert not viewer.get("/gantt/timeline", params=DEC).json()["days"][1]["is_day_off"]
    assert admin.get("/gantt/history").json()["total"] == 2


def test_each_work_shows_both_deal_statuses(api_db, login):
    db, _ = api_db
    start = date(2026, 12, 2)
    lead = make_lead(
        12,
        mount_plan=start,
        mount_days=2,
        concrete_start=start,
        concrete_days=2,
        dop_date_1=start,
        dop_days_1=1,
        shift_concrete_date_1=start,
        shift_concrete_days_1=1,
        mount_status=("Работают", 901),
        concrete_status=("Рекламация", 902),
    )
    apply_lead(db, lead, SETTINGS, NO_CONCRETE, NOW)
    db.commit()
    viewer = login("gantt_viewer")
    timeline = viewer.get("/gantt/timeline", params=DEC).json()
    bars = [b for s in timeline["sections"] for c in s["crews"] for b in c["bars"]]
    assert {b["kind"] for b in bars} == {"mount", "concrete", "dop_mount", "shift_concrete"}
    for bar in bars:
        assert bar["deal_statuses"] == ["Работают", "Рекламация"]
        card = viewer.get(f"/gantt/works/{bar['work_id']}").json()
        assert card["mount_status"]["label"] == "Работают"
        assert card["mount_status"]["bg"] == "#43A047"
        assert card["concrete_status"]["label"] == "Рекламация"
        assert card["concrete_status"]["bg"] == "#E53935"


def test_responsible_filter_covers_all_work_types_and_reassignment(api_db, login):
    from app.measurements.models import MeasurementsAmoUser

    db, _ = api_db
    user = MeasurementsAmoUser(amo_user_id=78123456, name="Jackie", synced_at=NOW, is_active=True)
    db.add(user)
    first = date(2026, 12, 2)
    lead = make_lead(
        101,
        mount_plan=first,
        mount_days=3,
        crew=("A", 9),
        dop_date_1=first,
        dop_days_1=1,
        shift_concrete_date_2=first,
        shift_concrete_days_2=1,
        concrete_start=first,
        concrete_days=2,
    )
    lead["responsible_user_id"] = user.amo_user_id
    another = make_lead(102, crew=("B", 10), mount_plan=first, mount_days=4)
    another["responsible_user_id"] = 78123457
    for item in (lead, another, make_lead(103, mount_plan=first, mount_days=1)):
        apply_lead(db, item, SETTINGS, [], NOW)
    db.commit()
    client = login("gantt_viewer")

    def filtered(uid):
        data = client.get("/gantt/timeline", params={**DEC, "responsible_id": uid}).json()
        return data, [b for c in crews_by_name(data).values() for b in c["bars"]]

    data, bars = filtered(user.amo_user_id)
    assert {b["kind"] for b in bars} == {"mount", "concrete", "dop_mount", "shift_concrete"}
    assert data["period_crew_days"] == 3
    assert {o["id"]: o["name"] for o in data["responsibles"]} == {
        78123456: "Jackie",
        78123457: "amoCRM №78123457",
        0: "Не указан",
    }
    assert [b["lead_id"] for b in filtered(0)[1]] == [103]
    path = f"/gantt/works/{bars[0]['work_id']}"
    assert client.get(path).json()["responsible_name"] == "Jackie"
    lead["responsible_user_id"] = 78123457
    apply_lead(db, lead, SETTINGS, [], NOW)
    db.commit()
    assert not filtered(user.amo_user_id)[1]
    assert len(filtered(78123457)[1]) == 5
    assert client.get(path).json()["responsible_name"] == "amoCRM №78123457"
    db.delete(user)
    db.commit()
