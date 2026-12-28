"""Export every period, preserving the distinction between sources and accounting edits."""

from datetime import date

from fastapi import HTTPException
from sqlalchemy import text

from app.core.workbook import build, serialize, sheet
from app.installation.report import MONEY as COST_KEYS
from app.installation.report import (
    OVERHEAD,
    order_projects,
    order_review,
    project,
    total,
    work_records,
)
from app.installation.snapshot import SOURCE

HEADERS = dict(
    zip(
        "A C D E F G H I J K L M N O P Q R S T U V W X Y Z AA AB AC AD AG AH AI AJ".split(),
        (
            "ID|Проект|Начало монтажа|Окончание проекта|Тип проекта|Площадь, ft²|Цена / ft²|"
            "Материалы / ft²|Монтаж / ft²|Бригада|Доход|План материалов|План материалов, %|"
            "План работ|План работ, %|Закупка|Дозакупка|Освещение|Возврат|Закупка итого|"
            "Инженерный план|Инж. план, %|Пермит|Пермит, %|Материалы|Материалы, %|Монтаж|"
            "Монтаж, %|Комиссия|Затраты|Затраты, %|Прибыль|Заметки"
        ).split("|"),
        strict=True,
    )
)
MONEY = '"$"#,##0.00;[Red]("$"#,##0.00);"$"0.00'
PERCENT = '0.00"%"'


def formats(keys):
    return {
        i: MONEY if k in "H I J L M O Q R S T U V X Z AB AD AG AI".split() else PERCENT
        for i, k in enumerate(keys, 1)
        if k not in "A C D E F G K AJ".split()
    }


def values(row, keys):
    result = []
    for key in keys:
        value = row.get(key)
        if key == "F" and value == "Прочее" and "other" in row:
            value = OVERHEAD if row["other"] else "Прочие типы работ"
        if key in ("D", "E") and isinstance(value, str):
            try:
                value = date.fromisoformat(value)
            except ValueError:
                pass
        result.append(value)
    return result


def workbook(records, plans, raw, include_concrete=False):
    book = build()
    periods = {}
    inactive = []
    placeholders = []
    pending = []
    comparison = []
    for record in work_records(records):
        r = project(record)
        if not record["active"] or record.get("excluded") or r.get("motor_disabled"):
            inactive.append(r)
            continue
        for key in COST_KEYS:
            if "comparison_" + key in r:
                comparison.append(
                    [
                        r.get("A"),
                        r["C"],
                        r.get("E"),
                        HEADERS[key],
                        r[key],
                        r["comparison_" + key],
                        "На проверке"
                        if r.get("pending")
                        else "Учтено"
                        if r.get("E")
                        else "Без окончания",
                    ]
                )
        if r.get("pending"):
            pending.append(r)
            continue
        if r["other"] and not record["edits"] and "A" not in record["source"]:
            periods.setdefault(r["E"][:7], [])
            placeholders.append(r)
            continue
        periods.setdefault((r.get("E") or "")[:7], []).append(r)
    summary = []
    rows = []
    for key, group in sorted(periods.items(), key=lambda x: x[0] or "9999"):
        group = order_projects(group) if key else order_review(group)
        rows.extend(group)
        stats = total([r for r in group if include_concrete or not r["concrete"]])
        concrete = total([r for r in group if r["concrete"]])
        motor = total([r for r in group if r.get("F") == "Motorized" and not r["concrete"]])
        plan = None
        if key:
            year, month = map(int, key.split("-"))
            plan = plans.get(year, [None] * 12)[month - 1]
        summary.append(
            [
                key or "Без даты",
                stats["count"],
                plan,
                stats["L"],
                stats["AG"],
                stats["AI"],
                stats["X"],
                stats["Z"],
                stats["AB"],
                stats["AD"],
                "С бетоном" if include_concrete else "Без бетона",
                concrete["count"],
                concrete["L"],
                concrete["AG"],
                concrete["AI"],
                motor["count"],
                motor["L"],
                motor["Z"],
                motor["AB"],
                motor["AG"],
                motor["AI"],
            ]
        )
    sheet(
        book,
        "Месяцы",
        [
            "Месяц",
            "Проекты",
            "План",
            "Выручка",
            "Расходы",
            "Прибыль",
            "Пермит",
            "Материалы",
            "Монтаж",
            "Комиссия отдельно",
            "Итоги",
            "Бетон · проекты",
            "Бетон · доход",
            "Бетон · расход",
            "Бетон · прибыль",
            "Motorized · проекты",
            "Motorized · доход",
            "Motorized · материалы",
            "Motorized · монтаж",
            "Motorized · расход",
            "Motorized · прибыль",
        ],
        summary,
        formats={i: MONEY for i in [*range(3, 11), 13, 14, 15, *range(17, 22)]},
    )
    for title, entries in [
        ("Проекты", rows),
        ("На проверке", order_review(pending)),
        ("Архив", inactive),
        ("Пустые месячные строки", placeholders),
        ("Без названия", raw["incomplete"]),
    ]:
        if not entries and title in {"Архив", "Пустые месячные строки"}:
            continue
        sheet(
            book,
            title,
            [*HEADERS.values(), "Ключ записи"],
            (values(r, HEADERS) + [r.get("id")] for r in entries),
            freeze="C2",
            formats=formats(HEADERS),
        )
    if comparison:
        sheet(
            book,
            "Сверка расходов",
            ["ID", "Проект", "Окончание", "Статья", "Бухгалтерия", "По данным CRM", "Статус"],
            comparison,
            formats={5: MONEY, 6: MONEY},
            freeze="C2",
        )
    loose = set(raw["unlinked"])
    for title, entries in [
        ("Архив n8ndata" if raw.get("crm_at") else "n8ndata", raw["feed"]),
        (
            "Архив без связи" if raw.get("crm_at") else "Без связи",
            [r for r in raw["feed"] if r["A"] is None or str(r["A"]) in loose],
        ),
    ]:
        sheet(
            book,
            title,
            [HEADERS[k] for k in SOURCE],
            (values(r, SOURCE) for r in entries),
            freeze="C2",
            formats=formats(SOURCE),
        )
    return serialize(book)


def export_all(db, include_concrete=False):
    db.execute(text("SELECT pg_advisory_xact_lock_shared(15672026)"))
    raw = db.scalar(
        text("SELECT raw_rows FROM installation_snapshots ORDER BY imported_at DESC LIMIT 1")
    )
    if raw is None:
        raise HTTPException(409, "Для полной выгрузки повторите импорт книги")
    plans = dict(db.execute(text("SELECT year,plans FROM installation_snapshots")).tuples().all())
    records = db.execute(text("SELECT * FROM installation_rows ORDER BY id")).mappings().all()
    db.commit()
    return workbook(records, plans, raw, include_concrete)
