"""Crew directory from amo select fields (design §6.4)."""

from datetime import datetime, timezone

from sqlalchemy import select

from app.gantt.models import GanttCrew, GanttCrewBinding, GanttSection, GanttStatusValue
from app.gantt.store import resolve_crew, sync_reference
from tests.gantt.leads import FIELDS

NOW = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)


def field(field_id, *enums):
    """enums: (enum_id, label, sort)."""
    return {
        "id": field_id,
        "type": "select",
        "enums": [{"id": e, "value": label, "sort": sort} for e, label, sort in enums],
    }


def section_crews(db, section_name):
    section = db.scalar(select(GanttSection).where(GanttSection.name == section_name))
    return db.scalars(
        select(GanttCrew)
        .where(GanttCrew.section_id == section.id, GanttCrew.kind != "plan")
        .order_by(GanttCrew.sort)
    ).all()


def crew_of(db, field_id, enum_id):
    binding = db.get(GanttCrewBinding, (field_id, enum_id))
    return db.get(GanttCrew, binding.crew_id)


def test_first_fill_creates_crews_in_amo_order(db):
    sync_reference(
        db,
        [field(FIELDS.crew, (11, "Бригада 2 - Марк", 2), (10, "Бригада 1 - Шамиль", 1))],
        FIELDS,
        NOW,
    )
    crews = section_crews(db, "Монтаж")
    assert [c.name for c in crews] == ["Бригада 1 - Шамиль", "Бригада 2 - Марк"]
    assert [c.needs_review for c in crews] == [False, False]
    assert all(c.kind == "crew" for c in crews)
    plan_sorts = [c.sort for c in db.scalars(select(GanttCrew).where(GanttCrew.kind == "plan"))]
    assert min(c.sort for c in crews) > max(plan_sorts)


def test_concrete_partner_goes_to_concrete_section(db):
    sync_reference(db, [field(FIELDS.concrete_partner, (21, "Рори", 1))], FIELDS, NOW)
    assert [c.name for c in section_crews(db, "Бетон")] == ["Рори"]


def test_dop_crew_binds_by_decoded_name(db):
    sync_reference(
        db,
        [
            field(FIELDS.crew, (10, "Бригада 1 - Шамиль", 1)),
            field(FIELDS.concrete_partner, (21, "Хесус (Cast&Pour)", 1)),
            field(FIELDS.dop_crew[0], (31, "Бригада 1 -  Шамиль", 1)),
            field(FIELDS.dop_concrete_partner, (41, "Хесус (Cast&amp;Pour)", 1)),
        ],
        FIELDS,
        NOW,
    )
    assert crew_of(db, FIELDS.dop_crew[0], 31).id == crew_of(db, FIELDS.crew, 10).id
    assert (
        crew_of(db, FIELDS.dop_concrete_partner, 41).id
        == crew_of(db, FIELDS.concrete_partner, 21).id
    )
    assert len(section_crews(db, "Монтаж")) == 1
    assert len(section_crews(db, "Бетон")) == 1


def test_unmatched_dop_value_goes_to_section_of_field_and_needs_review(db):
    sync_reference(
        db,
        [
            field(FIELDS.crew, (10, "Бригада 1", 1)),
            field(FIELDS.dop_crew[2], (33, "Подрядчик X", 1)),
        ],
        FIELDS,
        NOW,
    )
    crew = crew_of(db, FIELDS.dop_crew[2], 33)
    assert crew.name == "Подрядчик X"
    assert crew.needs_review is True
    assert crew in section_crews(db, "Монтаж")


def test_new_enum_after_first_fill_needs_review(db):
    sync_reference(db, [field(FIELDS.crew, (10, "Бригада 1", 1))], FIELDS, NOW)
    db.commit()
    sync_reference(
        db, [field(FIELDS.crew, (10, "Бригада 1", 1), (15, "Бригада 15 - Горацио", 2))], FIELDS, NOW
    )
    crews = section_crews(db, "Монтаж")
    assert [c.name for c in crews] == ["Бригада 1", "Бригада 15 - Горацио"]
    assert crews[-1].needs_review is True


def test_rename_in_amo_keeps_crew(db):
    sync_reference(db, [field(FIELDS.concrete_partner, (21, "Хосе/Карлос", 1))], FIELDS, NOW)
    before = crew_of(db, FIELDS.concrete_partner, 21)
    sync_reference(db, [field(FIELDS.concrete_partner, (21, "Карлос (ex. Хосе)", 1))], FIELDS, NOW)
    after = crew_of(db, FIELDS.concrete_partner, 21)
    assert after.id == before.id
    assert after.name == "Хосе/Карлос"
    assert db.get(GanttCrewBinding, (FIELDS.concrete_partner, 21)).amo_label == "Карлос (ex. Хосе)"


def test_sync_keeps_admin_order_and_section(db):
    sync_reference(db, [field(FIELDS.crew, (10, "A", 1), (11, "B", 2))], FIELDS, NOW)
    a = crew_of(db, FIELDS.crew, 10)
    a.sort = 999
    db.flush()
    sync_reference(db, [field(FIELDS.crew, (10, "A", 1), (11, "B", 2))], FIELDS, NOW)
    assert crew_of(db, FIELDS.crew, 10).sort == 999


def test_names_do_not_change_crew_kind(db):
    sync_reference(
        db,
        [
            field(FIELDS.crew, (10, "Бригада - Тест", 1)),
            field(FIELDS.concrete_partner, (20, "Тест-бригада", 1)),
        ],
        FIELDS,
        NOW,
    )
    assert crew_of(db, FIELDS.crew, 10).kind == "crew"
    assert crew_of(db, FIELDS.concrete_partner, 20).kind == "crew"


def test_missing_enum_marked_not_deleted(db):
    sync_reference(db, [field(FIELDS.crew, (10, "A", 1), (11, "B", 2))], FIELDS, NOW)
    sync_reference(db, [field(FIELDS.crew, (10, "A", 1))], FIELDS, NOW)
    assert db.get(GanttCrewBinding, (FIELDS.crew, 11)).missing_since == NOW
    assert crew_of(db, FIELDS.crew, 11).name == "B"
    sync_reference(db, [field(FIELDS.crew, (10, "A", 1), (11, "B", 2))], FIELDS, NOW)
    assert db.get(GanttCrewBinding, (FIELDS.crew, 11)).missing_since is None


def test_empty_response_marks_nothing(db):
    sync_reference(db, [field(FIELDS.crew, (10, "A", 1))], FIELDS, NOW)
    sync_reference(db, [], FIELDS, NOW)
    assert db.get(GanttCrewBinding, (FIELDS.crew, 10)).missing_since is None


def test_status_values_upserted(db):
    sync_reference(
        db,
        [field(FIELDS.mount_status, (901, "Утвержден", 1), (902, "Инспекция не пройдена", 2))],
        FIELDS,
        NOW,
    )
    labels = {v.label for v in db.scalars(select(GanttStatusValue))}
    assert labels == {"Утвержден", "Инспекция не пройдена"}


def test_resolve_crew_existing_and_unknown(db):
    sync_reference(db, [field(FIELDS.crew, (10, "Бригада 1", 1))], FIELDS, NOW)
    known = crew_of(db, FIELDS.crew, 10)
    assert resolve_crew(db, FIELDS.crew, 10, "Бригада 1", FIELDS) == known.id
    assert resolve_crew(db, FIELDS.crew, None, None, FIELDS) is None
    new_id = resolve_crew(db, FIELDS.crew, 12, "Бригада 12", FIELDS)
    new = db.get(GanttCrew, new_id)
    assert (new.name, new.needs_review) == ("Бригада 12", True)
    assert resolve_crew(db, FIELDS.dop_crew[0], 77, "бригада 1", FIELDS) == known.id


def test_renamed_section_still_receives_its_crews(db):
    """Sections are found by their key, so an admin rename does not send new
    crews to «Нет в справочнике» or reset the first-fill rule."""
    sync_reference(db, [field(FIELDS.crew, (10, "Бригада 1", 1))], FIELDS, NOW)
    mount = db.scalar(select(GanttSection).where(GanttSection.key == "mount"))
    mount.name = "Монтажные бригады"
    db.flush()

    sync_reference(
        db, [field(FIELDS.crew, (10, "Бригада 1", 1), (11, "Бригада 2", 2))], FIELDS, NOW
    )

    crews = section_crews(db, "Монтажные бригады")
    assert [(c.name, c.needs_review) for c in crews] == [("Бригада 1", False), ("Бригада 2", True)]
