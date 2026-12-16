from io import BytesIO

from openpyxl import Workbook, load_workbook

from app.gantt.scripts.export_workbook import export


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
