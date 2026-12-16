"""Run python -m app.installation.snapshot <export.xlsx> against an isolated local DB."""

import hashlib
import json
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import openpyxl
from openpyxl.utils import get_column_letter
from sqlalchemy import text

from app.installation.report import MANUAL

SOURCE = "A C D E G K L M O Q R S T".split()


def normalize(v):
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def read_cell(cell):
    v = cell.value
    if isinstance(v, datetime):
        fmt = cell.number_format.lower()
        if fmt == "yyyy/m":
            return f"{v.year}/{v.month}"
        if fmt == "yyyy/mm":
            return f"{v.year}/{v.month:02d}"
        if fmt == "yyyy.mm":
            return f"{v.year}.{v.month:02d}"
    return normalize(v)


def parse(stream):
    book = openpyxl.load_workbook(stream, read_only=True, data_only=True)
    data = book["n8ndata"]
    if data["A1"].value != "ID" or book["Проекты"]["E6"].value != "Дата окончания проекта":
        raise ValueError("Проверьте заголовки исходной книги")
    feed = {}
    raw = {"feed": [], "incomplete": []}
    for row in data.iter_rows(min_row=2, max_col=13):
        values = dict(zip(SOURCE, map(read_cell, row), strict=True))
        if any(v is not None for v in values.values()):
            raw["feed"].append(values)
        if values["A"] is None:
            continue
        key = str(values["A"])
        if key in feed:
            raise ValueError("Дублирующийся ID в n8ndata")
        feed[key] = values
    records = {}
    for row in book["Проекты"].iter_rows(min_row=7, max_col=36):
        values = {get_column_letter(i): read_cell(v) for i, v in enumerate(row, 1)}
        if not values["C"]:
            if any(values[k] is not None for k in SOURCE + MANUAL):
                raw["incomplete"].append({k: v for k, v in values.items() if k not in ("AE", "AF")})
            continue
        r = {k: values[k] for k in SOURCE + MANUAL}
        if r["A"] is not None:
            key = str(r["A"])
            if key in feed:
                incoming = feed.pop(key)
                if not key.startswith("prochee_"):
                    r.update(incoming)
            identity = "id:" + key
        else:
            legacy = json.dumps(
                [normalize(row[2].value), r["D"], r["F"], r["K"], r["L"]], ensure_ascii=False
            )
            identity = "legacy:" + hashlib.sha256(legacy.encode()).hexdigest()[:24]
        if not r["C"]:
            raise ValueError("Не заполнено название проекта")
        r["C"] = str(r["C"])
        for k in ("D", "E"):
            if r[k]:
                date.fromisoformat(str(r[k]))
        for k in "G L M O Q R S T V X Z AB AD".split():
            if r[k] in (None, ""):
                r[k] = None
            else:
                v = Decimal(str(r[k]))
                if not v.is_finite():
                    raise ValueError("Некорректная сумма")
                r[k] = float(v)
        if r["C"].strip().lstrip("#").lower().startswith("прочее") and r["E"]:
            identity = "other:" + r["E"][:7]
            r["F"] = "Прочее"
        if identity in records:
            raise ValueError("Неоднозначная идентификация проекта")
        records[identity] = r
    if not records:
        raise ValueError("Нет проектов")
    year = int(book["Дашборд"]["K3"].value)
    plans = [
        v
        for v in next(
            book["data"].iter_rows(min_row=3, max_row=3, min_col=2, max_col=13, values_only=True)
        )
    ]
    if len(plans) != 12 or not all(v is None or isinstance(v, (float, int)) for v in plans):
        raise ValueError("Проверьте план")
    book.close()
    raw["unlinked"] = list(feed)
    return records, year, plans, raw


def save(db, records, year, plans, raw):
    db.execute(text("SELECT pg_advisory_xact_lock(15672026)"))
    if db.scalar(text("SELECT count(*) FROM installation_snapshots WHERE raw_rows ? 'crm_at'")):
        raise ValueError("Включена синхронизация amoCRM. Импорт из книги отключён.")
    # Do not silently detach accounting changes from a renamed or missing row.
    lost = db.scalar(
        text("""
        SELECT count(*) FROM installation_rows
        WHERE active AND id NOT LIKE 'other:%' AND id NOT LIKE 'manual:%' AND edits <> '{}'::jsonb
          AND NOT (id=ANY(:ids))
    """),
        {"ids": list(records)},
    )
    if lost:
        raise ValueError(f"Исчезли строки с ручными изменениями ({lost}). Нужна сверка.")
    db.execute(
        text("""
        INSERT INTO installation_rows(id,source) VALUES (:id,CAST(:source AS jsonb))
        ON CONFLICT(id) DO UPDATE SET source=excluded.source,active=true,
          version=installation_rows.version+1
        WHERE NOT (installation_rows.source ? 'deleted_at')
          AND (installation_rows.source IS DISTINCT FROM excluded.source
               OR NOT installation_rows.active)
    """),
        [{"id": i, "source": json.dumps(r)} for i, r in records.items()],
    )
    db.execute(
        text("""
        UPDATE installation_rows SET active=false,version=version+1
        WHERE active AND id NOT LIKE 'other:%' AND id NOT LIKE 'manual:%' AND NOT (id=ANY(:ids))
    """),
        {"ids": list(records)},
    )
    db.execute(
        text("""
        INSERT INTO installation_snapshots(year,plans,imported_at,unmatched,raw_rows)
        VALUES (:year,CAST(:plans AS jsonb),now(),:count,CAST(:raw AS jsonb))
        ON CONFLICT(year) DO UPDATE SET plans=excluded.plans,imported_at=now(),
            unmatched=excluded.unmatched,raw_rows=excluded.raw_rows
    """),
        dict(year=year, plans=json.dumps(plans), count=len(raw["unlinked"]), raw=json.dumps(raw)),
    )
    db.commit()


if __name__ == "__main__":
    from app.core.database import SessionLocal

    with Path(sys.argv[1]).open("rb") as file, SessionLocal() as session:
        if session.get_bind().url.host not in ("localhost", "127.0.0.1"):
            raise SystemExit("Local database required")
        snapshot = parse(file)
        save(session, *snapshot)
        print("Projects:", len(snapshot[0]), "Unmatched IDs:", len(snapshot[-1]["unlinked"]))
