from datetime import datetime
from io import BytesIO

from openpyxl import Workbook, load_workbook

from app.gantt.scripts.compare_workbook import compare, kind
from app.gantt.scripts.export_workbook import export


def test_grid_recognizes_unnumbered_prefix_and_ignores_totals(capsys):
    book = Workbook()
    book.active.title = "Data"
    book.active.append(["id", "no", "name", "crew", "day", "days"])
    book.active.append(["1_dop1", "2493 доп 1", "", "A", datetime(2026, 11, 1), 1])
    sheet = book.create_sheet("Ноябрь 2026")
    sheet["A5"], sheet["C5"], sheet["C6"] = "A", "2493 доп 1", 1
    stream = BytesIO()
    book.save(stream)
    compare(stream)
    assert "source 1 grid 1 same day/project/type 1 same crew too 1" in capsys.readouterr().out
    assert kind("1_dop1") != kind("#2493 доп 2")
    assert kind("1_beton") != kind("#2493 доп бетон")


def test_export_is_limited_to_source_data_without_deduplication():
    book = Workbook()
    book.active.title = "Data"
    book.active.append(["deal_id", "deal_no", "name", "brigade", "start", "days", "status"])
    book.active.append([1, "A"])
    book.active.append([None, "B"])
    book.active.append([])
    book.active.append([1, "C"])
    book.create_sheet("Архив").append([2, "D"])
    buf = BytesIO()
    book.save(buf)
    result = load_workbook(BytesIO(export(buf))).active
    assert result.max_row == 4
    assert [result.cell(i, 8).value for i in range(2, 5)] == [2, 3, 5]
    assert "Повтор ID" in result["I2"].value
    assert "Нет ID" in result["I3"].value
