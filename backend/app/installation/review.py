"""Read-only reconciliation with the existing register across all years."""

import re
from collections import defaultdict

from app.installation.crm import number_key
from app.installation.report import project

PIPELINES = {8740498: "Пермит", 8740506: "Монтаж", 8740510: "Завершение сделки"}
PERMIT = {
    70752506: "Неразобранное",
    90723834: "Change order",
    70752510: "Проверить документы",
    76756310: "Ожидаем документы от клиента",
    70752518: "Контроль статуса пермита",
    78637646: "Работа с замечаниями",
    79812750: "Загрузить пермит",
    70753834: "Пермит получен (на монтаж)",
    70753838: "Требуется закрывающая инспекция",
    70753846: "Инспекция заказана",
    70753850: "Spot Survey",
    76754054: "Инспекция не пройдена",
}


def number(row):
    label = " ".join(number_key(row.get("C")).split())
    return "" if "без номера" in label else label


def registry(records):
    by_number = defaultdict(list)
    for record in records:
        if record["id"].startswith(("manual:", "other:")):
            continue
        row = project(record)
        if key := number(row):
            by_number[key].append(row)
    return by_number


def annotate(row, routes):
    key = str(row.get("A")).split("_")[0]
    if row.get("unavailable") or key not in routes:
        return
    pipeline, stage = routes[key]
    row["pipeline"] = PIPELINES.get(pipeline, "Другая воронка")
    if stage == 143:
        row["lost"] = True
        row["stage"] = "Закрыто без реализации"
    elif stage == 142:
        row["stage"] = "Успешно закрыто"
        row["won"] = True
    elif pipeline == 8740498:
        row["permit"] = True
        row["stage"] = PERMIT.get(stage, f"Этап {stage}")


def related_key(row):
    key = number(row)
    match = re.match(r"^(\d+)(?=$|[ /-])", key)
    if not match:
        return None
    return (match[1], key.endswith(" бетон"), key.endswith(" motorized"))


def related_index(existing):
    related = defaultdict(list)
    for group in existing.values():
        for row in group:
            if key := related_key(row):
                related[key].append(row)
    return related


def classify(row, existing, related=None):
    matches = existing.get(number(row), [])
    row["duplicate"] = bool(matches)
    if not matches and related:
        matches = related.get(related_key(row), [])
    exact = any(
        row.get("E")
        and row.get("L") is not None
        and row["E"] == m.get("E")
        and row["L"] == m.get("L")
        for m in matches
    )
    if row.get("unavailable"):
        reason = "missing"
    elif matches and not row["duplicate"]:
        reason = "similar"
    elif matches:
        reason = "same" if exact else "number"
    elif row.get("lost"):
        reason = "lost"
    elif row.get("cost_issue") and row.get("E"):
        reason = "cost"
    elif not number(row):
        reason = "unnumbered"
    elif row.get("E"):
        reason = "ready"
    elif row.get("won"):
        reason = "closed"
    elif row.get("D"):
        reason = "started"
    else:
        reason = "undated"
    row["reason"] = reason
    return [
        {k: m.get(k) for k in ("id", "C", "D", "E", "F", "L", "Z", "AB", "AI")} for m in matches
    ]
