"""Gantt settings API, admin only (design §8.3, plan Task 10)."""

from datetime import date, datetime, timezone

import pytest
from sqlalchemy import select

from app.gantt.config import GanttSettings
from app.gantt.models import GanttCrew, GanttSection, GanttStatusGroup
from app.gantt.store import apply_lead, sync_reference
from tests.gantt.leads import FIELDS, make_lead

pytestmark = pytest.mark.usefixtures("restore_seeds")

NOW = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
SETTINGS = GanttSettings(_env_file=None)


def select_field(field_id, *enums):
    return {
        "id": field_id,
        "enums": [{"id": e, "value": label, "sort": i} for i, (e, label) in enumerate(enums)],
    }


@pytest.fixture
def crews(api_db):
    db, _ = api_db
    sync_reference(
        db,
        [
            select_field(FIELDS.crew, (10, "Бригада 1"), (11, "Бригада 2")),
            select_field(FIELDS.mount_status, (901, "Утверждён"), (902, "Инспекция не пройдена")),
        ],
        FIELDS,
        NOW,
    )
    db.flush()
    by_name = {crew.name: crew for crew in db.scalars(select(GanttCrew))}
    return db, by_name


def group_named(db, name):
    return db.scalars(select(GanttStatusGroup).where(GanttStatusGroup.name == name)).one()


def section_named(db, name):
    return db.scalars(select(GanttSection).where(GanttSection.name == name)).one()


def test_settings_admin_only(login):
    assert login("employee").get("/gantt/settings").status_code == 403
    employee = login("employee")
    assert (
        employee.patch("/gantt/settings/general", json={"show_overlaps": True}).status_code == 403
    )

    response = login("admin").get("/gantt/settings")

    assert response.status_code == 200
    body = response.json()
    assert {s["name"] for s in body["sections"]} >= {"Бетон", "Монтаж"}
    assert any(g["role"] == "empty" for g in body["groups"])
    assert "show_overlaps" in body["general"]


def test_settings_lists_crews_with_bindings_and_status_values(login, crews):
    body = login("admin").get("/gantt/settings").json()

    crew = next(c for c in body["crews"] if c["name"] == "Бригада 1")
    assert crew["bindings"] == [
        {"field_id": FIELDS.crew, "enum_id": 10, "amo_label": "Бригада 1", "missing_since": None}
    ]
    assert "Инспекция не пройдена" in [v["label"] for v in body["status_values"]]


def test_reorder_crews(login, crews):
    db, by_name = crews
    admin = login("admin")
    concrete = section_named(db, "Бетон")
    first, second = by_name["Бригада 1"], by_name["Бригада 2"]

    response = admin.put(
        "/gantt/settings/crews/order",
        json=[
            {"id": str(second.id), "section_id": str(first.section_id), "sort": 1},
            {"id": str(first.id), "section_id": str(concrete.id), "sort": 2},
        ],
    )

    assert response.status_code == 200
    db.expire_all()
    assert db.get(GanttCrew, second.id).sort == 1
    assert db.get(GanttCrew, first.id).section_id == concrete.id
    assert db.get(GanttCrew, first.id).sort == 2


def test_reorder_unknown_crew_404(login, crews):
    response = login("admin").put(
        "/gantt/settings/crews/order",
        json=[{"id": "00000000-0000-0000-0000-000000000001", "section_id": None, "sort": 1}],
    )
    assert response.status_code == 404


def test_patch_crew_flags(login, crews):
    db, by_name = crews
    crew = by_name["Бригада 2"]

    response = login("admin").patch(
        f"/gantt/settings/crews/{crew.id}",
        json={"kind": "test", "hidden": True, "needs_review": False, "name": "Тест"},
    )

    assert response.status_code == 200
    db.expire_all()
    stored = db.get(GanttCrew, crew.id)
    assert (stored.kind, stored.hidden, stored.needs_review, stored.name) == (
        "test",
        True,
        False,
        "Тест",
    )


def test_cannot_retype_plan_crew(login, api_db):
    db, _ = api_db
    plan = db.scalars(select(GanttCrew).where(GanttCrew.kind == "plan")).first()

    response = login("admin").patch(f"/gantt/settings/crews/{plan.id}", json={"kind": "crew"})

    assert response.status_code == 422
    db.expire_all()
    assert db.get(GanttCrew, plan.id).kind == "plan"


def test_section_crud_and_delete_nonempty_409(login, crews):
    db, by_name = crews
    admin = login("admin")

    created = admin.post("/gantt/settings/sections", json={"name": "Покраска"})
    assert created.status_code == 201
    section_id = created.json()["id"]
    renamed = admin.patch(f"/gantt/settings/sections/{section_id}", json={"name": "Окраска"})
    assert renamed.json()["name"] == "Окраска"
    assert admin.post("/gantt/settings/sections", json={"name": "Окраска"}).status_code == 409

    mount = by_name["Бригада 1"].section_id
    assert admin.delete(f"/gantt/settings/sections/{mount}").status_code == 409
    assert admin.delete(f"/gantt/settings/sections/{section_id}").status_code == 204
    db.expire_all()
    assert db.get(GanttSection, mount) is not None


def test_sync_sections_can_be_renamed_not_deleted(login, api_db):
    db, _ = api_db
    concrete = section_named(db, "Бетон")
    admin = login("admin")
    plan = db.scalars(select(GanttCrew).where(GanttCrew.section_id == concrete.id)).all()
    admin.put(
        "/gantt/settings/crews/order",
        json=[{"id": str(c.id), "section_id": None, "sort": c.sort} for c in plan],
    )

    assert admin.delete(f"/gantt/settings/sections/{concrete.id}").status_code == 409
    renamed = admin.patch(f"/gantt/settings/sections/{concrete.id}", json={"name": "Фундамент"})
    assert renamed.json()["key"] == "concrete"


def test_group_crud_and_color_validation(login, api_db):
    admin = login("admin")

    bad = admin.post(
        "/gantt/settings/groups", json={"name": "Плохой", "bg": "red", "fg": "#FFFFFF"}
    )
    assert bad.status_code == 422

    created = admin.post(
        "/gantt/settings/groups", json={"name": "Покраска", "bg": "#123456", "fg": "#ffffff"}
    )
    assert created.status_code == 201
    group = created.json()
    assert group["role"] == "normal"
    assert group["fg"] == "#FFFFFF"
    assert admin.delete(f"/gantt/settings/groups/{group['id']}").status_code == 204


def test_service_group_not_deletable(login, api_db):
    db, _ = api_db
    empty = db.scalars(select(GanttStatusGroup).where(GanttStatusGroup.role == "empty")).one()
    admin = login("admin")

    assert admin.delete(f"/gantt/settings/groups/{empty.id}").status_code == 409
    assert (
        admin.patch(f"/gantt/settings/groups/{empty.id}", json={"hide_on_gantt": True}).status_code
        == 422
    )
    assert admin.put(f"/gantt/settings/groups/{empty.id}/members", json=["X"]).status_code == 422
    renamed = admin.patch(f"/gantt/settings/groups/{empty.id}", json={"name": "Пусто"})
    assert renamed.status_code == 200


def test_member_moves_between_groups(login, api_db):
    db, _ = api_db
    assigned = group_named(db, "Назначено")
    preliminary = group_named(db, "Предварительно")
    admin = login("admin")

    response = admin.put(
        f"/gantt/settings/groups/{preliminary.id}/members", json=["  УТВЕРЖДЁН ", "Новый"]
    )

    assert response.status_code == 200
    body = admin.get("/gantt/settings").json()
    groups = {g["id"]: g for g in body["groups"]}
    preliminary_members = [m["status_norm"] for m in groups[str(preliminary.id)]["members"]]
    assert sorted(preliminary_members) == ["новый", "утвержден"]
    assert "утвержден" not in [m["status_norm"] for m in groups[str(assigned.id)]["members"]]


def test_general_settings(login, api_db):
    admin = login("admin")

    response = admin.patch(
        "/gantt/settings/general",
        json={"show_overlaps": True, "no_concrete_values": ["Сами", " Сами ", ""]},
    )

    assert response.status_code == 200
    assert response.json() == {
        "show_overlaps": True,
        "no_concrete_values": ["Сами"],
        "track_from": "2026-10-01",
        "applies_after_sync": True,
    }


def test_track_from_is_stored_as_first_of_month(login, api_db):
    admin = login("admin")

    response = admin.patch("/gantt/settings/general", json={"track_from": "2026-11-15"})

    assert response.status_code == 200
    assert response.json()["track_from"] == "2026-11-01"
    assert response.json()["applies_after_sync"] is False
    assert admin.get("/gantt/settings").json()["general"]["track_from"] == "2026-11-01"
    assert admin.patch("/gantt/settings/general", json={"track_from": "осень"}).status_code == 422


def test_timeline_reflects_new_color(login, crews):
    db, _ = crews
    apply_lead(
        db,
        make_lead(
            1,
            deal_number="#1",
            crew=("Бригада 1", 10),
            mount_plan=date(2026, 12, 1),
            mount_days=2,
            mount_status=("Утверждён", 901),
        ),
        SETTINGS,
        [],
        NOW,
    )
    db.flush()
    assigned = group_named(db, "Назначено")
    admin = login("admin")

    patched = admin.patch(f"/gantt/settings/groups/{assigned.id}", json={"bg": "#010203"})
    assert patched.status_code == 200

    timeline = admin.get("/gantt/timeline", params={"period": "month", "anchor": "2026-12-01"})
    bars = [bar for s in timeline.json()["sections"] for c in s["crews"] for bar in c["bars"]]
    assert [bar["bg"] for bar in bars] == ["#010203"]
