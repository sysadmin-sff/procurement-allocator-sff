"""PDF «Работа замерщиков» for a range (ADR-0063, layout — ADR-0064).

Takes `metrics.compute_metrics` and `metrics.compute_sales_report` of the
page's filter as they are: every number in the file is a field of those
results, this module only formats and lays them out.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from app.measurements.metrics import conversion_gap
from app.measurements.zone import ZONE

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
MONTHS_GENITIVE = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)
ALIGNMENT = {"week": "выровнено по неделям", "month": "выровнено по месяцам"}
BRAND = "SCREEN FACTORY FLORIDA  /  SALES OPERATIONS"
FOOTER = "Внутренний управленческий отчёт"
NO_MEASURER = "Без замерщика"
MEASURER_TITLES = {"Nazar": "Назар", "Matt Measurement": "Мэтт", "Matt": "Мэтт"}
"""How a `measurer_key` of `measurer_map` is named in the report; another key
is printed as it is."""
KINDS = (
    ("primary", "Тип «Замер»"),
    ("additional", "Тип «Доп. замер»"),
    ("legacy", "Тип «Встреча»"),
)
COST_NOTE = (
    "* Денежные показатели основаны на поле Structure Cost $, а не на "
    "подтверждённых суммах подписанных контрактов."
)

_NAVY = colors.HexColor("#172b42")
_INK = colors.HexColor("#1d2b3a")
_MUTED = colors.HexColor("#5b6b7c")
_CARD = colors.HexColor("#eef2f5")
_ZEBRA = colors.HexColor("#eef2f5")
_SUBTOTAL = colors.HexColor("#e3ebf2")
_TRACK = colors.HexColor("#e5eaef")
_BARS = (
    colors.HexColor("#3567a6"),
    colors.HexColor("#13807d"),
    colors.HexColor("#b4692d"),
    colors.HexColor("#7a4fa0"),
)

PAGE = A4
MARGIN_X = 16 * mm
BAND = 24 * mm
CONTENT_WIDTH = PAGE[0] - 2 * MARGIN_X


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


def range_title(date_from: str | date, date_to: str | date) -> str:
    """«Ноябрь 2026 | 1–30 ноября» for one whole month, else «3–16 ноября 2026»,
    «27 октября – 2 ноября 2026», «29 декабря 2025 – 4 января 2026»."""
    start, end = _day(date_from), _day(date_to)
    if start.year != end.year:
        return (
            f"{start.day} {MONTHS_GENITIVE[start.month - 1]} {start.year} – "
            f"{end.day} {MONTHS_GENITIVE[end.month - 1]} {end.year}"
        )
    if start.month != end.month:
        return (
            f"{start.day} {MONTHS_GENITIVE[start.month - 1]} – "
            f"{end.day} {MONTHS_GENITIVE[end.month - 1]} {end.year}"
        )
    days = f"{start.day}–{end.day} {MONTHS_GENITIVE[end.month - 1]}"
    if start.day == 1 and end.day == monthrange(end.year, end.month)[1]:
        return f"{MONTHS[end.month - 1]} {end.year}  |  {days}"
    return f"{days} {end.year}"


def measurer_title(key: str | None) -> str:
    return NO_MEASURER if key is None else MEASURER_TITLES.get(key, key)


def money(value: Decimal | float | None) -> str:
    """Whole dollars with thousands separators: «$752,122»."""
    if value is None:
        return "—"
    whole = Decimal(value).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return f"${whole:,}"


def percent(value: Decimal | None) -> str:
    return "—" if value is None else f"{value}%"


def deal_label(deal_number: str | None, lead_id: int) -> str:
    if not deal_number:
        return f"сделка amo {lead_id}"
    return deal_number if deal_number.startswith("#") else f"#{deal_number}"


def _plural(count: int, one: str, few: str, many: str) -> str:
    if count % 10 == 1 and count % 100 != 11:
        return one
    if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        return few
    return many


def _local(moment: datetime | str | None) -> str | None:
    if moment is None:
        return None
    if isinstance(moment, str):
        moment = datetime.fromisoformat(moment.replace("Z", "+00:00"))
    return f"{moment.astimezone(ZONE):%d.%m.%Y %H:%M}"


def _styles() -> dict[str, ParagraphStyle]:
    base = ParagraphStyle("base", fontName=FONT, fontSize=9.5, leading=13, textColor=_INK)
    return {
        "base": base,
        "title": ParagraphStyle(
            "title", parent=base, fontName=FONT_BOLD, fontSize=25, leading=30, textColor=_NAVY
        ),
        "subtitle": ParagraphStyle(
            "subtitle", parent=base, fontSize=13, leading=17, textColor=_MUTED, spaceBefore=2
        ),
        "meta": ParagraphStyle("meta", parent=base, fontSize=8.5, leading=11, textColor=_MUTED),
        "section": ParagraphStyle(
            "section",
            parent=base,
            fontName=FONT_BOLD,
            fontSize=14.5,
            leading=18,
            textColor=_NAVY,
            spaceBefore=4,
            spaceAfter=8,
        ),
        "note": ParagraphStyle("note", parent=base, fontSize=8.5, leading=11.5),
        "text": ParagraphStyle("text", parent=base, fontSize=11, leading=15),
        "card_label": ParagraphStyle(
            "card_label", parent=base, fontName=FONT_BOLD, fontSize=10, textColor=_MUTED
        ),
        "card_value": ParagraphStyle(
            "card_value", parent=base, fontName=FONT_BOLD, fontSize=22, leading=27, textColor=_NAVY
        ),
        "card_hint": ParagraphStyle(
            "card_hint", parent=base, fontSize=8, leading=10, textColor=_MUTED
        ),
    }


def _section(number: int, title: str, styles) -> Paragraph:
    return Paragraph(f"{number:02d}&nbsp;&nbsp;/&nbsp;&nbsp;{title}", styles["section"])


def _cards(items: list[tuple[str, str, str]], styles) -> Table:
    gap = 5 * mm
    card = (CONTENT_WIDTH - gap * (len(items) - 1)) / len(items)
    cells, widths = [], []
    for index, (label, value, hint) in enumerate(items):
        if index:
            cells.append("")
            widths.append(gap)
        cells.append(
            [
                Paragraph(label, styles["card_label"]),
                Spacer(1, 2 * mm),
                Paragraph(value, styles["card_value"]),
                Spacer(1, 2 * mm),
                Paragraph(hint, styles["card_hint"]),
            ]
        )
        widths.append(card)
    table = Table([cells], colWidths=widths)
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3 * mm),
        ("TOPPADDING", (0, 0), (-1, -1), 4 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4 * mm),
    ]
    for column in range(0, len(cells), 2):
        style.append(("BACKGROUND", (column, 0), (column, 0), _CARD))
    table.setStyle(TableStyle(style))
    return table


def _grid(
    rows: list[list[str]],
    widths: list[float],
    *,
    right_from: int,
    bold_rows: tuple[int, ...] = (),
    bold_last_column: bool = False,
    subtotal_rows: tuple[int, ...] = (),
) -> Table:
    """Navy header, zebra body; columns from `right_from` aligned right."""
    table = Table(rows, colWidths=widths, repeatRows=1)
    style = [
        ("FONT", (0, 0), (-1, -1), FONT, 9.5),
        ("TEXTCOLOR", (0, 0), (-1, -1), _INK),
        ("FONT", (0, 0), (-1, 0), FONT_BOLD, 9.5),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, 0), (-1, 0), _NAVY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3.5 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3.5 * mm),
        ("TOPPADDING", (0, 0), (-1, -1), 2.6 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6 * mm),
    ]
    if right_from < len(widths):
        style.append(("ALIGN", (right_from, 0), (-1, -1), "RIGHT"))
    for row in range(1, len(rows)):
        if row % 2 == 1:
            style.append(("BACKGROUND", (0, row), (-1, row), _ZEBRA))
    if bold_last_column:
        style.append(("FONT", (-1, 1), (-1, -1), FONT_BOLD, 9.5))
    for row in bold_rows:
        style.append(("FONT", (0, row), (-1, row), FONT_BOLD, 9.5))
    for row in subtotal_rows:
        style += [
            ("FONT", (0, row), (-1, row), FONT_BOLD, 9.5),
            ("BACKGROUND", (0, row), (-1, row), _SUBTOTAL),
        ]
    table.setStyle(TableStyle(style))
    return table


class _Bars(Flowable):
    """«Конверсия по количеству выездов»: one track per measurer, 0–100%."""

    ROW = 8.5 * mm
    LABEL = 30 * mm
    VALUE = 22 * mm

    def __init__(self, items: list[tuple[str, Decimal | None]]):
        super().__init__()
        self.items = items
        self.width = CONTENT_WIDTH
        self.height = self.ROW * len(items)

    def draw(self) -> None:
        canvas = self.canv
        track = self.width - self.LABEL - self.VALUE
        for index, (label, value) in enumerate(self.items):
            y = self.height - (index + 1) * self.ROW + 2 * mm
            canvas.setFillColor(_INK)
            canvas.setFont(FONT_BOLD, 10.5)
            canvas.drawString(0, y + 1.2 * mm, label)
            canvas.setFillColor(_TRACK)
            canvas.rect(self.LABEL, y, track, 4.5 * mm, stroke=0, fill=1)
            if value:
                canvas.setFillColor(_BARS[index % len(_BARS)])
                filled = track * float(min(value, Decimal(100))) / 100
                canvas.rect(self.LABEL, y, filled, 4.5 * mm, stroke=0, fill=1)
            canvas.setFillColor(_INK)
            canvas.drawString(self.LABEL + track + 4 * mm, y + 1.2 * mm, percent(value))


def _columns(body: dict, measurer: str | None) -> list[tuple[str, str | None, bool]]:
    """(header, measurer key, is the company) of the comparison table."""
    measurers = [item["measurer_key"] for item in body["total"]["measurers"]]
    if measurer is not None:
        return [(measurer_title(measurer), measurer, True)]
    return [(measurer_title(key), key, False) for key in measurers] + [("Всего", None, True)]


def _comparison(body: dict, report: dict, columns, styles) -> Table:
    def metric(key: str | None, is_company: bool) -> dict:
        if is_company:
            return body["total"]["company"]
        return next(m for m in body["total"]["measurers"] if m["measurer_key"] == key)

    def cost(key: str | None, is_company: bool) -> dict:
        return report["company"] if is_company else report["measurers"][key]

    blocks = [(metric(key, company), cost(key, company)) for _h, key, company in columns]
    company = body["total"]["company"]["conducted"]

    rows = [["Показатель", *[header for header, _k, _c in columns]]]
    rows.append(["Замеры и встречи", *[str(m["conducted"]["total"]) for m, _c in blocks]])
    for kind, label in KINDS:
        if company[kind]:
            rows.append([label, *[str(m["conducted"][kind]) for m, _c in blocks]])
    rows.append(["Сумма оценённых сделок", *[money(c["evaluated_cost"]) for _m, c in blocks]])
    rows.append(["Продано сделок", *[str(m["sales"]) for m, _c in blocks]])
    rows.append(["Сумма проданных сделок*", *[money(c["sold_cost"]) for _m, c in blocks]])
    rows.append(["Конверсия по количеству", *[percent(c["conversion_count"]) for _m, c in blocks]])
    conversion_row = len(rows) - 1
    rows.append(["Конверсия по сумме*", *[percent(c["conversion_cost"]) for _m, c in blocks]])
    rows.append(["Замерных дней", *[str(m["visit_days"]) for m, _c in blocks]])
    rows.append(["Выездов на замерный день", *[m["per_visit_day"] or "—" for m, _c in blocks]])

    first = CONTENT_WIDTH * (0.42 if len(columns) <= 3 else 0.32)
    other = (CONTENT_WIDTH - first) / len(columns)
    return _grid(
        rows,
        [first] + [other] * len(columns),
        right_from=1,
        bold_rows=(conversion_row,),
        bold_last_column=len(columns) > 1,
    )


def _cost_note(report: dict) -> str:
    note = COST_NOTE
    missing = report["company"]["evaluated_without_cost"]
    if missing:
        word = _plural(missing, "сделки", "сделок", "сделок")
        note += f" У {missing} {word} поле не заполнено — они в суммы не вошли."
    return note


def _gap_sentence(report: dict) -> str | None:
    gap = conversion_gap(report)
    if gap is None:
        return None
    best, worst, times = gap
    measurers = report["measurers"]
    return (
        f"Конверсия по количеству выездов: {measurer_title(best)} — "
        f"{percent(measurers[best]['conversion_count'])}, {measurer_title(worst)} — "
        f"{percent(measurers[worst]['conversion_count'])}, разница примерно в "
        f"{str(times).replace('.', ',')} раза."
    )


def _sold_table(body: dict, report: dict) -> Table | None:
    if not report["sold"]:
        return None
    order = [item["measurer_key"] for item in body["total"]["measurers"]]
    rows = [["Замерщик", "Сделка", "Structure Cost"]]
    subtotals = []
    for key in order:
        deals = [deal for deal in report["sold"] if deal["measurer_key"] == key]
        if not deals:
            continue
        name = measurer_title(key)
        for deal in deals:
            rows.append(
                [
                    name,
                    deal_label(deal["deal_number"], deal["lead_id"]),
                    money(deal["structure_cost"]),
                ]
            )
        block = report["measurers"][key]
        count = block["sold"]
        rows.append(
            [
                f"Итого {name}",
                f"{count} {_plural(count, 'сделка', 'сделки', 'сделок')}",
                money(block["sold_cost"]),
            ]
        )
        subtotals.append(len(rows) - 1)
    widths = [CONTENT_WIDTH * 0.39, CONTENT_WIDTH * 0.34, CONTENT_WIDTH * 0.27]
    return _grid(rows, widths, right_from=3, subtotal_rows=tuple(subtotals))


def _decorate(footer: str):
    def draw(canvas, document) -> None:
        width, height = PAGE
        canvas.saveState()
        canvas.setFillColor(_NAVY)
        canvas.rect(0, height - BAND, width, BAND, stroke=0, fill=1)
        canvas.setFillColor(colors.white)
        canvas.setFont(FONT_BOLD, 11.5)
        canvas.drawString(MARGIN_X, height - BAND / 2 - 4, BRAND)
        canvas.setFillColor(_MUTED)
        canvas.setFont(FONT, 8)
        canvas.drawString(MARGIN_X, 12 * mm, footer)
        canvas.setFont(FONT_BOLD, 9)
        canvas.drawRightString(width - MARGIN_X, 12 * mm, str(document.page))
        canvas.restoreState()

    return draw


def build_metrics_pdf(
    body: dict, report: dict, *, measurer: str | None, generated_at: datetime
) -> bytes:
    """`body` is `compute_metrics(...)` for the page's filter, `report` —
    `compute_sales_report` over it."""
    _register_fonts()
    styles = _styles()
    requested = body["requested"]
    company = body["total"]["company"]
    money_total = report["company"]

    subtitle = range_title(requested["from"], requested["to"])
    if measurer is not None:
        subtitle += f"  |  {measurer_title(measurer)}"
    story: list = [
        Paragraph("Работа замерщиков", styles["title"]),
        Paragraph(subtitle.replace("  ", "&nbsp;&nbsp;"), styles["subtitle"]),
    ]
    notes = []
    if (body["from"], body["to"]) != (requested["from"], requested["to"]):
        notes.append(
            f"Цифры за {format_range(body['from'], body['to'])} "
            f"({ALIGNMENT.get(body['group_by'], '')})."
        )
    if body["total"]["is_partial"]:
        notes.append("Период ещё идёт — цифры на момент формирования.")
    if notes:
        story.append(Paragraph(" ".join(notes), styles["meta"]))
    story.append(Spacer(1, 6 * mm))

    conducted = company["conducted"]
    parts = [
        f"{conducted[kind]} {_plural(conducted[kind], *forms)}"
        for kind, forms in (
            ("primary", ("замер", "замера", "замеров")),
            ("additional", ("доп. замер", "доп. замера", "доп. замеров")),
            ("legacy", ("встреча", "встречи", "встреч")),
        )
        if conducted[kind]
    ]
    story.append(
        _cards(
            [
                ("Выезды", str(conducted["total"]), " + ".join(parts) or "выездов нет"),
                ("Оценено", money(money_total["evaluated_cost"]), "Structure Cost"),
                (
                    "Продано",
                    str(company["sales"]),
                    f"Structure Cost: {money(money_total['sold_cost'])}",
                ),
            ],
            styles,
        )
    )
    story.append(Spacer(1, 7 * mm))

    columns = _columns(body, measurer)
    story.append(_section(1, "Сравнение показателей", styles))
    story.append(_comparison(body, report, columns, styles))
    story.append(Spacer(1, 2.5 * mm))
    story.append(Paragraph(_cost_note(report), styles["note"]))

    measurers = [(key, block) for key, block in report["measurers"].items()]
    if measurers:
        bars = [_section(2, "Конверсия по количеству выездов", styles)]
        bars.append(
            _Bars([(measurer_title(key), block["conversion_count"]) for key, block in measurers])
        )
        sentence = _gap_sentence(report)
        if sentence:
            bars += [Spacer(1, 4 * mm), Paragraph(sentence, styles["text"])]
        story += [Spacer(1, 7 * mm), KeepTogether(bars)]

    story += [PageBreak(), Paragraph("Продажи", styles["title"]), Spacer(1, 5 * mm)]
    story.append(_section(3, "Проданные сделки", styles))
    sold = _sold_table(body, report)
    story.append(
        sold if sold is not None else Paragraph("Продаж по выездам периода нет.", styles["text"])
    )
    story.append(Spacer(1, 3 * mm))
    story.append(
        Paragraph(
            "Продажа — сделка передана в отдел монтажа; засчитывается последнему "
            "проведённому выезду до продажи. Выезды периода, продажа — на момент формирования.",
            styles["note"],
        )
    )

    footer = f"{FOOTER}  •  {_local(generated_at)}"
    freshness = _local(body.get("data_as_of"))
    footer += (
        f"  •  данные amoCRM на {freshness}" if freshness else "  •  синхронизации ещё не было"
    )
    buffer = BytesIO()
    document = BaseDocTemplate(
        buffer,
        pagesize=PAGE,
        leftMargin=MARGIN_X,
        rightMargin=MARGIN_X,
        topMargin=BAND + 8 * mm,
        bottomMargin=22 * mm,
        title=f"Работа замерщиков — {format_range(requested['from'], requested['to'])}",
        author="procurement-allocator",
    )
    frame = Frame(
        MARGIN_X,
        22 * mm,
        CONTENT_WIDTH,
        PAGE[1] - BAND - 8 * mm - 22 * mm,
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
    )
    document.addPageTemplates([PageTemplate(id="report", frames=[frame], onPage=_decorate(footer))])
    document.build(story)
    return buffer.getvalue()
