"""Export only nonempty rows from the supplied Gantt Data sheet. No DB or CRM."""

import argparse
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

from app.core.workbook import build, serialize, sheet


def export(stream):
    source = load_workbook(stream, read_only=True, data_only=True)
    try:
        data = source["Data"].iter_rows(max_col=7, values_only=True)
        if next(data) != ("deal_id", "deal_no", "name", "brigade", "start", "days", "status"):
            raise ValueError("Unexpected Gantt Data headers")
        rows = [(i, row) for i, row in enumerate(data, 2) if any(v is not None for v in row)]
    finally:
        source.close()
    counts = Counter(str(row[0]) for _, row in rows if row[0] is not None)

    def checked():
        for i, row in rows:
            flags = []
            if row[0] is None:
                flags.append("Нет ID")
            elif counts[str(row[0])] > 1:
                flags.append("Повтор ID")
            if not row[4]:
                flags.append("Нет даты")
            if not row[5]:
                flags.append("Нет длительности")
            yield [*row, i, ", ".join(flags)]

    book = build()
    sheet(
        book,
        "Гант",
        [
            "ID работы",
            "Проект",
            "Название",
            "Бригада",
            "Начало",
            "Дни",
            "Статус",
            "Строка Data",
            "Проверить",
        ],
        checked(),
        freeze="C2",
    )
    return serialize(book)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.source.open("rb") as file:
        data = export(file)
    with args.output.open("xb") as dest:
        dest.write(data)
