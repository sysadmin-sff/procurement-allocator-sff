from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.core.database import SessionLocal
from app.installation.report import closed_months, report, review_rows
from app.installation.router import Edit, edit, ensure_months, get_report, validate
from app.installation.snapshot import save


def test_overview_series_and_shares():
    records = [
        dict(id=key, version=1, edits={}, source=dict(C=key, F=kind, E=end, L=income, Z=cost))
        for key, kind, end, income, cost in [
            ("id:1", "New Cage", "2026-01-01", 100, 20),
            ("id:2", "Repair", "2026-01-02", 200, 10),
            ("other:2026-01", "Прочее", "2026-01-31", 0, 30),
            ("id:3", "New Cage", "2026-02-01", 300, 120),
            ("id:3_beton", "Бетон", "2026-02-01", 100, 60),
        ]
    ]
    result = report(records, 2026, [100, 200] + [None] * 10)
    jan, feb = result["months"][:2]
    assert jan["costs"]["Z"] == dict(value=30, revenue=10, expense=50)
    assert jan["costs"]["other"]["value"] == 30
    assert feb["cumulative"]["L"] == 600 and feb["combined"]["cumulative"]["L"] == 700
    assert feb["cumulative"]["plan"] == 300
    annual = result["annual"]
    assert annual["average"]["plan"] == 150 and annual["average"]["L"] == 300
    assert annual["types"]["New Cage"]["countShare"] == 66.67
    assert annual["types"]["New Cage"]["AIShare"] == 61.9
    product = annual["products"]["New Cage"]
    assert product["allocated"] == 30 and product["AG"] == 170
    assert product["AI"] == 230 and product["AIShare"] == 54.76
    assert product["margin"] == 57.5 and product["AH"] == 42.5
    assert product["count"] == 2 and product["L"] == 400
    assert annual["combined"]["products"]["New Cage"]["AIShare"] == 50
    assert jan["products"]["New Cage"]["AI"] == 50
    assert feb["products"]["New Cage"]["AI"] == 180
    cage = annual["trends"]["New Cage"]
    assert cage["average"]["AA"] == 30 and cage["annual"]["AA"] == 35
    assert cage["samples"]["AA"] == 2 and cage["months"][2]["AA"] is None
    assert annual["trends"]["New Cage|Repair"]["months"][0]["AA"] == 10
    assert "Бетон" not in annual["trends"]
    assert annual["combined"]["trends"]["Бетон"]["annual"]["AA"] == 60


def test_year_boundary():
    rows = list(closed_months(date(2023, 12, 31), date(2024, 3, 1)))
    assert [r[1]["E"] for r in rows] == ["2023-12-31", "2024-01-31", "2024-02-29"]
    assert rows[0][1]["C"] == "Прочее декабрь"


def test_report():
    source = {
        "C": "1",
        "E": "2026-11-12",
        "F": "Repair",
        "L": 100,
        "Q": 30,
        "T": 8,
        "AB": 5,
        "AD": 50,
    }
    rows = [
        dict(id="id:1", source=source, edits={"AB": 10}, version=1),
        dict(
            id="other:2026-11",
            source={"C": "Прочее", "E": "2026-11-30", "Z": 1.15},
            edits={},
            version=1,
        ),
    ]
    month = report(rows, 2026, [200] * 12)["months"][10]
    assert month["stats"]["count"] == 1
    assert month["stats"]["AI"] == 88.85
    assert month["stats"]["progress"] == 50
    assert month["rows"][0]["H"] is None
    assert month["rows"][0]["U"] == 22
    assert month["rows"][-1]["other"]


@pytest.mark.parametrize(
    "changes", [{"L": "1"}, {"AB": "NaN"}, {"C": "a"}, {"Z": "0.005"}, {"AI": "2"}]
)
def test_reject(changes):
    with pytest.raises(HTTPException):
        validate(changes, False)


def test_reimport_move_and_conflict():
    with SessionLocal() as db:
        try:
            data = {"id:1": {"C": "1", "E": "2024-12-10", "L": 100}}
            save(db, data, 2024, [0] * 12, {"unlinked": [], "feed": [], "incomplete": []})
            for _ in range(2):
                ensure_months(db, date(2025, 1, 1))
            assert db.scalar(text("SELECT count(*) FROM installation_rows")) == 2
            change = Edit(version=1, changes={"Z": "10,05"})
            edit("id:1", change, db)
            with pytest.raises(HTTPException) as err:
                edit("id:1", change, db)
            assert err.value.status_code == 409
            data["id:1"]["E"] = "2025-01-05"
            save(db, data, 2024, [0] * 12, {"unlinked": [], "feed": [], "incomplete": []})
            assert get_report(2024, db)["months"][-1]["stats"]["count"] == 0
            assert get_report(2025, db)["months"][0]["stats"]["AI"] == 89.95
            from io import BytesIO

            from openpyxl import load_workbook

            from app.installation.router import export_xlsx

            result = export_xlsx(db)
            assert "no-store" in result.headers["Cache-Control"]
            exported = load_workbook(BytesIO(result.body))
            assert exported["Месяцы"]["A2"].value == "2024-12"
            assert exported["Месяцы"]["F3"].value == 89.95
        finally:
            db.rollback()
            db.execute(text("TRUNCATE installation_rows, installation_snapshots"))
            db.commit()


def test_import_keeps_other_override_and_source_values():
    from io import BytesIO

    from openpyxl import Workbook

    from app.installation.snapshot import parse

    wb = Workbook()
    ws = wb.active
    ws.title = "Проекты"
    ws["E6"] = "Дата окончания проекта"
    ws["A7"] = "prochee_2026_09"
    ws["C7"] = "#Прочее сентябрь"
    ws["E7"] = date(2026, 9, 30)
    ws["L7"] = 1
    ws["A8"] = 12
    ws["C8"] = "Test"
    ws["AB8"] = 5
    feed = wb.create_sheet("n8ndata")
    feed.append(["ID"])
    feed.append(["prochee_2026_09", "#Прочее сентябрь", None, date(2026, 9, 30)])
    feed.append([12, "Test", None, date(2026, 10, 1), 100, "Crew", 130])
    wb.create_sheet("Дашборд")["K3"] = "2026"
    wb.create_sheet("data")["B3"] = 500
    buf = BytesIO()
    wb.save(buf)
    rows, year, plans, missing = parse(buf)
    assert (year, plans[0], len(missing["unlinked"])) == (2026, 500, 0)
    assert rows["other:2026-09"]["L"] == 1
    assert rows["id:12"]["L"] == 130
    assert rows["id:12"]["AB"] == 5


def test_employee_cannot_edit_or_view():
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth.dependencies import get_current_user
    from app.installation.router import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        effective_role="employee", is_active=True
    )
    with TestClient(app) as client:
        assert client.get("/installation/report").status_code == 403
        assert (
            client.patch(
                "/installation/projects/a", json={"version": 1, "changes": {"V": "1"}}
            ).status_code
            == 403
        )


def test_manual_expression_is_limited_to_money_and_signs():
    assert validate({"AB": "=120 + 3,45-1.25"}, False) == {"AB": 122.2}
    for v in ["=1*2", "1e7", "1++2", "=1/0", "9.999", "1+"]:
        with pytest.raises(HTTPException):
            validate({"AB": v}, False)


def test_download_only_follows_google_export_redirects():
    import httpx

    from app.installation.watch import download

    link = "https://docs.google.com/spreadsheets/d/test/edit?gid=12"

    def mock(request):
        assert request.method == "GET"
        if request.url.host == "docs.google.com":
            return httpx.Response(
                302, headers={"location": "https://export.googleusercontent.com/test"}
            )
        return httpx.Response(200, content=b"PKtest")

    with httpx.Client(transport=httpx.MockTransport(mock)) as client:
        assert download(link, client) == b"PKtest"

    def login(request):
        return httpx.Response(302, headers={"location": "https://accounts.google.com/"})

    with httpx.Client(transport=httpx.MockTransport(login)) as client:
        with pytest.raises(ValueError):
            download(link, client)


def test_spreadsheet_preserves_unlinked_and_no_date_as_values():
    from io import BytesIO

    from openpyxl import load_workbook

    from app.installation.export import workbook

    record = dict(id="legacy:1", active=True, version=2, source={"C": "=1+2"}, edits={"AB": 5})
    raw = {"unlinked": ["2"], "feed": [{"A": 2, "C": "B"}], "incomplete": [{"A": "3"}]}
    book = load_workbook(BytesIO(workbook([record], {}, raw)))
    assert book["Проекты"]["B2"].data_type == "s"
    assert book["Месяцы"]["A2"].value == "Без даты"
    assert book["Без связи"]["A2"].value == 2
    assert book["Без названия"]["A2"].value == "3"
    assert book["Месяцы"]["F2"].value == -5


def test_project_label_retains_excel_month_format():
    from datetime import datetime

    from openpyxl import Workbook

    from app.installation.snapshot import read_cell

    cell = Workbook().active["C7"]
    cell.value = datetime(2085, 1, 1)
    for cell_format, expected in [
        ("yyyy/m", "2085/1"),
        ("yyyy/mm", "2085/01"),
        ("yyyy.mm", "2085.01"),
    ]:
        cell.number_format = cell_format
        assert read_cell(cell) == expected


def test_review_rows_are_separate_from_totals():
    raw = {
        "feed": [{"A": 1}, {"A": 2, "C": "check", "L": 300}, {"A": None, "C": "no id"}],
        "unlinked": ["2"],
        "incomplete": [{"A": 3, "AI": 999}, {"A": 2, "L": 99}],
    }
    rows = review_rows(raw)
    assert [r["A"] for r in rows] == [2, None, 3]
    assert rows[0]["review"] == "n8ndata + Проекты" and rows[0]["L"] == 300
    assert rows[-1]["review"] == "Проекты" and "AI" not in rows[-1]
    assert review_rows(None) == []
    result = report(
        [dict(id="id:1", source={"D": "2026-03-01", "L": 100}, edits={}, version=1)],
        2026,
        [None] * 12,
    )
    assert len(result["undated"]) == 1
    assert all(m["stats"]["count"] == 0 for m in result["months"])


def test_crm_sync_matches_fields_and_preserves_manual_edits():
    import json

    from app.installation.crm import changes, expand

    values = {
        "530977": "42",
        "603445": 1767225600,
        "756521": "102.13",
        "533517": "Crew",
        "533567": "14",
        "780779": 5,
    }
    leads = {"3": [8740506, 10, 1, values]}
    fresh = expand(leads)
    assert fresh["3"]["D"] == "2026-01-01"
    assert fresh["3"]["Q"] == 5 and fresh["3"]["L"] == 102.13
    assert fresh["3_beton"]["L"] == 14 and fresh["3_beton"]["Q"] is None
    existing = {"id:3": {"A": 3, "C": "42", "Z": 12}}
    raw = {"feed": []}
    updates = list(changes(existing, raw, leads, fresh, {"3"}))
    existing.update({r["id"]: json.loads(r["source"]) for r in updates})
    assert existing["id:3"]["Z"] == 12
    assert existing["id:3_beton"]["pending"]
    assert "received_at" not in existing["id:3"]
    assert existing["id:3_beton"]["received_at"].endswith("+00:00")
    assert not list(changes(existing, raw, leads, fresh, {"3", "3_beton"}))
    values["533517"] = "Клиент делает самостоятельно"
    assert "3_beton" not in expand(leads)
    assert list(changes({}, raw, {"3": [8740506, 143, 1, values]}, expand(leads), set())) == []


def test_links_use_deal_id_and_only_unambiguous_legacy_numbers():
    from app.installation.crm import legacy_links
    from app.installation.router import attach_link

    existing = {"legacy:a": {"C": "#123 бетон"}, "legacy:b": {"C": "45"}}
    leads = {k: [1, 2, 3, {"530977": n}] for k, n in [("11", "123"), ("12", "45"), ("13", "#45")]}
    links = legacy_links(existing, leads)
    assert links == {"legacy:a": "11"}
    for row in [
        {"id": "legacy:a"},
        {"id": "id:11_beton", "A": "11_beton"},
        {"id": "id:11", "A": 11},
    ]:
        attach_link(row, links)
        assert row["deal_url"] == "https://screenfactory.amocrm.ru/leads/detail/11"
    for row in [
        {"id": "legacy:b"},
        {"id": "other:2026-02", "other": True},
        {"A": 11, "unavailable": True},
    ]:
        attach_link(row, links)
        assert "deal_url" not in row


def test_month_order_keeps_project_before_concrete_without_moving_dates():
    def record(key, name, end, external=None):
        return dict(
            id=key, source={"A": external, "C": name, "E": end, "L": 100}, edits={}, version=1
        )

    records = [
        record("id:3_beton", "42 бетон", "2026-01-01", "3_beton"),
        record("id:4", "42", "2026-01-02", 4),
        record("id:5", "57", "2026-01-03", 5),
        record("id:3", "42", "2026-01-07", 3),
        record("legacy:concrete", "# 88  Бетон", "2026-01-02"),
        record("legacy:parent", "88", "2026-01-08"),
        record("id:5_beton", "57 бетон", "2026-02-01", "5_beton"),
        record("other:2026-01", "Прочее", "2026-01-31"),
    ]
    jan, feb = report(records, 2026, [None] * 12)["months"][:2]
    assert [r["id"] for r in jan["rows"]] == [
        "id:4",
        "id:5",
        "id:3",
        "id:3_beton",
        "legacy:parent",
        "legacy:concrete",
        "other:2026-01",
    ]
    assert jan["rows"][3]["E"] == "2026-01-01"
    assert jan["combined"]["stats"]["count"] == 6 and jan["combined"]["stats"]["L"] == 700
    assert jan["stats"]["count"] == 4 and jan["stats"]["L"] == 500
    assert [r["id"] for r in feb["rows"]] == ["id:5_beton"]


def test_no_grouping_on_ambiguous_number_or_conflicting_crm_ids():
    from app.installation.report import order_projects

    rows = [
        {"id": "id:5_beton", "A": "5_beton", "C": "42 бетон", "E": "2026-04-01"},
        {"id": "id:6", "A": 6, "C": "50", "E": "2026-04-02"},
        {"id": "id:7", "A": 7, "C": "42", "E": "2026-04-03"},
    ]
    assert order_projects(rows) == rows
    rows.append({"id": "legacy:x", "C": "#42", "E": "2026-04-04"})
    assert order_projects(rows) == rows


def test_new_won_project_keeps_both_parts_when_only_one_date_is_known():
    from app.installation.crm import changes, expand

    fields = {"530977": "42", "533517": "Crew"}
    leads = {"3": [8740510, 142, 1, fields]}

    def keys():
        return [item["id"] for item in changes({}, {"feed": []}, leads, expand(leads), set())]

    assert keys() == []
    for field in ["780775", "780877"]:
        fields[field] = 1767225600
        assert keys() == ["id:3", "id:3_beton"]
        del fields[field]


def test_retired_fields_are_ignored_for_existing_records():
    from app.installation.export import HEADERS
    from app.installation.report import project, total

    record = dict(
        id="id:123", source={"L": 100, "Z": 15, "AE": "Да", "AF": 20}, edits={"AF": 25}, version=1
    )
    row = project(record)
    assert row["AG"] == 15 and row["AI"] == 85
    for key in ("AE", "AF"):
        assert key not in row and key not in total([row]) and key not in HEADERS
        with pytest.raises(HTTPException) as exc:
            validate({key: "1"}, False)
        assert exc.value.status_code == 422


def test_wait_list_missing_end_preserves_main_and_concrete_in_separate_years():
    from app.installation.crm import changes, expand
    from app.installation.report import project

    leads = {
        "123": [
            8740506,
            77531114,
            1,
            {"530977": "#4377", "603445": 1800853200, "533517": "Crew", "780877": 1795064400},
        ]
    }
    import json

    rows = [
        dict(id=r["id"], source=json.loads(r["source"]), edits={}, version=1)
        for r in changes({}, {"feed": []}, leads, expand(leads), set())
    ]
    main, concrete = map(project, rows)
    assert main["pending"] and concrete["pending"]
    assert main["D"] == "2027-01-25" and main["E"] is None
    assert concrete["E"] == "2026-11-19"


def test_other_accepts_all_source_fields_but_not_computed_values():
    from app.installation.router import OTHER_FIELDS

    changes = {k: "2,50" for k in OTHER_FIELDS}
    changes.update(
        C="Месячные расходы", D="2026-11-01", E="2026-11-30", F="Repair", K="Сервис", AJ="Пояснение"
    )
    values = validate(changes, True)
    assert len(values) == 19 and values["G"] == values["L"] == 2.5
    assert values["F"] == "Repair"
    for key in ["C", "D", "E", "K", "L", "M", "Q", "R", "S", "T", "G", "O"]:
        with pytest.raises(HTTPException):
            validate({key: changes[key]}, False)
    for invalid in [{"E": ""}, {"C": " "}, {"D": "2026-02-30"}, {"AG": "12"}, {"A": "123"}]:
        with pytest.raises(HTTPException):
            validate(invalid, True)
    with pytest.raises(HTTPException) as exc:
        edit("other:2026-11", Edit(version=1, changes={"E": "2026-12-02"}), None)
    assert exc.value.status_code == 422


def test_month_rollover_in_worker_before_crm_even_if_offline():
    from datetime import datetime, timezone
    from unittest.mock import Mock, patch

    from app.installation.crm import sync

    db = Mock()
    db.get_bind.return_value.url.host = "localhost"
    with (
        patch("app.installation.crm.datetime") as clock,
        patch("app.installation.crm.pull", side_effect=ConnectionError),
        patch("app.installation.crm.ensure_months") as ensure,
    ):
        for hour, day in [(4, date(2026, 12, 31)), (5, date(2027, 1, 1))]:
            clock.now.return_value = datetime(2027, 1, 1, hour, tzinfo=timezone.utc)
            with pytest.raises(ConnectionError):
                sync(db, True)
            ensure.assert_called_with(db, day)
            assert len(list(closed_months(date(2026, 12, 1), day))) == hour - 4


def test_crm_cost_precedence_and_materials_include_lights():
    from app.installation.crm import expand
    from app.installation.report import project

    values = {
        "530977": "1",
        "533517": "Crew",
        "785225": "100",
        "785227": "200",
        "770803": "300",
        "770799": "10",
        "770805": "20",
        "785229": "50",
        "736453": "10%",
        "780779": "10.12",
        "780781": "5.35",
        "780783": "90",
        "780785": "2.19",
        "756521": "1000",
    }
    parts = expand({"10": [8740506, 0, 0, values]})
    data = {**parts["10"], "Z": 14, "AB": 400}
    r = project(dict(id="id:10", source=data, edits={"X": 234}, version=1))
    assert [r[k] for k in ("V", "X", "Z", "AB", "AD")] == [100, 234, 14, 400, 50]
    assert r["U"] == 103.28 and r["AG"] == 748 and r["AI"] == 252
    assert r["comparison_Z"] == 103.28 and r["comparison_AB"] == 300 and r["comparison_X"] == 200
    assert "origin_Z" not in r and "origin_X" not in r
    empty = project(dict(id="id:10", source=parts["10"], edits={}, version=1))
    assert empty["Z"] == 103.28 and empty["origin_Z"] == "formula"
    imported = project(dict(id="id:10", source={**data, "Z": None}, edits={}, version=1))
    assert imported["Z"] is None and "origin_Z" not in imported
    assert data["Z"] == 14
    assert "crm_costs" not in parts["10_beton"]
    concrete = project(
        dict(id="id:10_beton", source=parts["10_beton"], edits={"AB": 50}, version=1)
    )
    assert concrete["AG"] == 50 and "origin_AB" not in concrete


def test_crm_missing_and_sentinel_costs_keep_manual_values():
    from app.installation.report import project

    source = {
        "A": "5",
        "C": "number",
        "V": 41,
        "X": 11,
        "AB": 70,
        "AD": 90,
        "Z": 80,
        "Q": -1,
        "R": -1,
        "T": -1,
        "crm_costs": {"V": None, "X": 0, "AB": -1},
    }
    r = project(dict(id="id:5", source=source, edits={"V": 42}, version=1))
    assert [r[k] for k in ("V", "X", "AB", "AD", "Z")] == [42, 11, 70, 90, 80]
    assert r["comparison_X"] == 0 and "origin_Z" not in r and "origin_AB" not in r
    for key in ("other:2026-01", "legacy:3"):
        row = project(
            dict(id=key, source={"C": "test", "Q": 1, "R": 2, "Z": 88}, edits={}, version=1)
        )
        assert row["Z"] == 88 and "origin_Z" not in row


def test_imported_project_with_lighting_and_installation_total():
    from app.installation.crm import expand
    from app.installation.report import MONEY

    fields = {
        "530977": "100",
        "785225": "100.6",
        "785227": "200.86",
        "770803": "1200",
        "780779": "5000",
        "780781": "150",
        "780783": "400",
        "780785": "50",
        "756521": "20000",
    }
    source = expand({"5": [8740506, 0, 0, fields]})["5"]
    source.update(dict.fromkeys(MONEY), E="2026-12-23")
    record = dict(id="id:5", version=1, source=source, edits={})
    month = report([record], 2026, [None] * 12)["months"][11]
    stats = month["stats"]
    assert stats["Z"] == stats["U"] == 5500
    assert (stats["V"], stats["X"], stats["AB"]) == (100.6, 200.86, 1200)
    assert stats["AG"] == 7001.46 and stats["AI"] == 12998.54


def test_imported_expenses_follow_crm_from_2026():
    from app.installation.report import MONEY, project

    source = dict.fromkeys(MONEY)
    source.update(
        A="5",
        C="5",
        E="2026-01-01",
        L=1000,
        Q=100,
        R=12,
        T=2,
        crm_costs={"V": 20, "X": 0, "AB": 300, "AD": 50},
    )
    record = dict(id="id:5", version=1, source=source, edits={})
    stats = report([record], 2026, [None] * 12)["months"][0]["stats"]
    assert [stats[k] for k in MONEY] == [20, 0, 110, 300, 50]
    assert stats["AG"] == 430 and stats["AI"] == 570
    row = project(record)
    assert row["origin_Z"] == "formula" and row["origin_X"] == "crm"
    assert all(source[k] is None for k in MONEY)
    source["E"] = "2025-12-31"
    old = project(record)
    assert all(old[k] is None for k in MONEY)
    source.update(E="2026-12-31", V=0, AB=200, T=-1)
    record["edits"] = {"AD": None}
    source["crm_costs"]["X"] = 75
    row = project(record)
    assert [row[k] for k in MONEY] == [0, 75, None, 200, None]


@pytest.mark.parametrize("book", [{}, {"E": "2026-01-01", "AB": None, "Z": None}])
def test_crm_controlled_expense_edit_is_rejected(book):
    from unittest.mock import Mock

    db = Mock()
    source = {"A": "5", "crm_costs": {"AB": 0}, "Q": 100, **book}
    db.scalar.return_value = {"source": source, "edits": {}}
    for field in ["AB", "Z"]:
        with pytest.raises(HTTPException) as exc:
            edit("id:5", Edit(version=1, changes={field: "1"}), db)
        assert exc.value.status_code == 422
    db.execute.assert_not_called()


def test_accounting_zero_and_explicit_clear_survive_sync_and_allow_edits():
    from unittest.mock import Mock

    from app.installation.report import project

    data = dict(source={"A": "5", "crm_costs": {"AB": 50}, "Q": 100, "Z": 0}, edits={"AB": None})
    row = project(dict(id="id:5", version=1, **data))
    assert row["AB"] is None and row["Z"] == 0 and row["AG"] == 0
    assert row["comparison_Z"] == 100 and "origin_AB" not in row
    db = Mock()
    db.scalar.return_value = data
    db.execute.return_value.scalar.return_value = 2
    assert edit("id:5", Edit(version=1, changes={"AB": "1", "Z": "3"}), db) == {"version": 2}


def test_manual_work_fields_and_totals():
    from app.installation.router import attach_link

    for changes in ({"C": " "}, {"E": "1900-01-01"}, {"A": "1"}, {"AI": "10"}):
        with pytest.raises(HTTPException):
            validate(changes, False, True)
    source = validate(
        {"C": "Work", "E": None, "L": "200", "Z": "20+5", "AB": "50", "F": "Доп. работы"},
        False,
        True,
    )
    record = dict(id="manual:1", source=source, edits={}, version=1)
    row = report([record], 2026, [None] * 12)["undated"][0]
    attach_link(row, {"manual:1": "123"})
    assert row["manual"] and "deal_url" not in row
    source["E"] = "2026-04-01"
    month = report([record], 2026, [None] * 12)["months"][3]
    assert month["stats"]["AI"] == 125 and month["types"]["Доп. работы"]["count"] == 1


def test_concrete_toggle_keeps_revenue_and_profit_consistent():
    from io import BytesIO

    from openpyxl import load_workbook

    from app.installation.export import workbook

    records = [
        dict(
            id="id:" + key,
            active=True,
            version=1,
            edits={},
            source=dict(A=key, C=key, E="2026-03-01", L=income, AB=cost, F=kind),
        )
        for key, kind, income, cost in [
            ("1", "New Cage", 200, 50),
            ("1_beton", None, 80, 100),
            ("2", "Бетон", 20, 10),
        ]
    ]
    result = report(records, 2026, [100] * 12)
    march = result["months"][2]
    assert len(march["rows"]) == 3
    assert march["stats"]["AI"] == 150 and march["stats"]["AC"] == 25
    assert march["stats"]["progress"] == 200
    assert march["types"]["New Cage"]["share"] == 100
    assert march["concrete"]["AI"] == -10 and march["concrete"]["count"] == 2
    assert march["combined"]["types"]["Бетон"]["share"] == 33.33
    assert result["annual"]["combined"]["stats"]["progress"] == 25
    assert result["annual"]["stats"]["margin"] == 75
    for combined, profit in [(False, 150), (True, 140)]:
        raw = {"unlinked": [], "feed": [], "incomplete": []}
        book = load_workbook(BytesIO(workbook(records, {}, raw, combined)))
        assert book["Месяцы"]["F2"].value == profit
        assert book["Месяцы"]["O2"].value == -10
        assert book["Проекты"].max_row == 4


@pytest.mark.parametrize(
    "structure,concrete,motor,expected,review",
    [
        (100, 0, 0, ["1"], []),
        (100, 20, 0, ["1", "1_beton"], []),
        (100, 0, 30, ["1", "1_motorized"], []),
        (100, 20, 30, ["1", "1_beton", "1_motorized"], []),
        (0, 0, 30, ["1_motorized"], []),
        (None, 20, 0, [], ["1_beton"]),
        (0, 20, 30, ["1_motorized"], ["1_beton"]),
        (0, 0, 0, [], ["1"]),
    ],
)
def test_cost_split(structure, concrete, motor, expected, review):
    from app.installation.crm import expand
    from app.installation.report import project, work_records

    fields = {"530977": "1", "756521": structure, "533567": concrete, "785211": motor}
    sources = expand({"1": (0, 0, 0, fields)})
    records = [dict(id="id:" + k, source=v, edits={}, version=1) for k, v in sources.items()]
    rows = [project(r) for r in work_records(records) if not r.get("excluded")]
    assert [r["A"] for r in rows if not r.get("pending")] == expected
    assert [r["A"] for r in rows if r.get("cost_issue")] == review
    if structure:
        assert rows[0]["F"] == "New Cage"
        assert project(dict(records[0], edits={"F": "Repair"}))["F"] == "Repair"
    assert all("pending" not in s for s in sources.values())


def test_motor_only_register_and_export():
    import json
    from io import BytesIO
    from unittest.mock import patch

    from openpyxl import load_workbook

    from app.installation.export import workbook
    from app.installation.router import Include, include

    raw = dict(feed=[], incomplete=[], unlinked=[], crm_at="2026-12-01T00:00:00+00:00")
    with SessionLocal() as db, patch("app.installation.router.ensure_months"):
        db.execute(text("TRUNCATE installation_rows, installation_snapshots"))
        db.execute(
            text("""INSERT INTO installation_snapshots(year,plans,imported_at,unmatched,raw_rows)
            VALUES(2026,:plans,now(),0,:raw)"""),
            dict(plans=json.dumps([None] * 12), raw=json.dumps(raw)),
        )

        def add(key, **fields):
            source = dict(A=key, C=key, E="2026-12-01", **fields)
            db.execute(
                text("INSERT INTO installation_rows(id,source) VALUES(:id,:source)"),
                dict(id="id:" + key, source=json.dumps(source)),
            )

        for i in range(1, 6):
            add(str(i), L=100, crm_costs={})
        add("6", L=0, F="Motorized", Q=60, crm_costs={})
        add("6_motorized", L=90, Q=10, crm_costs={"AB": 5})
        add("1_beton", L=30, F="Бетон")
        add("7", L=0, crm_costs={}, pending=True)
        for history in (True, False):
            result = get_report(2026, db, history)
            month = result["months"][11]
            assert len(month["rows"]) == 7
            assert "id:6" not in {r["id"] for r in month["rows"]}
            assert result["review"][0]["reason"] == "cost"
            for group in (month, result["annual"]):
                assert group["stats"]["count"] == 6
                assert group["combined"]["stats"]["count"] == 7
                assert group["stats"]["AI"] == 575
                assert group["types"]["Motorized"]["count"] == 1
        with pytest.raises(HTTPException) as exc:
            include("id:7", Include(version=1), db)
        assert exc.value.status_code == 422
        records = db.execute(text("SELECT * FROM installation_rows")).mappings().all()
        book = load_workbook(BytesIO(workbook(records, {}, raw, True)))
        assert book["Проекты"].max_row == 8
        assert book["Архив"]["B2"].value == "6"
        db.execute(
            text(
                """UPDATE installation_rows SET source=source || '{"E":"2025-12-01"}'
                WHERE id='id:1'"""
            )
        )
        assert get_report(2026, db)["months"][11]["concrete"]["count"] == 1


def test_repair_conflict_blocks_register_export_and_inclusion():
    from io import BytesIO
    from unittest.mock import patch

    from openpyxl import load_workbook

    from app.installation.export import workbook
    from app.installation.router import Include, include

    with SessionLocal() as db, patch("app.installation.router.ensure_months"):
        db.execute(text("TRUNCATE installation_rows, installation_snapshots"))
        db.execute(
            text("""INSERT INTO installation_snapshots(year,plans,imported_at,unmatched,raw_rows)
            VALUES(2099,'[]',now(),0,
            '{"feed":[], "crm_at":"2026-12-16T10:00:00+00:00"}')""")
        )
        db.execute(
            text("""INSERT INTO installation_rows(id,source) VALUES
          ('id:5','{"A":"5","C":"5","E":"2026-01-01","crm_costs":{},"repair_cost": 60,"L": 50}'),
          ('id:5_motorized','{"A":"5_motorized","C":"5 Motorized","E":"2026-01-01",
            "L": 100,"pending": true}')""")
        )
        result = get_report(2026, db)
        assert result["annual"]["combined"]["stats"]["count"] == 0
        assert len(result["review"]) == 2
        assert all("Repair Cost" in r["cost_issue"] for r in result["review"])
        with pytest.raises(HTTPException) as exc:
            include("id:5_motorized", Include(version=1), db)
        assert exc.value.status_code == 422
        with pytest.raises(HTTPException) as exc:
            edit("id:5", Edit(version=1, changes={"F": "New Cage"}), db)
        assert exc.value.status_code == 422
        records = db.execute(text("SELECT * FROM installation_rows")).mappings().all()
        book = load_workbook(
            BytesIO(workbook(records, {}, dict(incomplete=[], feed=[], unlinked=[])))
        )
        assert book["На проверке"].max_row == 3
        assert book["Проекты"].max_row == 1
        db.execute(text("""UPDATE installation_rows SET source=source-'L' WHERE id='id:5'"""))
        result = get_report(2026, db)
        assert result["annual"]["types"]["Repair"]["L"] == 60
        assert result["annual"]["stats"]["count"] == 1


def test_repair_and_motorized_prices_and_conflict_resolution():
    import json

    from app.amo.refresh import project_values
    from app.installation.crm import changes, expand
    from app.installation.report import project, work_records

    fields = {
        530977: "#12",
        780775: 1767225600,
        756521: 0,
        785483: "500.75",
        780779: 100,
        780781: 20,
        780783: 7,
        780785: 2,
        770803: 50,
        785217: 300,
        785219: 85,
        785221: 35,
    }
    stored = {"id:12": {"A": 12, "C": "#12"}}

    def sync():
        lead = dict(
            pipeline_id=8740506,
            status_id=1,
            updated_at=1,
            custom_fields_values=[
                {"field_id": k, "values": [{"value": v}]} for k, v in fields.items()
            ],
        )
        leads = {"12": project_values(lead)}
        keys = {k[3:] for k in stored}
        updates = changes(stored, {"feed": []}, leads, expand(leads), keys)
        for entry in updates:
            stored[entry["id"]] = json.loads(entry["source"])
        return [
            project(r)
            for r in work_records(
                [
                    dict(id=k, source=s, edits={"F": "New Cage"} if k == "id:12" else {}, version=1)
                    for k, s in stored.items()
                ]
            )
            if not r.get("excluded")
        ]

    repair, motor = sync()
    assert (repair["F"], repair["L"], repair["Z"], repair["AB"], repair["AI"]) == (
        "Repair",
        500.75,
        125,
        50,
        325.75,
    )
    assert (motor["L"], motor["Z"], motor["AB"], motor["AI"]) == (300, 85, 35, 180)
    assert motor["pending"] and not repair.get("pending")
    stored["id:12_motorized"].pop("pending")
    fields.update({756521: 600, 533567: 100, 780877: 1767225600})
    conflict = sync()
    assert len(conflict) == 3
    assert all(r["pending"] and "Repair Cost" in r["cost_issue"] for r in conflict)
    assert not stored["id:12"].get("pending")
    del fields[785483]
    base, motor, concrete = sync()
    assert base["F"] == "New Cage" and base["L"] == 600 and "repair_cost" not in base
    assert not motor.get("pending") and concrete["pending"]
    fields[756521] = 0
    motor, concrete = sync()
    assert motor["F"] == "Motorized" and concrete["cost_issue"]


def test_motorized_separate_costs_dates_and_totals():
    from io import BytesIO

    from openpyxl import load_workbook

    from app.installation.crm import expand
    from app.installation.export import workbook
    from app.installation.report import project

    fields = {
        "530977": "42",
        "603445": 1767225600,
        "756521": 200,
        "533517": "Team",
        "533567": 80,
        "780877": 1767225600,
        "785211": 150,
        "785217": 155,
        "785219": 70,
        "785221": 20,
    }
    leads = {"42": (0, 0, 0, fields)}
    for status in [None, ""]:
        fields["785213"] = status
        assert expand(leads)["42_motorized"]["L"] == 155
    fields["785213"] = " Не делаем "
    assert "42_motorized" not in expand(leads)
    fields["785213"] = "Сделан расчет"

    def records():
        return [
            dict(id="id:" + key, active=True, source=value, edits={}, version=1)
            for key, value in expand(leads).items()
        ]

    assert report(records(), 2026, [None] * 12)["annual"]["types"]["Motorized"]["count"] == 0
    fields["780775"] = 1767225600
    base, concrete, motor = records()
    assert project(base)["L"] == 200 and project(concrete)["L"] == 80
    assert project(base)["AG"] == project(concrete)["AG"] == 0
    r = project(motor)
    assert r["D"] == r["E"] == "2026-01-01"
    assert r["origin_Z"] == r["origin_AB"] == "crm"
    assert (r["L"], r["Z"], r["AB"], r["AI"]) == (155, 70, 20, 65)
    edited = project(dict(motor, edits={"Z": 0, "AB": 35}))
    assert edited["AI"] == 120 and edited["comparison_Z"] == 70 and edited["comparison_AB"] == 20
    result = report(records(), 2026, [None] * 12)
    assert [r["A"] for r in result["months"][0]["rows"]] == ["42", "42_beton", "42_motorized"]
    for period in (result["months"][0], result["annual"]):
        assert period["types"]["Motorized"]["AI"] == 65
        assert period["stats"]["L"] == 355 and period["combined"]["stats"]["L"] == 435
    raw = {"feed": [], "unlinked": [], "incomplete": []}
    sheet = load_workbook(BytesIO(workbook(records(), {}, raw)))["Месяцы"]
    assert [c.value for c in sheet[2][15:21]] == [1, 155, 70, 20, 90, 65]
    fields["785217"] = 0
    assert expand(leads)["42_motorized"]["L"] == 0
    del fields["785217"]
    assert expand(leads)["42_motorized"]["L"] == 150


def test_reconcile_across_years_excluding_manual_and_separate_parts():
    from app.installation.review import annotate, classify, registry

    existing = registry(
        [
            dict(
                id=key, source={"C": label, "E": "2025-02-01", "L": 100}, edits={"Z": 0}, version=1
            )
            for key, label in [("legacy:1", "# 77"), ("id:2_beton", "77 бетон"), ("manual:8", "77")]
        ]
    )
    row = {"A": "77", "C": "77", "E": "2025-02-01", "L": 100}
    matches = classify(row, existing)
    assert len(matches) == 1 and matches[0]["Z"] == 0 and row["reason"] == "same"
    row["E"] = None
    classify(row, existing)
    assert row["reason"] == "number"
    row["C"] = "77 Motorized"
    annotate(row, {"77": [8740498, 70752518]})
    assert row["permit"] and row["stage"] == "Контроль статуса пермита"
    classify(row, existing)
    assert not row["duplicate"] and row["reason"] == "undated"
    for status, reason in [(143, "lost"), (142, "closed")]:
        item = {"A": "77_beton", "C": "83 бетон"}
        annotate(item, {"77": [8740498, status]})
        classify(item, existing)
        assert "permit" not in item and item["reason"] == reason


def test_include_guards_against_normalized_number():
    from app.installation.router import Include, include

    with SessionLocal() as db:
        db.execute(
            text("""INSERT INTO installation_rows(id,source,edits)
        VALUES ('legacy:review1','{"C":"# 777","E":"2025-01-01"}','{}'),
               ('id:777','{"A":"777","C":"777","pending": true,"E":"2026-02-01"}','{}')""")
        )
        with pytest.raises(HTTPException) as error:
            include("id:777", Include(version=1), db)
        assert error.value.status_code == 409 and "номер" in error.value.detail


def test_annotated_number_only_suggests_matching_part():
    from app.installation.review import classify, related_index

    existing = {"42": [{"C": "42", "L": 50}], "42 бетон": [{"C": "42 бетон", "L": 30}]}
    related = related_index(existing)
    for label, price in [("#42 - B2B", 50), ("42/1", 50), ("42 FIN", 50), ("#42 - B2B бетон", 30)]:
        row = {"C": label}
        matches = classify(row, existing, related)
        assert row["reason"] == "similar" and not row["duplicate"]
        assert [m["L"] for m in matches] == [price]
    row = {"C": "42    бетон"}
    classify(row, existing, related)
    assert row["duplicate"]


def test_monthly_overhead_is_not_a_project_or_a_margin():
    from app.installation.report import OVERHEAD

    def record(key, end, income, cost, kind="Прочее"):
        return dict(
            id=key, source=dict(C=key, E=end, F=kind, L=income, AB=cost), edits={}, version=1
        )

    rows = [
        record("id:12", "2026-09-01", 120000, 40000, "New Cage"),
        record("id:13", "2026-09-02", 9526, 12000),
        record("id:12_beton", "2026-09-02", 19540, 15000, "Бетон"),
        record("other:2026-09", "2026-09-30", 1, 3456.96),
        record("other:2026-10", "2026-10-31", None, 543.04),
    ]
    result = report(rows, 2026, [None] * 12)
    sep, october = result["months"][8:10]
    overhead = sep["types"][OVERHEAD]
    assert overhead["margin"] is None and overhead["count"] == 0
    assert overhead["AH"] == overhead["AC"] == 2.67
    assert sep["combined"]["types"][OVERHEAD]["AH"] == 2.32
    assert sep["types"]["Прочее"]["AH"] > 100
    assert sep["types"]["Прочее"]["AI"] == -2474
    assert sep["stats"]["AI"] == 74069.04
    assert october["types"][OVERHEAD]["AH"] is None
    assert result["annual"]["types"][OVERHEAD]["AH"] == 3.09
    assert october["products"]["New Cage"]["AI"] == -543.04
    assert october["products"]["New Cage"]["margin"] is None
    assert sep["products"]["Прочее"]["AI"] == -2474
    for period in [sep, october, result["annual"]]:
        for view in [period, period["combined"]]:
            assert OVERHEAD not in view["products"]
            for key in ("count", "L", "AG", "AI"):
                assert sum(v[key] for v in view["products"].values()) == pytest.approx(
                    view["stats"][key]
                )

    rows[3]["edits"]["L"] = 25
    summary = report(rows, 2026, [None] * 12)["annual"]
    assert summary["products"]["Прочая выручка"]["AI"] == 25
    assert summary["products"]["New Cage"]["AI"] == 76000
    assert summary["types"][OVERHEAD]["AI"] == -3975


def test_only_confirmed_imported_dollar_markers_are_excluded():
    from app.installation.report import INCOME_MARKERS, project

    assert len(INCOME_MARKERS) == 13
    for key in INCOME_MARKERS:
        record = dict(id=key, source=dict(C="Прочее", L=1, AB=3456.96), edits={}, version=1)
        r = project(record)
        assert r["income_marker"] and r["L"] is None and r["AI"] == -3456.96
        assert r["AH"] is None and record["source"]["L"] == 1
        for value in (None, 0, 1, 25):
            assert project(dict(record, edits={"L": value}))["L"] == value
        assert project(dict(record, source={"C": "Прочее", "L": 10}))["L"] == 10
        for other in ("other:2026-10", "id:2", "manual:7"):
            assert project(dict(record, id=other))["L"] == 1


def test_other_labels_in_export_preserve_source():
    from app.installation.export import values

    project = {"F": "Прочее", "other": False}
    assert values(project, ["F"]) == ["Прочие типы работ"]
    assert values(dict(project, other=True), ["F"]) == ["Прочие расходы отдела"]
    assert project["F"] == "Прочее"


def test_trash_confirm_version_export_restore_and_permissions(monkeypatch):
    from io import BytesIO
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from openpyxl import load_workbook

    from app.auth.dependencies import get_current_user
    from app.installation.router import router

    app = FastAPI()
    app.include_router(router)
    actor = SimpleNamespace(effective_role="superadmin", is_active=True)
    app.dependency_overrides[get_current_user] = lambda: actor
    monkeypatch.setenv("INSTALLATION_PUBLISHED", "1")
    with SessionLocal() as db, TestClient(app) as client:
        try:
            rows = {
                "id:71": {"A": "71", "C": "71", "E": "2026-09-10", "L": 100},
                "id:71_beton": {"A": "71_beton", "C": "71 бетон", "E": "2026-09-10", "L": 30},
            }
            raw = {"feed": [], "unlinked": [], "incomplete": []}
            save(db, rows, 2026, [0] * 12, raw)
            edit("id:71", Edit(version=1, changes={"Z": "12"}), db)
            path = "/installation/projects/id:71/"
            url = "/installation/report?year=2026&include_history=true"
            body = {"version": 2, "confirmed": True}
            actor.effective_role = "accountant"
            assert client.post(path + "trash", json=body).status_code == 403
            actor.effective_role = "superadmin"
            assert client.post(path + "trash", json={"version": 2}).status_code == 422
            assert client.post(path + "trash", json=dict(body, confirmed=False)).status_code == 422
            assert (
                client.post("/installation/projects/other:2026-09/trash", json=body).status_code
                == 422
            )
            assert client.post(path + "trash", json=dict(body, version=1)).status_code == 409
            assert client.post(path + "trash", json=body).json() == {"version": 3}
            assert client.post(path + "trash", json=body).status_code == 409
            save(db, rows, 2026, [0] * 12, raw)
            report_data = client.get(url).json()
            assert report_data["trash"][0]["AI"] == 88
            actor.effective_role = "accountant"
            restricted = client.get(url).json()
            assert not restricted["can_manage"] and not restricted["trash"]
            assert client.post(path + "restore", json=dict(body, version=3)).status_code == 403
            actor.effective_role = "superadmin"
            assert (
                client.patch(
                    path.rstrip("/"), json={"version": 3, "changes": {"Z": "99"}}
                ).status_code
                == 409
            )
            assert report_data["annual"]["stats"]["count"] == 0
            assert report_data["annual"]["concrete"]["L"] == 30
            book = load_workbook(BytesIO(client.get("/installation/export.xlsx").content))
            assert book["Архив"]["B2"].value == "71"
            assert client.post(path + "restore", json=body).status_code == 409
            assert client.post(path + "restore", json=dict(body, version=3)).status_code == 200
            restored = client.get(url).json()
            assert not restored["trash"] and restored["annual"]["stats"]["AI"] == 88
        finally:
            db.rollback()
            db.execute(text("TRUNCATE installation_rows, installation_snapshots"))
            db.commit()


def test_import_and_incoming_share_a_deal_but_not_an_origin():
    from unittest.mock import patch

    with SessionLocal() as db, patch("app.installation.router.ensure_months"):
        db.execute(
            text("""INSERT INTO installation_snapshots(year,plans,imported_at,unmatched,raw_rows)
            VALUES(2099,'[]',now(),0,
            '{"feed":[{"A": 123}], "crm_at":"2026-12-16T10:00:00+00:00"}')""")
        )
        db.execute(
            text("""INSERT INTO installation_rows(id,source)
            VALUES ('id:123','{"A":"123","C":"Test","D":"2026-12-17"}'),
                ('id:123_motorized','{"A":"123_motorized","C":"Test Motorized",
                "D":"2026-12-17","pending": true}')""")
        )
        result = get_report(2026, db, True)
        assert result["undated"][0]["origin_queue"] == "import"
        assert result["review"][0]["origin_queue"] == "crm"
        assert "received_at" not in result["review"][0]
        assert result["annual"]["stats"]["count"] == 0
