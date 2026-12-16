import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user, require_module, require_role
from app.core.database import get_db
from app.gantt.config import LEAD_URL_TEMPLATE
from app.installation.export import export_all
from app.installation.months import ZONE, ensure_months
from app.installation.report import (
    MANUAL,
    MONEY,
    TYPES,
    accounting_controls,
    crm_candidates,
    order_review,
    project,
    report,
    review_rows,
)
from app.installation.review import annotate, classify, number, registry, related_index
from app.installation.snapshot import SOURCE
from app.models import User

router = APIRouter(prefix="/installation", dependencies=[Depends(require_module("installation"))])


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(gt=0)
    changes: dict[str, str | None]


OTHER_FIELDS = (set(SOURCE) - {"A"}) | set(MANUAL)
NUMERIC_FIELDS = set(MONEY) | set("G L M O Q R S T".split())


def validate(changes, other, manual=False):
    allowed = OTHER_FIELDS if other or manual else set(MANUAL)
    if not changes or set(changes) - allowed:
        raise HTTPException(422, "Недоступное поле")
    values = {}
    for k, v in changes.items():
        v = v.strip() if v else None
        if not v and k == "C" and manual:
            raise HTTPException(422, "Укажите название работы")
        if not v and k in ("C", "E") and not manual:
            raise HTTPException(422, "Название и дата окончания обязательны")
        if not v:
            values[k] = None
        elif k in ("D", "E"):
            try:
                parsed = date.fromisoformat(v)
                if manual and not 2000 <= parsed.year <= 2100:
                    raise HTTPException(422, "Укажите год от 2000 до 2100")
                values[k] = parsed.isoformat()
            except ValueError:
                raise HTTPException(422, "Укажите корректную дату") from None
        elif k in NUMERIC_FIELDS:
            try:
                expression = v.removeprefix("=").replace(" ", "").replace(",", ".")
                if len(expression) > 500 or not re.fullmatch(
                    r"[+-]?\d{1,9}(?:\.\d{1,2})?(?:[+-]\d{1,9}(?:\.\d{1,2})?)*", expression
                ):
                    raise InvalidOperation
                n = sum(
                    (Decimal(part) for part in re.findall(r"[+-]?\d+(?:\.\d+)?", expression)),
                    Decimal(0),
                )
                if (
                    not n.is_finite()
                    or abs(n) > Decimal("999999999.99")
                    or n.as_tuple().exponent < -2
                ):
                    raise InvalidOperation
            except InvalidOperation:
                raise HTTPException(422, "Укажите сумму с точностью до цента") from None
            values[k] = float(n)
        elif (k == "F" and v not in TYPES) or len(v) > 2000:
            raise HTTPException(422, "Проверьте тип и длину заметки")
        else:
            values[k] = v
    return values


class ManualWork(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    end: str | None = None


@router.post("/projects/manual", status_code=201)
def create_manual(body: ManualWork, db: Session = Depends(get_db)):
    source = validate({"C": body.name, "E": body.end, "F": "Доп. работы"}, False, True)
    key = f"manual:{uuid4()}"
    db.execute(
        text("INSERT INTO installation_rows(id,source) VALUES (:id,CAST(:source AS jsonb))"),
        {"id": key, "source": json.dumps(source)},
    )
    db.commit()
    return {"id": key, "version": 1}


@router.patch("/projects/{key}")
def edit(key: str, body: Edit, db: Session = Depends(get_db)):
    other = key.startswith("other:")
    manual = key.startswith("manual:")
    values = validate(body.changes, other, manual)
    if key.endswith("_motorized") and "F" in values:
        raise HTTPException(422, "Тип Motorized определяется сделкой в amoCRM")
    if not other and not manual and set(values).intersection(MONEY):
        row = db.scalar(
            text("""
                SELECT jsonb_build_object('source', source, 'edits', edits)
                FROM installation_rows WHERE active AND id=:id AND version=:v
            """),
            {"id": key, "v": body.version},
        )
        if row and any(
            not accounting_controls(row["source"], row["edits"], k)
            for k in set(values).intersection(crm_candidates(row["source"]))
        ):
            raise HTTPException(422, "Сумма заполняется из amoCRM. Исправьте её в сделке.")
    if other and "E" in values and values["E"][:7] != key.removeprefix("other:"):
        raise HTTPException(422, "Дата окончания должна быть в месяце этой строки")
    result = db.execute(
        text("""
        UPDATE installation_rows SET
          source=CASE WHEN :manual THEN source || CAST(:changes AS jsonb) ELSE source END,
          edits=CASE WHEN :manual THEN edits ELSE edits || CAST(:changes AS jsonb) END,
          version=version+1
        WHERE active AND id=:id AND version=:v RETURNING version
    """),
        dict(id=key, v=body.version, changes=json.dumps(values), manual=manual),
    ).scalar()
    if result is None:
        raise HTTPException(409, "Данные изменились. Обновите страницу")
    db.commit()
    return {"version": result}


class Include(BaseModel):
    version: int = Field(gt=0)


@router.post("/projects/{key}/include")
def include(key: str, body: Include, db: Session = Depends(get_db)):
    db.execute(text("SELECT pg_advisory_xact_lock(15672026)"))
    row = db.execute(
        text("""
        SELECT source FROM installation_rows WHERE active AND id=:id AND version=:v
        AND source->>'pending'='true' AND NOT (source ? 'motor_disabled') FOR UPDATE
    """),
        dict(id=key, v=body.version),
    ).scalar()
    if not row:
        raise HTTPException(409, "Запись изменилась. Обновите страницу")
    if row.get("unavailable") or not row.get("E") or "без номера" in row["C"]:
        raise HTTPException(422, "Сначала проверьте номер и дату окончания в amoCRM")
    routes = (
        db.scalar(
            text(
                "SELECT raw_rows->'crm_routes' FROM installation_snapshots "
                "ORDER BY imported_at DESC LIMIT 1"
            )
        )
        or {}
    )
    annotate(row, routes)
    if row.get("lost"):
        raise HTTPException(422, "Сделка закрыта без реализации")
    names = db.scalars(
        text("""
        SELECT source->>'C' FROM installation_rows WHERE active
        AND id NOT LIKE 'manual:%' AND id NOT LIKE 'other:%'
        AND coalesce(source->>'pending','false') != 'true'
        AND NOT (source ? 'motor_disabled')
    """)
    )
    if any(number({"C": name}) == number(row) for name in names):
        raise HTTPException(409, "Такой номер уже есть в реестре. Сначала сверьте проекты")
    db.execute(
        text("""
        UPDATE installation_rows SET source=source-'pending',version=version+1 WHERE id=:id
    """),
        dict(id=key),
    )
    db.commit()
    return {"included": True}


class TrashAction(BaseModel):
    version: int = Field(gt=0, strict=True)
    confirmed: bool = Field(strict=True)


@router.post("/projects/{key}/{action}", dependencies=[Depends(require_role("superadmin"))])
def change_trash(
    key: str, action: Literal["trash", "restore"], body: TrashAction, db: Session = Depends(get_db)
):
    if not body.confirmed or not key.startswith(("id:", "legacy:", "manual:")):
        raise HTTPException(422, "Подтвердите действие для строки проекта")
    db.execute(text("SELECT pg_advisory_xact_lock(15672026)"))
    restore = action == "restore"
    version = db.scalar(
        text("""
        UPDATE installation_rows SET active=:restore, version=version+1,
          source=CASE WHEN :restore THEN source-'deleted_at'
                  ELSE source || jsonb_build_object('deleted_at', now()) END
        WHERE id=:id AND version=:v AND active <> :restore
          AND (source ? 'deleted_at') = :restore
          AND (:restore OR NOT (source ? 'motor_disabled'))
        RETURNING version
    """),
        dict(id=key, v=body.version, restore=restore),
    )
    if version is None:
        raise HTTPException(409, "Строка изменилась. Обновите список и проверьте её ещё раз.")
    db.execute(
        text("""
        UPDATE installation_snapshots SET raw_rows=raw_rows
        WHERE year=(SELECT year FROM installation_snapshots ORDER BY imported_at DESC LIMIT 1)
    """)
    )
    db.commit()
    return {"version": version}


def attach_link(row, links):
    if row.get("other") or row.get("manual") or row.get("unavailable"):
        return
    key = str(row.get("A") or links.get(row["id"], ""))
    match = re.fullmatch(r"([1-9][0-9]*)(?:_beton|_motorized)?", key)
    if match:
        row["deal_url"] = LEAD_URL_TEMPLATE.format(lead_id=match[1])


@router.get("/revision")
def revision(db: Session = Depends(get_db)):
    version = db.scalar(
        text("SELECT xmin::text FROM installation_snapshots ORDER BY imported_at DESC LIMIT 1")
    )
    return {"revision": version}


@router.get("/report")
def get_report(
    year: int | None = Query(None, ge=2000, le=2100),
    db: Session = Depends(get_db),
    include_history: bool = False,
    user: User = Depends(get_current_user),
):
    now = datetime.now(ZONE)
    year = year or now.year
    ensure_months(db, now.date())
    rows = (
        db.execute(
            text("""SELECT id,source,edits,version FROM installation_rows WHERE active
        AND NOT (source ? 'motor_disabled')
        AND (:history OR source->>'pending'='true' OR
             NULLIF(source->>'E','') IS NULL OR left(source->>'E',4)=:year) ORDER BY id"""),
            {"year": str(year), "history": include_history},
        )
        .mappings()
        .all()
    )
    years = db.scalars(
        text("""SELECT DISTINCT left(COALESCE(NULLIF(source->>'E',''),source->>'D'),4)::int
        FROM installation_rows WHERE active
        AND NOT (source ? 'motor_disabled')
        AND COALESCE(NULLIF(source->>'E',''),source->>'D') ~ '^[0-9]{4}-'""")
    ).all()
    snapshot = (
        db.execute(
            text("""
        SELECT imported_at,unmatched,raw_rows FROM installation_snapshots
        ORDER BY imported_at DESC LIMIT 1
    """)
        )
        .mappings()
        .first()
    )
    plans = db.scalar(
        text("SELECT plans FROM installation_snapshots WHERE year=:year"), {"year": year}
    )
    raw = (snapshot["raw_rows"] or {}) if snapshot else {}
    crm_at = datetime.fromisoformat(raw["crm_at"]) if raw.get("crm_at") else None
    updated = crm_at or (snapshot["imported_at"] if snapshot else None)
    comparisons = {}
    repeated = {}
    routes = raw.get("crm_routes", {})
    if crm_at:
        review = order_review([project(r) for r in rows if r["source"].get("pending")])
        rows = [r for r in rows if not r["source"].get("pending")]
        candidates = (
            rows
            if include_history
            else db.execute(
                text("""
            SELECT id,source,edits,version FROM installation_rows WHERE active
            AND coalesce(source->>'pending','false') != 'true'
            AND NOT (source ? 'motor_disabled')
        """)
            ).mappings()
        )
        existing = registry(candidates)
        for label, group in existing.items():
            if len(group) > 1:
                for entry in group:
                    others = [m for m in group if m["id"] != entry["id"]]
                    classify(entry, {label: others})
                    repeated[entry["id"]] = (label, entry["reason"])
        related = related_index(existing)
        for item in review:
            annotate(item, routes)
            matches = classify(item, existing, related)
            if matches:
                comparisons[item["id"]] = matches
    else:
        review = review_rows(raw)
    review_years = {
        int(value[:4])
        for row in review
        if isinstance(value := row.get("E") or row.get("D"), str) and re.match(r"^[0-9]{4}-", value)
    }
    history = []
    if include_history:
        current = []
        for record in rows:
            end = record["source"].get("E")
            if end and end[:4] != str(year):
                history.append(project(record))
            else:
                current.append(record)
        rows = current
    trash = []
    can_manage = getattr(user, "effective_role", None) == "superadmin"
    if include_history and can_manage:
        trash = [
            project(row)
            for row in db.execute(
                text("""
            SELECT id,source,edits,version FROM installation_rows
            WHERE NOT active AND source ? 'deleted_at'
            ORDER BY source->>'deleted_at' DESC, id
        """)
            ).mappings()
        ]
    imported = {str(item["A"]) for item in raw.get("feed", []) if item.get("A") is not None}
    result = report(rows, year, plans or [None] * 12)
    for group in [review, history, result["undated"], *(m["rows"] for m in result["months"])]:
        for row in group:
            if crm_at and row["id"].startswith("id:"):
                row["origin_queue"] = "import" if row["id"][3:] in imported else "crm"
            if row["id"] in repeated:
                row["repeat_key"], row["repeat_kind"] = repeated[row["id"]]
            annotate(row, routes)
            attach_link(row, raw.get("legacy_links", {}))
    return dict(
        history=order_review(history),
        trash=trash,
        can_manage=can_manage,
        comparisons=comparisons,
        review=review,
        year=year,
        years=sorted({year, now.year, *years, *review_years}, reverse=True),
        month=now.month,
        updated=updated,
        crm=bool(crm_at),
        stale=not updated
        or now - updated > (timedelta(minutes=15) if crm_at else timedelta(days=1)),
        unmatched=len(review),
        **result,
    )


@router.get("/export.xlsx")
def export_xlsx(db: Session = Depends(get_db), include_concrete: bool = False):
    ensure_months(db, datetime.now(ZONE).date())
    return Response(
        export_all(db, include_concrete),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="installation-all-years.xlsx"',
            "Cache-Control": "private, no-store",
        },
    )
