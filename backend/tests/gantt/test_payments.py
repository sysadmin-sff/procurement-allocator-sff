from datetime import date, datetime, timezone

import pytest

from app.gantt.config import GanttSettings
from app.gantt.store import apply_lead
from app.models.user import OWNER_EMAIL, User
from tests.gantt.leads import make_lead

PATH = "/gantt/payments"
DAY = date(2026, 12, 15)


def sync(db, lead):
    apply_lead(db, lead, GanttSettings(_env_file=None), [], datetime.now(timezone.utc))
    db.commit()


@pytest.mark.parametrize("role", ["admin", "superadmin"])
def test_schedule(api_db, login, role):
    db, _ = api_db
    lead = make_lead(
        1,
        mount_plan=DAY,
        mount_fact=date(2026, 12, 16),
        mount_days=3,
        concrete_start=DAY,
        concrete_days=1,
    )
    for i, (name, value) in enumerate(
        [
            ("Оплата 1", "1500.5"),
            ("Оплата №2", 0),
            ("Оплата 3", "24,32"),
            ("Статус оплаты 1", "Оплачено"),
            ("Способ оплаты", "ACH"),
        ]
    ):
        lead["custom_fields_values"].append(
            {
                "field_id": [533651, 533849, 533951, 100, 101][i],
                "field_name": name,
                "values": [{"value": value}],
            }
        )
    for fid, enum in [(533653, 390521), (533899, 390619)]:
        lead["custom_fields_values"].append(
            {"field_id": fid, "values": [{"enum_id": enum, "value": "Paid"}]}
        )
    lead["responsible_user_id"] = 123
    sync(db, lead)
    sync(db, make_lead(2, concrete_start=DAY))
    sync(db, make_lead(3, dop_date_1=DAY, mount_days=2))
    client = login("admin")
    if role == "superadmin":
        db.get(User, api_db[1][-1]).email = OWNER_EMAIL
    db.commit()
    first, second = client.get(PATH).json()
    assert first["amounts"] == {"1": "1,500.50", "2": "0.00", "3": "24.32"}
    assert first["statuses"] == {"1": "paid", "2": "paid", "3": "unset"}
    assert first["responsible_id"] == 123
    assert not first["fully_paid"] and not first["archived"]
    assert not second["fully_paid"]
    assert first["notes"] == {}
    assert first["mount"] == "2026-12-16"
    assert first["concrete"] == "2026-12-15"
    assert first["end"] == "2026-12-18"
    waiting = make_lead(4, mount_plan=DAY)
    waiting["custom_fields_values"].extend(
        [
            {"field_id": 533951, "values": [{"value": 42}]},
            {"field_id": 533955, "values": [{"enum_id": 390651, "value": "Waiting"}]},
        ]
    )
    sync(db, waiting)
    top = client.get(PATH).json()[0]
    assert top["lead_id"] == 4 and top["statuses"] == {"3": "waiting"}
    sync(db, make_lead(4))
    assert second["lead_id"] == 2 and second["end"] is None

    def patch(field, value):
        return client.patch(PATH + "/1", json={"field": field, "before": "", "after": value})

    assert patch("amounts", "50").status_code == 422
    notes = {"method1": "ACH", "method2": "Stripe", "comment": "В пути"}
    for key, value in notes.items():
        assert patch(key, value).status_code == 204
    assert patch("comment", "Другой").status_code == 409
    sync(db, make_lead(1))
    assert len(client.get(PATH).json()) == 1
    sync(db, make_lead(1, mount_plan=DAY))
    restored = client.get(PATH).json()[0]
    assert restored["notes"] == notes
    assert restored["amounts"] == {}
    assert restored["mount"] == "2026-12-15"


def test_archive_paid_and_lost(api_db, login):
    db, users = api_db
    client = login("admin")
    db.get(User, users[-1]).email = OWNER_EMAIL
    old = date(2025, 12, 31)
    paid = make_lead(1, mount_plan=old, status_id=142)
    paid["custom_fields_values"].extend(
        [
            {"field_id": 533651, "values": [{"value": "100"}]},
            {"field_id": 533653, "values": [{"enum_id": 390521}]},
        ]
    )
    sync(db, paid)
    sync(db, make_lead(2, concrete_start=old, mount_plan=DAY))
    sync(db, make_lead(3, mount_plan=old, mount_days=2))
    sync(db, make_lead(4, mount_plan=DAY, status_id=143))
    rows = client.get(PATH).json()
    assert {r["lead_id"] for r in rows} == {1, 2, 3}
    assert rows[-1]["lead_id"] == 1 and rows[-1]["fully_paid"]
    assert [r["lead_id"] for r in rows if r["archived"]] == [1]
    assert (
        client.patch(PATH + "/4", json={"field": "comment", "before": "", "after": "x"}).status_code
        == 404
    )


@pytest.mark.parametrize("role", ["employee", "project_manager", "accountant", "gantt_viewer"])
def test_private(login, role):
    client = login(role)
    assert client.get(PATH).status_code == 403
    assert (
        client.patch(PATH + "/1", json={"field": "comment", "before": "", "after": "x"}).status_code
        == 403
    )
