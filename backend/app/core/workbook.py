"""Presentation for server-computed, values-only XLSX snapshots."""

from datetime import date
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


def sheet(book, title, headers, rows, *, freeze="B2", formats=None):
    ws = book.create_sheet(title)
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.sheet_properties.tabColor = "17665B"
    ws.freeze_panes = freeze
    ws.append(headers)
    ws.row_dimensions[1].height = 42
    for cell in ws[1]:
        cell.fill = PatternFill("solid", fgColor="134B50")
        cell.font = Font(bold=True, color="FFFFFF")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    stripe = PatternFill("solid", fgColor="ECF6F4")
    for index, values in enumerate(rows, 2):
        for j, value in enumerate(values, 1):
            cell = ws.cell(index, j, value)
            if isinstance(value, str):
                cell.data_type = "s"
            if index % 2 == 0:
                cell.fill = stripe
            if isinstance(value, date):
                cell.number_format = "yyyy-mm-dd"
            elif isinstance(value, (int, float)) and formats and j in formats:
                cell.number_format = formats[j]
    for idx, _header in enumerate(headers, 1):
        width = max(len(str(ws.cell(r, idx).value or "")) for r in range(1, ws.max_row + 1))
        ws.column_dimensions[get_column_letter(idx)].width = max(16, min(width + 4, 45))
    ws.auto_filter.ref = ws.dimensions
    return ws


def build():
    book = Workbook()
    book.remove(book.active)
    return book


def serialize(book):
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()
