"""Internal webhook receiver. Only the CRM reader supplies business data."""

import os
import re
from contextlib import asynccontextmanager
from threading import Event, Thread

from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from app.core.database import SessionLocal

EVENTS = {"add", "update", "status", "delete", "restore", "responsible"}
KEY = re.compile(r"leads\[([a-z_]+)\]\[\d+\]\[id\]")


def lead_ids(body, account):
    meta = body.get("account")
    owner = meta.get("id") if isinstance(meta, dict) else body.get("account[id]")
    if not account or str(owner) != account:
        raise HTTPException(403)
    ids = []
    for key, value in body.items():
        match = KEY.fullmatch(key)
        if match and match[1] in EVENTS:
            ids.append(value)
    leads = body.get("leads")
    if isinstance(leads, dict):
        for event in EVENTS:
            rows = leads.get(event, [])
            if isinstance(rows, dict):
                rows = rows.values()
            elif not isinstance(rows, list):
                raise HTTPException(422)
            ids.extend(row.get("id") for row in rows if isinstance(row, dict))
    if not ids or len(ids) > 1000 or any(not re.fullmatch("[1-9][0-9]{0,17}", str(i)) for i in ids):
        raise HTTPException(422)
    return sorted({int(i) for i in ids})


def enqueue(db, ids):
    db.execute(
        text("""
        INSERT INTO amo_refresh_jobs (lead_id, due_at) VALUES (:id, now()+interval '350 ms')
        ON CONFLICT (lead_id) DO UPDATE SET generation=amo_refresh_jobs.generation+1,
            attempts=0, due_at=least(amo_refresh_jobs.due_at, excluded.due_at)
    """),
        [{"id": i} for i in ids],
    )


@asynccontextmanager
async def lifespan(app):
    from app.amo.refresh import run

    stop = Event()
    worker = Thread(target=run, args=(stop,), daemon=True)
    worker.start()
    app.state.worker = worker
    yield
    stop.set()
    worker.join(timeout=8)


app = FastAPI(lifespan=lifespan, openapi_url=None)


@app.post("/events")
def receive(body: dict):
    ids = lead_ids(body, os.getenv("CRM_ACCOUNT_ID"))
    with SessionLocal.begin() as db:
        enqueue(db, ids)
    return {"queued": len(ids)}


@app.get("/health")
def health():
    if not app.state.worker.is_alive():
        raise HTTPException(503)
    return {"ok": True}
