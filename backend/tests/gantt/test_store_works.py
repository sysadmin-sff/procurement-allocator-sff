"""Deals and work items upsert (design §5.2)."""

from datetime import date, datetime, timezone

from sqlalchemy import select

from app.gantt.config import GanttSettings
from app.gantt.models import GanttCrewBinding, GanttDeal, GanttWork
from app.gantt.store import apply_lead
from tests.gantt.leads import FIELDS, make_lead

NOW = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
LATER = datetime(2026, 12, 14, 13, tzinfo=timezone.utc)
SETTINGS = GanttSettings(_env_file=None)
NO_CONCRETE = ["Клиент делает самостоятельно"]


def apply(db, lead, now=NOW):
    return apply_lead(db, lead, SETTINGS, NO_CONCRETE, now)


def works(db, lead_id=1):
    return {
        (w.kind, w.seq): w
        for w in db.scalars(select(GanttWork).where(GanttWork.lead_id == lead_id))
    }


def full_lead(**extra):
    values = dict(
        deal_number="#4690",
        crew=("Бригада 1", 10),
        mount_plan=date(2026, 12, 1),
        mount_days=3,
        mount_status=("Утвержден", 901),
        dop_crew_1=("Бригада 1", 31),
        dop_date_1=date(2026, 12, 10),
        dop_days_1="2",
    )
    values.update(extra)
    return make_lead(1, **values)


def test_unknown_lead_outside_pipelines_ignored(db):
    assert apply(db, make_lead(5, pipeline_id=111, mount_plan=date(2026, 12, 1), mount_days=1)) == 0
    assert db.get(GanttDeal, 5) is None


def test_lead_in_pipeline_without_works_not_stored(db):
    assert apply(db, make_lead(6, deal_number="#1")) == 0
    assert db.get(GanttDeal, 6) is None


def test_lead_with_works_creates_deal_and_works(db):
    assert apply(db, full_lead()) == 2
    deal = db.get(GanttDeal, 1)
    assert deal.deal_number == "#4690"
    assert deal.mount_status_text == "Утвержден"
    assert deal.synced_at == NOW
    got = works(db)
    assert set(got) == {("mount", 0), ("dop_mount", 1)}
    mount = got[("mount", 0)]
    assert (mount.start_date, mount.days, mount.status_text, mount.flags) == (
        date(2026, 12, 1),
        3,
        "Утвержден",
        [],
    )
    assert mount.crew_id == db.get(GanttCrewBinding, (FIELDS.crew, 10)).crew_id
    assert got[("dop_mount", 1)].crew_id == mount.crew_id


def test_upsert_idempotent(db):
    apply(db, full_lead())
    first = {key: w.id for key, w in works(db).items()}
    assert apply(db, full_lead(), LATER) == 0
    assert {key: w.id for key, w in works(db).items()} == first


def test_changed_work_counts_and_updates(db):
    apply(db, full_lead())
    assert apply(db, full_lead(mount_days=5, updated_at=1_790_000_100), LATER) == 1
    assert works(db)[("mount", 0)].days == 5


def test_cleared_dop_removed_and_restored(db):
    apply(db, full_lead())
    dop_id = works(db)[("dop_mount", 1)].id
    cleared = full_lead(dop_crew_1=None, dop_date_1=None, dop_days_1=None, updated_at=1_790_000_100)
    assert apply(db, cleared, LATER) == 1
    assert works(db)[("dop_mount", 1)].removed_at == LATER
    restored = full_lead(updated_at=1_790_000_200)
    apply(db, restored, LATER)
    dop = works(db)[("dop_mount", 1)]
    assert dop.removed_at is None
    assert dop.id == dop_id


def test_dop_cleared_dates_with_crew_left_is_removed(db):
    """The usual way to clear a dop in amo: empty date and days, keep the crew."""
    apply(db, full_lead())
    cleared = full_lead(dop_date_1=None, dop_days_1=None, updated_at=1_790_000_100)
    apply(db, cleared, LATER)
    dop = works(db)[("dop_mount", 1)]
    assert dop.removed_at == LATER
    assert dop.flags == []


def test_older_update_does_not_overwrite(db):
    apply(db, full_lead(mount_days=5, updated_at=1_790_000_500))
    assert apply(db, full_lead(mount_days=9, updated_at=1_790_000_100), LATER) == 0
    assert works(db)[("mount", 0)].days == 5


def test_lead_leaving_pipelines_hides_works(db):
    apply(db, full_lead())
    moved = full_lead(updated_at=1_790_000_100)
    moved["pipeline_id"] = 8740490
    apply(db, moved, LATER)
    assert db.get(GanttDeal, 1).pipeline_id == 8740490
    assert all(w.removed_at is None for w in works(db).values())


def test_known_lead_without_any_work_removes_all(db):
    apply(db, full_lead())
    empty = make_lead(1, deal_number="#4690", updated_at=1_790_000_100)
    assert apply(db, empty, LATER) == 2
    assert all(w.removed_at == LATER for w in works(db).values())


def test_flags_stored(db):
    apply(db, make_lead(2, dop_date_2=date(2026, 12, 1), dop_days_2="много"))
    assert works(db, 2)[("dop_mount", 2)].flags == ["invalid_days"]


def test_deleted_lead_comes_back(db):
    apply(db, full_lead())
    deal = db.get(GanttDeal, 1)
    deal.deleted_at = NOW
    db.flush()
    apply(db, full_lead(updated_at=1_790_000_100), LATER)
    assert db.get(GanttDeal, 1).deleted_at is None
