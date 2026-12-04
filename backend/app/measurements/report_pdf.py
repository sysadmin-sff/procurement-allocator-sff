"""PDF of the «Замеры» page for a range (ADR-0063).

Takes the result of `metrics.compute_metrics` as is: every number in the file
is a field of that response, nothing is summed or derived here.
"""

from __future__ import annotations

from datetime import date, datetime
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.measurements.zone import TIMEZONE_NAME, ZONE

FONT = "MeasurementsSans"
FONT_BOLD = "MeasurementsSans-Bold"

# (regular, bold): DejaVu from `fonts-dejavu-core` in the backend image, Arial
# on a developer's Windows or macOS machine. Built-in PDF fonts lack Cyrillic.
FONT_CANDIDATES: tuple[tuple[str, str], ...] = (
    (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    (
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ),
)

MONTHS = (
    "Январь",
    "Февраль",
    "Март",
    "Апрель",
    "Май",
    "Июнь",
    "Июль",
    "Август",
    "Сентябрь",
    "Октябрь",
    "Ноябрь",
    "Декабрь",
)
GROUPING = {"week": "по неделям", "month": "по месяцам"}
ALIGNMENT = {"week": "выровнено по неделям", "month": "выровнено по месяцам"}
NO_MEASURER = "Без замерщика"

_INK = colors.HexColor("#1f2937")
_MUTED = colors.HexColor("#6b7280")
_RULE = colors.HexColor("#d1d5db")
_HEAD_FILL = colors.HexColor("#f3f4f6")
_TOTAL_FILL = colors.HexColor("#f9fafb")


class PdfFontMissing(RuntimeError):
    """No TTF with Cyrillic found; the API answers 503."""


def _register_fonts() -> None:
    if FONT in pdfmetrics.getRegisteredFontNames():
        return
    for regular, bold in FONT_CANDIDATES:
        if Path(regular).is_file() and Path(bold).is_file():
            pdfmetrics.registerFont(TTFont(FONT, regular))
            pdfmetrics.registerFont(TTFont(FONT_BOLD, bold))
            return
    raise PdfFontMissing("no Cyrillic TTF font for the PDF (install fonts-dejavu-core)")


def _day(value: str | date) -> date:
    return value if isinstance(value, date) else date.fromisoformat(value)


def format_range(date_from: str | date, date_to: str | date) -> str:
    start, end = _day(date_from), _day(date_to)
    if start.year == end.year:
        return f"{start:%d.%m}–{end:%d.%m.%Y}"
    return f"{start:%d.%m.%Y}–{end:%d.%m.%Y}"


def filename(date_from: str | date, date_to: str | date) -> str:
    return f"Замеры {format_range(date_from, date_to)}.pdf"


def ascii_filename(date_from: str | date, date_to: str | date) -> str:
    return f"measurements_{_day(date_from).isoformat()}_{_day(date_to).isoformat()}.pdf"


def _period_label(start: str | date, end: str | date, group_by: str) -> str:
    first = _day(start)
    if group_by == "month":
        return f"{MONTHS[first.month - 1]} {first.year}"
    return format_range(start, end)


def _measurer_label(key: str | None) -> str:
    return NO_MEASURER if key is None else key


def _ratio(value: str | None) -> str:
    return "—" if value is None else value


def _sales(block: dict) -> str:
    percent = block["sales_percent"]
    return f"{block['sales']}" if percent is None else f"{block['sales']} ({percent}%)"


def _local(moment: datetime | str | None) -> str | None:
    if moment is None:
        return None
    if isinstance(moment, str):
        moment = datetime.fromisoformat(moment.replace("Z", "+00:00"))
    return f"{moment.astimezone(ZONE):%d.%m.%Y %H:%M}"


def _styles() -> dict[str, ParagraphStyle]:
    base = ParagraphStyle("base", fontName=FONT, fontSize=9, leading=12, textColor=_INK)
    return {
        "title": ParagraphStyle("title", parent=base, fontName=FONT_BOLD, fontSize=16, leading=20),
        "meta": ParagraphStyle("meta", parent=base, fontSize=8.5, textColor=_MUTED),
        "h2": ParagraphStyle(
            "h2", parent=base, fontName=FONT_BOLD, fontSize=12, leading=16, spaceBefore=6
        ),
        "h3": ParagraphStyle("h3", parent=base, fontName=FONT_BOLD, fontSize=10, leading=14),
    }


def _head_cells(labels: list[str]) -> list[Paragraph]:
    """Header labels wrap inside their column instead of running into the next."""
    left = ParagraphStyle("head", fontName=FONT_BOLD, fontSize=8.5, leading=10, textColor=_MUTED)
    right = ParagraphStyle("head-right", parent=left, alignment=TA_RIGHT)
    return [Paragraph(label, left if index == 0 else right) for index, label in enumerate(labels)]


def _table(rows: list[list[str]], widths: list[float], bold_rows: tuple[int, ...]) -> Table:
    table = Table([_head_cells(rows[0]), *rows[1:]], colWidths=widths, repeatRows=1)
    style = [
        ("FONT", (0, 0), (-1, -1), FONT, 9),
        ("FONT", (0, 0), (-1, 0), FONT_BOLD, 8.5),
        ("TEXTCOLOR", (0, 0), (-1, -1), _INK),
        ("TEXTCOLOR", (0, 0), (-1, 0), _MUTED),
        ("BACKGROUND", (0, 0), (-1, 0), _HEAD_FILL),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.75, _RULE),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, _RULE),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for row in bold_rows:
        style += [
            ("FONT", (0, row), (-1, row), FONT_BOLD, 9),
            ("BACKGROUND", (0, row), (-1, row), _TOTAL_FILL),
        ]
    table.setStyle(TableStyle(style))
    return table


SUMMARY_HEAD = [
    "",
    "Проведено",
    "Замер",
    "Доп. замер",
    "Встреча",
    "Продажи",
    "Замерных дней",
    "На замерный день",
    "В среднем в неделю",
]
PERIODS_HEAD = [
    "Период",
    "Проведено",
    "Продажи",
    "Предстоящие",
    "Просроченные",
    "Замерных дней",
    "На замерный день",
    "В неделю",
]


def _summary_row(label: str, block: dict) -> list[str]:
    conducted = block["conducted"]
    return [
        label,
        str(conducted["total"]),
        str(conducted["primary"]),
        str(conducted["additional"]),
        str(conducted["legacy"]),
        _sales(block),
        str(block["visit_days"]),
        _ratio(block["per_visit_day"]),
        _ratio(block["per_week_avg"]),
    ]


def _period_row(label: str, block: dict | None) -> list[str]:
    if block is None:
        return [label] + ["—"] * (len(PERIODS_HEAD) - 1)
    return [
        label,
        str(block["conducted"]["total"]),
        _sales(block),
        str(block["planned"]["upcoming"]),
        str(block["planned"]["overdue"]),
        str(block["visit_days"]),
        _ratio(block["per_visit_day"]),
        _ratio(block["per_week_avg"]),
    ]


def _entities(body: dict, measurer: str | None) -> list[tuple[str, str | None, bool]]:
    """(label, measurer key, is the company) in the page's order."""
    company = "Компания" if measurer is None else f"Компания (фильтр: {measurer})"
    found = [(company, None, True)]
    found += [
        (_measurer_label(item["measurer_key"]), item["measurer_key"], False)
        for item in body["total"]["measurers"]
    ]
    return found


def _block_of(section: dict, key: str | None, is_company: bool) -> dict | None:
    if is_company:
        return section["company"]
    return next((m for m in section["measurers"] if m["measurer_key"] == key), None)


def build_metrics_pdf(body: dict, *, measurer: str | None, generated_at: datetime) -> bytes:
    """`body` is `compute_metrics(...)` for the page's filter."""
    _register_fonts()
    styles = _styles()
    page = landscape(A4)
    margin = 14 * mm
    width = page[0] - 2 * margin

    requested = body["requested"]
    story: list = [
        Paragraph(f"Замеры за {format_range(requested['from'], requested['to'])}", styles["title"])
    ]
    meta = [f"Группировка {GROUPING.get(body['group_by'], body['group_by'])}"]
    if (body["from"], body["to"]) != (requested["from"], requested["to"]):
        meta.append(
            f"показано {format_range(body['from'], body['to'])} "
            f"({ALIGNMENT.get(body['group_by'], '')})"
        )
    if measurer is not None:
        meta.append(f"замерщик: {measurer}")
    story.append(Paragraph(" · ".join(meta), styles["meta"]))
    freshness = _local(body.get("data_as_of"))
    story.append(
        Paragraph(
            f"Сформировано {_local(generated_at)} ({TIMEZONE_NAME})"
            + (f" · данные amoCRM на {freshness}" if freshness else " · синхронизации ещё не было"),
            styles["meta"],
        )
    )
    if body["total"]["is_partial"]:
        story.append(Paragraph("Диапазон включает текущий, неполный период.", styles["meta"]))
    story.append(Spacer(1, 5 * mm))

    entities = _entities(body, measurer)
    story.append(Paragraph("Сводка", styles["h2"]))
    summary = [SUMMARY_HEAD] + [
        _summary_row(label, _block_of(body["total"], key, is_company))
        for label, key, is_company in entities
    ]
    first = width * 0.22
    story.append(_table(summary, [first] + [(width - first) / 8] * 8, bold_rows=(1,)))
    story.append(
        Paragraph(
            "Продажи — проведённые замеры, после которых сделка передана в отдел монтажа "
            "(в скобках — доля от проведённых).",
            styles["meta"],
        )
    )
    story.append(Spacer(1, 4 * mm))

    story.append(Paragraph(f"По периодам ({GROUPING.get(body['group_by'], '')})", styles["h2"]))
    first = width * 0.2
    widths = [first] + [(width - first) / 7] * 7
    for label, key, is_company in entities:
        rows = [PERIODS_HEAD]
        for period in body["periods"]:
            name = _period_label(period["period_start"], period["period_end"], body["group_by"])
            if period["is_partial"]:
                name += " (неполный)"
            rows.append(_period_row(name, _block_of(period, key, is_company)))
        rows.append(_period_row("Итого", _block_of(body["total"], key, is_company)))
        story.append(
            KeepTogether(
                [
                    Spacer(1, 2 * mm),
                    Paragraph(label, styles["h3"]),
                    _table(rows, widths, bold_rows=(len(rows) - 1,)),
                ]
            )
        )

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=page,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
        title=f"Замеры за {format_range(requested['from'], requested['to'])}",
        author="procurement-allocator",
    )
    document.build(story)
    return buffer.getvalue()
