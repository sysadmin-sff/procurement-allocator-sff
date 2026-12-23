from datetime import date
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .report import day
from .store import latest


class Verdict(BaseModel):
    kind: Literal["deal", "response", "risk", "move"]
    ref: str = Field(min_length=1, max_length=8000)
    action: Literal["accept", "reject", "undo"]
    proof: str = Field(min_length=1, max_length=1200)
    pm: Literal["Jackie", "Robert"] | None = None
    due: date | None = None
    previous: int = 0


def record(db, body, author, since, until):
    db.execute("BEGIN IMMEDIATE")
    view = latest(db, since=since, until=until)
    ref = body.ref.strip()
    proof = body.proof.strip()
    if not proof or not ref:
        raise HTTPException(422)
    if body.kind == "move":
        row = next((x for x in view["rows"].values() if x["moveKey"] == ref), None)
        if not row:
            raise HTTPException(409)
        pm = row["dayInfo"]["pm"] or row["lastInfo"]["pm"] or row["firstInfo"]["pm"]
        due = day(row["dayInfo"]["due"]).isoformat()
    else:
        if not body.pm or not body.due or len(ref) > 100:
            raise HTTPException(422)
        pm, due = body.pm, body.due.isoformat()
        ref = ref.casefold()
        if db.execute(
            "SELECT 1 FROM pm_verdict WHERE ref=? AND kind NOT IN ('move',?) AND action!='undo'",
            (ref, body.kind),
        ).fetchone():
            raise HTTPException(409, "Обязательство уже относится к другой категории")
        if not view["period"]["since"] <= due <= view["period"]["until"]:
            raise HTTPException(422)
    old = db.execute(
        "SELECT seq,action FROM pm_verdict WHERE kind=? AND ref=? ORDER BY seq DESC LIMIT 1",
        (body.kind, ref),
    ).fetchone()
    if (old[0] if old else 0) != body.previous or (
        body.action == "undo" and (not old or old[1] == "undo")
    ):
        raise HTTPException(409, "Решение изменилось или случай уже зарегистрирован")
    db.execute(
        "INSERT INTO pm_verdict(kind,ref,pm,due,action,proof,author) VALUES(?,?,?,?,?,?,?)",
        (body.kind, ref, pm, due, body.action, proof, author),
    )
    return latest(db, since=since, until=until)
