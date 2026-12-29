from datetime import date, datetime, timezone

import pytest

from app.gantt.config import GanttSettings
from app.gantt.payment_report import report
from app.gantt.payments import schedule
from app.gantt.store import apply_lead
from app.models.user import OWNER_EMAIL, User
from tests.gantt.leads import make_lead, ny_ts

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
    assert client.get(PATH + "/dashboard?start=2026-01-01").status_code == 422
    assert client.get(PATH + "/dashboard?tab=all").json()["totals"]["paid"] == "$1,500.50"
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
    assert patch("plan1", "2026-12-01").status_code == 409
    assert patch("paid1", "2099-01-01").status_code == 422
    assert patch("plan3", "2026-02-29").status_code == 422
    assert patch("plan2", "2026-12-12").status_code == 409
    assert patch("plan3", "2026-12-10").status_code == 204
    assert patch("plan3", "2026-12-11").status_code == 409
    assert (
        client.patch(
            PATH + "/1", json=dict(field="plan3", before="2026-12-10", after="")
        ).status_code
        == 204
    )
    notes = {
        "paid1": "2025-10-01",
        "plan3": "2027-01-01",
        "method1": "ACH",
        "method2": "Stripe",
        "comment": "В пути",
    }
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
    assert client.get(PATH + "/dashboard").status_code == 403
    assert (
        client.patch(PATH + "/1", json={"field": "comment", "before": "", "after": "x"}).status_code
        == 403
    )


def test_periods_by_check_date_and_reconciliation(db):
    lead = make_lead(1, mount_plan=DAY)
    lead["price"] = 700
    lead["responsible_user_id"] = 12
    for fid, value, enum in [
        (533651, "125.25", None),
        (533653, "Paid", 390521),
        (533957, 100, None),
        (533959, "Waiting", 390657),
        (533961, 50, None),
        (780775, ny_ts(date(2027, 1, 1)), None),
    ]:
        lead["custom_fields_values"].append(
            {"field_id": fid, "values": [{"value": value, "enum_id": enum}]}
        )
    sync(db, lead)
    sync(db, make_lead(2, concrete_start=date(2024, 1, 1)))
    rows = schedule(db)
    today = date(2026, 12, 23)
    assert report(rows, today, period=1)["cards"][1]["paid"] == "$0"
    rows[0]["notes"] = dict(paid1="2027-01-01", plan4="2027-01-01", plan5="2027-01-01")
    data = report(rows, today, period=1)
    week, following, month = data["cards"]
    assert week["start"] == date(2026, 12, 21)
    assert following["end"] == date(2027, 1, 3)
    assert following["wait"] == "$100" and following["open"] == "$150"
    assert following["paid"] == "$125.25"
    assert month["open"] == "$0"
    assert data["rows"][0]["mismatch"]
    assert data["rows"][0]["total"] == "$275.25"
    assert data["signals"]["unset"] == "$50"
    assert data["totals"]["selected"] == "$150"
    assert report(rows, today, tab="expected", period=1)["totals"]["selected"] == "$100"
    assert report(rows, today, tab="other", period=1)["totals"]["selected"] == "$50"
    assert report(rows, today, tab="paid", period=1)["totals"]["selected"] == "$125.25"
    assert report(rows, today, owner=0)["cards"][1]["open"] == "$0"
    assert report(rows, today, search="nothing")["cards"] == data["cards"]
    assert report(rows, today, tab="all", archive=True)["missing"] == 1
    assert report(rows, today, tab="all")["missing"] == 0
    assert (
        report(rows, today, period=2, start=date(2027, 1, 1), end=date(2027, 1, 1))["totals"][
            "selected"
        ]
        == "$150"
    )


@pytest.mark.parametrize("slot,fid", [("4", 533957), ("5", 533961)])
def test_real_balance_after_first_three_payments(db, slot, fid):
    for lead_id, value in enumerate(["0", "-1", "25.01"], start=1):
        lead = make_lead(lead_id, mount_plan=DAY)
        for amount_id, status_id, enum in [
            (533651, 533653, 390521),
            (533849, 533899, 390619),
            (533951, 533955, 390647),
        ]:
            lead["custom_fields_values"].extend(
                [
                    {"field_id": amount_id, "values": [{"value": "100"}]},
                    {"field_id": status_id, "values": [{"enum_id": enum}]},
                ]
            )
        lead["custom_fields_values"].append({"field_id": fid, "values": [{"value": value}]})
        sync(db, lead)
    rows = schedule(db)
    current = report(rows, DAY, tab="all")
    assert [r["lead_id"] for r in current["rows"]] == [3]
    assert current["totals"]["remaining"] == "$25.01"
    assert current["signals"]["unset"] == "$25.01"
    assert current["cards"][0]["open"] == "$0"
    assert current["undated"]["no_plan"] == {"checks": 1, "amount": "$25.01"}
    assert len(report(rows, DAY, tab="all", include_paid=True)["rows"]) == 3
    assert report(rows, DAY, tab="review")["rows"][0]["negative_slots"] == [slot]
    assert [r["lead_id"] for r in report(rows, DAY, tab="unset")["rows"]] == [3]


def test_period_includes_fully_paid_deals_and_explains_scope(db):
    for i in range(1, 4):
        lead = make_lead(i, mount_plan=DAY if i != 3 else date(2027, 1, 5))
        lead["custom_fields_values"].extend(
            [
                {"field_id": 533651, "values": [{"value": 100}]},
                {"field_id": 533653, "values": [{"enum_id": 390521}]},
            ]
        )
        if i != 1:
            lead["custom_fields_values"].append({"field_id": 533849, "values": [{"value": 25}]})
        if i == 2:
            lead["custom_fields_values"].extend(
                [
                    {"field_id": 533951, "values": [{"value": 15}]},
                    {"field_id": 716701, "values": [{"enum_id": 525701}]},
                ]
            )
        sync(db, lead)
    rows = schedule(db)
    for row in rows:
        when = row["mount"].isoformat()
        row["notes"] = dict(paid1=when, plan2=when, plan3=when)
    data = report(rows, DAY, period=2, tab="period")
    card = data["cards"][2]
    assert card["paid"] == data["totals"]["paid"] == "$200"
    assert card["deals"] == len(data["rows"]) == 2
    assert card["settled"] == card["with_balance"] == 1
    assert card["paid_open"] == card["paid_settled"] == "$100"
    assert data["totals"]["remaining"] == card["open"] == "$40"
    assert data["conflicts"] == 1 and data["rows"][0]["conflict"]
    assert report(rows, DAY, tab="open", period=2)["totals"]["paid"] == "$0"
    assert report(rows, DAY, tab="review")["rows"][0]["lead_id"] == 2
    assert data["signal_counts"]["unset"] == {"checks": 3, "deals": 2}
    assert data["signals"]["unset"] == "$65"
    assert data["unset_months"] == [
        {"month": "2026-12", "checks": 2, "amount": "$40"},
        {"month": "2027-01", "checks": 1, "amount": "$25"},
    ]
    assert report(rows, DAY, tab="unset")["totals"]["selected"] == "$65"
    assert report(rows, DAY, tab="period", period=2, search="absent")["cards"] == data["cards"]


def test_multiple_months_one_deal_and_status_change(db):
    lead = make_lead(9, mount_plan=DAY)
    lead["custom_fields_values"].extend(
        [
            {"field_id": fid, "values": [{"value": v}]}
            for fid, v in [(533651, 10), (533849, 25), (533951, 8)]
        ]
    )
    sync(db, lead)
    rows = schedule(db)
    row = rows[0]
    row["notes"] = dict(plan1="2026-12-15", plan2="2027-01-01")
    assert report(rows, DAY, period=2, tab="period")["totals"]["remaining"] == "$10"
    row["statuses"]["1"] = "paid"
    assert report(rows, DAY, period=2, tab="period")["rows"] == []
    assert report(rows, DAY, tab="no_paid")["totals"]["selected"] == "$10"
    assert report(rows, DAY, tab="no_plan")["totals"]["selected"] == "$8"
    row["notes"]["paid1"] = "2027-01-02"
    jan = report(rows, date(2027, 1, 5), period=2, tab="period")
    assert jan["totals"] == dict(total="$35", paid="$10", remaining="$25", selected="$35")
    assert jan["cards"][2]["paid"] == "$10"
    assert [p["hit"] for p in jan["rows"][0]["payments"]] == [True, True, False]


def test_admin_handoff_and_history(db):
    from app.gantt.models import GanttDeal
    from app.gantt.payment_pm import refresh_managers

    def transfer(uid):
        lead = make_lead(1, mount_plan=DAY)
        lead["responsible_user_id"] = uid
        sync(db, lead)
        return schedule(db)[0]

    transfer(10219178)
    for uid in [11692878, 8322115, 8349364]:
        row = transfer(uid)
        assert row["responsible_id"] == 10219178 and row["crm_owner"]
    assert transfer(10640566)["responsible_id"] == 10640566
    assert transfer(11692878)["responsible_id"] == 10640566
    deal = db.get(GanttDeal, 1)
    deal.payment_notes = {"comment": "saved"}
    db.commit()
    assert schedule(db)[0]["responsible_id"] == 0

    class Client:
        def iter_pages(self, *args):
            for idx, uid in [(2, 10640566), (3, 8322115), (1, 10219178)]:
                yield [
                    dict(
                        entity_id=1,
                        id=str(idx),
                        created_at=idx,
                        type="entity_responsible_changed",
                        value_before=[dict(responsible_user=dict(id=uid))],
                    )
                ]

    assert refresh_managers(db, Client())
    db.commit()
    row = schedule(db)[0]
    assert row["responsible_id"] == 10640566 and row["notes"] == {"comment": "saved"}
    assert not refresh_managers(db, Client())
    row["amounts"] = {"1": "42"}
    row["statuses"] = {"1": "unset"}
    row["notes"]["plan1"] = DAY.isoformat()
    pm = report([row], DAY, owner=10640566)
    assert pm["cards"][0]["open"] == "$42"
    assert [uid for uid, _ in pm["owners"]] == [10640566]
    assert report([row], DAY, owner=11692878)["rows"] == []
    assert transfer(10219178)["responsible_id"] == 10219178


@pytest.mark.parametrize(
    "address,pm,other",
    [
        ("permit", 10219178, 10640566),
        ("install", 10640566, 10219178),
    ],
)
def test_pm_scope_every_payment_route(api_db, login, address, pm, other):
    db, ids = api_db
    client = login("project_manager")
    user = db.get(User, ids[-1])
    user.email = address + "@screen-factory-florida.com"
    db.commit()
    assert client.get("/auth/me").json()["payment_pm_id"] == pm

    def assign(key, uid):
        lead = make_lead(key, mount_plan=DAY if key != 5 else date(2024, 3, 1))
        lead["responsible_user_id"] = uid
        lead["custom_fields_values"].append({"field_id": 533651, "values": [{"value": key * 100}]})
        sync(db, lead)

    assign(1, pm)
    assign(2, other)
    assign(3, pm)
    assign(3, 11692878)
    assign(4, 8322115)
    assign(5, other)
    assign(5, 8349364)
    assert {r["lead_id"] for r in client.get(PATH + f"?pm={other}").json()} == {1, 3}
    dash = PATH + "/dashboard"
    assert client.get(dash + f"?owner={other}").status_code == 403
    assert client.get(dash + "?owner=0").status_code == 403
    data = client.get(dash + f"?pm={other}&archive=true&include_paid=true").json()
    assert {r["lead_id"] for r in data["rows"]} == {1, 3}
    assert [entry[0] for entry in data["owners"]] == [pm]
    assert data["totals"]["total"] == data["signals"]["unset"] == "$400"
    assert data["undated"]["no_plan"] == {"checks": 2, "amount": "$400"}

    def patch(key, field, value):
        return client.patch(
            f"{PATH}/{key}", json={"field": field, "before": "", "after": value}
        ).status_code

    for field, value in (("plan1", DAY.isoformat()), ("method1", "ACH"), ("comment", "PM note")):
        for key in (2, 4, 5):
            assert patch(key, field, value) == 404
        assert patch(3, field, value) == 204
    params = "?tab=period&period=2&start=2026-12-01&end=2026-12-31"
    assert client.get(dash + params).json()["cards"][2]["open"] == "$300"
    assign(3, other)
    assert patch(3, "comment", "blocked") == 404
    assert client.get(dash + params).json()["cards"][2]["open"] == "$0"
    assert not client.get(dash + "?search=note").json()["rows"]
    admin = login("admin")
    db.commit()
    assert len(admin.get(PATH).json()) == 5
    assert admin.get(dash + "?search=note").json()["rows"][0]["lead_id"] == 3


@pytest.mark.parametrize(
    "email,role",
    [("permit@example.com", "project_manager"), ("install@screen-factory-florida.com", "employee")],
)
def test_no_payment_scope_for_wrong_domain_or_role(api_db, login, email, role):
    db, ids = api_db
    client = login(role)
    db.get(User, ids[-1]).email = email
    db.commit()
    assert client.get("/auth/me").json()["payment_pm_id"] is None
    assert client.get(PATH).status_code == 403
