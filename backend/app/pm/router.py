"""«Контроль PM» inside the main app (ADR-0091). Owner-only via require_module("pm")."""

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.auth.dependencies import require_module
from app.models import User

from . import store

router = APIRouter(prefix="/pm", tags=["pm"])
NO_STORE = {"Cache-Control": "no-store"}


class NoteIn(BaseModel):
    snapshot: int
    note: str = Field(min_length=1, max_length=1200)


def view(db):
    try:
        return JSONResponse(store.latest(db), headers=NO_STORE)
    except LookupError:
        raise HTTPException(503, "Первая синхронизация ещё не завершена") from None


@router.get("")
def snapshot(_: User = Depends(require_module("pm"))):
    with store.connect(store.DB) as db:
        return view(db)


@router.post("/tasks/{task}/notes")
def add_note(task: int, body: NoteIn, user: User = Depends(require_module("pm"))):
    note = body.note.strip()
    if not note:
        raise HTTPException(422)
    with store.connect(store.DB) as db:
        if not store.add_note(db, task, note, user.name or user.email):
            raise HTTPException(409, "Задачи нет в текущем срезе")
        return view(db)
