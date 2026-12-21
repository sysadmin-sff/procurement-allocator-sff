"""Compare a read-only Gantt export with its monthly grids, including merged crew lanes."""

import argparse
import re
from collections import Counter
from datetime import datetime, timedelta

import openpyxl


def number(value):
    match = re.search(r"#?(\d+)", str(value))
    return match[1] if match else ""


def kind(label):
    text = label.lower()
    extra = re.search(r"(?:dop|доп)[ _-]*(\d*)", text)
    if "beton" in text or "бетон" in text:
        return "dop_concrete" if extra else "concrete"
    if extra:
        return "dop" + extra[1]
    return "mount"


def norm(value):
    return " ".join(str(value).lower().split())


def compare(stream):
    book = openpyxl.load_workbook(stream, read_only=True, data_only=True)
    rows = [r for r in book["Data"].iter_rows(min_row=2, max_col=7, values_only=True) if r[0]]
    expected = Counter()
    keys = Counter()
    for key, no, _, crew, day, days, _ in rows:
        keys[key] += 1
        if not isinstance(day, datetime) or not days or int(days) <= 0:
            continue
        for offset in range(int(days)):
            d = day.date() + timedelta(days=offset)
            expected[d.strftime("%Y-%m"), d.day, number(no), kind(str(key)), norm(crew)] += 1
    print("rows", len(rows), "duplicate keys", sum(n - 1 for n in keys.values()))
    names = (
        "январь февраль март апрель май июнь июль август сентябрь октябрь ноябрь декабрь".split()
    )
    for sheet in book.worksheets:
        parts = sheet.title.lower().split()
        if len(parts) != 2 or parts[0] not in names or not parts[1].isdecimal():
            continue
        month = f"{parts[1]}-{names.index(parts[0]) + 1:02}"
        planned = Counter({k: v for k, v in expected.items() if k[0] == month})
        seen = Counter()
        crew = ""
        for row in sheet.iter_rows(min_row=5, max_col=33, values_only=True):
            if row[0]:
                crew = norm(row[0])
            for day, val in enumerate(row[2:], 1):
                if isinstance(val, str) and re.match(r"^\s*#?\d+", val):
                    seen[month, day, number(val), kind(str(val)), crew] += 1

        def without_crew(values):
            result = Counter()
            for k, v in values.items():
                result[k[:-1]] += v
            return result

        shared = without_crew(planned) & without_crew(seen)
        print(
            month,
            "source",
            planned.total(),
            "grid",
            seen.total(),
            "same day/project/type",
            shared.total(),
            "same crew too",
            (planned & seen).total(),
        )
    book.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file")
    with open(parser.parse_args().file, "rb") as file:
        compare(file)
