from datetime import datetime, timedelta, timezone

import pytest

from app.gantt.history import change
from app.gantt.history_sync import import_history, parse_event
from app.gantt.models import GanttDeal, GanttHistory, GanttHistoryCursor

AT = datetime(2026, 12, 15, 4, 59, tzinfo=timezone.utc)
URL = "/gantt/history?end=2026-12-14"


def event(key, uid=10, fid=782633, old="1", new="2"):
    def value(text):
        return [{"custom_field_value": {"field_id": fid, "text": text}}] if text else []

    return {
        "id": key,
        "entity_type": "lead",
        "entity_id": 15,
        "created_at": int(AT.timestamp()),
        "created_by": uid,
        "type": f"custom_field_{fid}_value_changed",
        "value_before": value(old),
        "value_after": value(new),
    }


class Client:
    def get_object(self, path):
        return {"id": 32002014, "current_user_id": 10}

    def iter_pages(self, path, key, params=()):
        if path == "/users":
            yield [{"id": 11, "name": "Анна"}]
            return
        yield [event("echo"), event("second", 11, old="2", new="3")]
        yield [
            event("unknown", 0, 770811, "private", "secret"),
            event("unrelated") | {"entity_id": 16},
        ]


def test_import_duplicate_author_and_permissions(login, api_db):
    db, _ = api_db
    db.add(GanttDeal(lead_id=15, pipeline_id=8740498, deal_number="4672", synced_at=AT))
    db.add(
        GanttHistory(
            id="move",
            at=AT,
            lead_id=15,
            number="4672",
            name="Иван",
            actor="user:1",
            state="ok",
            source="gantt",
            changes=[change(782633, "1", "2"), change(603389, "2026-12-20", "2026-12-18")],
        )
    )
    db.flush()
    for i in [2, 4]:
        import_history(db, Client(), AT + timedelta(minutes=i))
        db.commit()
    assert db.query(GanttHistory).count() == 4
    assert db.get(GanttHistory, "amo:32002014:echo").reflection == "move"
    admin = login("admin")
    data = admin.get(URL).json()
    assert data["total"] == 3
    assert "private" not in str(data) and "secret" not in str(data)
    assert {x["name"] for x in data["items"]} == {"Иван", "Анна", "Автор не указан"}
    assert data["summary"][0]["earlier"] == 1
    assert data["summary"][0]["fields"] == 2
    assert data["summary"][0]["saves"] == 1
    assert admin.get(URL + "&source=amo&kind=days").json()["total"] == 1
    assert admin.get("/gantt/history?end=2026-12-15").json()["total"] == 0
    manager = login()
    assert manager.get(URL).status_code == 403
    assert manager.get(URL + "&lead_id=15").status_code == 403
    assert (
        manager.get(URL + "&lead_id=15&work_id=00000000-0000-0000-0000-000000000001").status_code
        == 403
    )
    assert admin.get(URL + "&lead_id=15").json()["total"] == 3
    assert admin.get(URL + "&lead_id=16").json()["total"] == 0
    for role in ["employee", "gantt_viewer", "accountant"]:
        assert login(role).get(URL + "&lead_id=15").status_code == 403


def test_ambiguous_and_incomplete(login, api_db):
    db, _ = api_db
    db.add(GanttDeal(lead_id=15, pipeline_id=8740498, synced_at=AT))
    for key in ["a", "b"]:
        db.add(
            GanttHistory(
                id=key,
                at=AT,
                lead_id=15,
                name="A",
                actor="user:1",
                state="ok",
                source="gantt",
                changes=[change(782633, "1", "2")],
            )
        )
    db.flush()
    import_history(db, Client(), AT + timedelta(minutes=5))
    db.commit()
    assert db.get(GanttHistory, "amo:32002014:echo").state == "pending"
    assert login("admin").get(URL + "&actor=amo:10").json()["summary"] == []
    cursor = db.get(GanttHistoryCursor, 1)
    previous = cursor.until

    class Broken(Client):
        def iter_pages(self, *args):
            yield [event("new")]
            raise RuntimeError()

    with pytest.raises(RuntimeError):
        import_history(db, Broken(), AT + timedelta(minutes=15))
    assert cursor.until == previous


def test_crew_and_date():
    raw = event("a", fid=533143, old=None, new="Crew")
    raw["value_after"][0]["custom_field_value"]["enum_id"] = 5
    assert parse_event(raw)["new_id"] == 5
    raw = event("b", fid=603389, old=None, new="Date")
    raw["value_after"][0]["custom_field_value"]["timestamp"] = int(AT.timestamp())
    assert parse_event(raw)["after"] == "2026-12-14"


def test_settings_log(login, restore_seeds):
    admin = login("admin")
    assert admin.post("/gantt/settings/sections", json={"name": "Новая"}).status_code == 201
    data = admin.get("/gantt/history?kind=settings").json()
    assert data["items"][0]["changes"][0]["after"] == "Секция Новая"
    assert data["summary"][0]["settings"] == 1
    assert data["summary"][0]["fields"] == 0
