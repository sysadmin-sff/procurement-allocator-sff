import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.amo.events import enqueue, lead_ids
from app.amo.refresh import apply, finish, snapshot
from app.core.database import SessionLocal
from app.gantt.config import GanttSettings
from app.gantt.models import GanttDeal, GanttWork
from app.installation import crm


def test_recent_changes_scope_and_no_deletions(monkeypatch):
    from app.amo import refresh

    cfg = GanttSettings(_env_file=None)
    calls = []
    monkeypatch.setattr(refresh, "apply", lambda db, *args: calls.append(args))
    lead = dict(id=15, updated_at=100, pipeline_id=next(iter(cfg.pipeline_ids)))

    class Client:
        def iter_pages(self, path, key, params):
            assert path == "/leads"
            assert dict(params) == {"filter[updated_at][from]": 90, "filter[updated_at][to]": 105}
            yield [lead, dict(lead, id=16, pipeline_id=10)]
            yield [dict(lead, id=17, is_deleted=True)]

    refresh.recent_changes(Client(), cfg, 90, 105)
    assert calls == [({15: lead}, {15}, False, cfg)]
    lead["updated_at"] = 80
    with pytest.raises(ValueError):
        refresh.recent_changes(Client(), cfg, 90, 105)
    assert len(calls) == 1


def test_nested_and_flat_events():
    assert lead_ids(
        {
            "account[id]": "88",
            "leads[update][0][id]": "12",
            "leads[status][0][id]": "12",
            "leads[delete][1][id]": "33",
        },
        "88",
    ) == [12, 33]
    assert lead_ids(
        {"account": {"id": 88}, "leads": {"add": [{"id": 12}], "restore": {"0": {"id": "14"}}}},
        "88",
    ) == [12, 14]
    for data in (
        {"account[id]": "89", "leads[add][0][id]": "1"},
        {"account[id]": "88", "leads[update][0][id]": "xyz"},
        {"account[id]": "88", "contacts[add][0][id]": "22"},
    ):
        with pytest.raises(HTTPException):
            lead_ids(data, "88")


def test_later_event_survives_ack_and_retries():
    with SessionLocal() as db:
        enqueue(db, [190])
        first = [{"lead_id": 190, "generation": 1}]
        enqueue(db, [190])
        finish(db, first)
        assert db.scalar(text("SELECT generation FROM amo_refresh_jobs WHERE lead_id=190")) == 2
        later = [{"lead_id": 190, "generation": 2}]
        finish(db, later, True)
        assert db.scalar(text("SELECT attempts FROM amo_refresh_jobs WHERE lead_id=190")) == 1
        finish(db, later)
        assert not db.scalar(text("SELECT count(*) FROM amo_refresh_jobs WHERE lead_id=190"))


def test_one_lead_updates_both_and_preserves_other_rows():
    with SessionLocal() as db:
        db.execute(
            text("""INSERT INTO installation_snapshots(year,plans,imported_at,unmatched,raw_rows)
            VALUES(2099,'[]',now(),0,'{"feed":[], "legacy_links":{"old":"1"}}')""")
        )
        db.execute(
            text("""INSERT INTO installation_rows(id,source,edits)
            VALUES ('id:55','{"A":"55","C":"old"}','{"V": 42}'),
                   ('id:56','{"A":"56","C":"unchanged"}','{}')""")
        )
        cfg = GanttSettings(_env_file=None)
        lead = {
            "id": 55,
            "name": "Updated",
            "pipeline_id": crm.PIPELINES[0],
            "status_id": 555,
            "updated_at": 1796171200,
            "custom_fields_values": [
                {"field_id": 785213, "values": [{"value": "Доставлено"}]},
                {"field_id": 785211, "values": [{"value": "205"}]},
                {"field_id": crm.FIELDS["C"], "values": [{"value": "P-100"}]},
                {"field_id": cfg.fields.mount_plan, "values": [{"value": 1796171200}]},
                {"field_id": cfg.fields.mount_days, "values": [{"value": "2"}]},
            ],
        }
        apply(db, {55: lead}, {55}, False, cfg)
        db.flush()
        assert db.get(GanttDeal, 55).deal_number == "P-100"
        assert db.query(GanttWork).filter_by(lead_id=55).one().days == 2
        _, raw, records, _ = snapshot(db)
        assert records["id:55"]["C"] == "P-100"
        assert records["id:56"] == {"A": "56", "C": "unchanged"}
        assert raw["legacy_links"] == {"old": "1"}
        assert db.scalar(text("SELECT edits FROM installation_rows WHERE id='id:55'")) == {"V": 42}
        assert apply(db, {55: lead}, {55}, False, cfg) == (0, 0)

        assert raw["crm_routes"]["55"] == [crm.PIPELINES[0], 555]
        lead["status_id"] = 70752518
        assert apply(db, {55: lead}, {55}, False, cfg) == (0, 0)
        assert snapshot(db)[1]["crm_routes"]["55"] == [crm.PIPELINES[0], 70752518]
        motor = records["id:55_motorized"]
        assert motor["pending"] and motor["L"] == 205
        lead["custom_fields_values"][0]["values"][0]["value"] = "Не делаем"
        assert apply(db, {55: lead}, {55}, False, cfg) == (0, 1)
        assert snapshot(db)[2]["id:55_motorized"]["motor_disabled"]
        lead["custom_fields_values"][0]["values"][0]["value"] = "Установлено"
        # A full refresh also marks missing deal 56 unavailable.
        assert apply(db, {55: lead}, {55, 56}, True, cfg) == (0, 2)
        assert snapshot(db)[2]["id:56"]["unavailable"]
        assert "motor_disabled" not in snapshot(db)[2]["id:55_motorized"]

        db.execute(
            text("""UPDATE installation_rows SET active=false,
            source=source || jsonb_build_object('deleted_at',now())
            WHERE id='id:55_motorized'""")
        )
        lead["custom_fields_values"][1]["values"][0]["value"] = "210"
        assert apply(db, {55: lead}, {55}, False, cfg) == (0, 1)
        archived = snapshot(db)[2]["id:55_motorized"]
        assert archived["pending"] and archived["deleted_at"] and archived["L"] == 210
        assert archived["received_at"] == motor["received_at"]
        assert not db.scalar(
            text("SELECT active FROM installation_rows WHERE id='id:55_motorized'")
        )
