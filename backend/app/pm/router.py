"""«Контроль PM» inside the main app (ADR-0091). Access by role: ADR-0107."""

from datetime import date

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.auth.dependencies import require_module
from app.models import User

from . import analysis_runs, observer, store
from .verdict import Verdict, record

router = APIRouter(prefix="/pm", tags=["pm"])
NO_STORE = {"Cache-Control": "no-store"}


def require_owner(user: User = Depends(require_module("pm"))) -> User:
    if user.effective_role != "superadmin":
        raise HTTPException(403, "Insufficient permissions")
    return user


class NoteIn(BaseModel):
    snapshot: int
    note: str = Field(min_length=1, max_length=1200)


def view(db, since, until):
    try:
        return JSONResponse(store.latest(db, since=since, until=until), headers=NO_STORE)
    except ValueError:
        raise HTTPException(422, "Период вне среза") from None
    except LookupError:
        raise HTTPException(503, "Первая синхронизация ещё не завершена") from None


@router.get("")
def snapshot(
    _: User = Depends(require_module("pm")), since: date | None = None, until: date | None = None
):
    with store.connect(store.DB) as db:
        return view(db, since, until)


@router.get("/observer")
def observations(on: date | None = None, _: User = Depends(require_owner)):
    with store.connect(store.DB) as db:
        try:
            return JSONResponse(observer.view(db, on), headers=NO_STORE)
        except LookupError:
            raise HTTPException(404, "Нет проверки за эту дату") from None


class RunIn(BaseModel):
    latest: int = Field(ge=0)


@router.get("/analysis")
def analysis(run: int | None = None, _: User = Depends(require_owner)):
    with store.connect(store.DB) as db:
        try:
            return JSONResponse(analysis_runs.view(db, run), headers=NO_STORE)
        except LookupError:
            raise HTTPException(404, "Запуск не найден") from None


@router.post("/analysis")
def launch(body: RunIn, background: BackgroundTasks, _: User = Depends(require_owner)):
    with store.connect(store.DB) as db:
        run = analysis_runs.start(db, body.latest)
    if run is None:
        raise HTTPException(409, "Анализ уже запущен. Обновите список.")
    background.add_task(analysis_runs.process, run)
    return JSONResponse({"id": run}, status_code=202, headers=NO_STORE)


@router.post("/tasks/{task}/notes")
def add_note(
    task: int,
    body: NoteIn,
    user: User = Depends(require_module("pm")),
    since: date | None = None,
    until: date | None = None,
):
    note = body.note.strip()
    if not note:
        raise HTTPException(422)
    with store.connect(store.DB) as db:
        if not store.add_note(db, task, note, user.name or user.email):
            raise HTTPException(409, "Задачи нет в текущем срезе")
        return view(db, since, until)


@router.post("/verdict")
def decide(
    body: Verdict,
    user: User = Depends(require_module("pm")),
    since: date | None = None,
    until: date | None = None,
):
    with store.connect(store.DB) as db:
        try:
            return JSONResponse(
                record(db, body, user.name or user.email, since, until), headers=NO_STORE
            )
        except LookupError:
            raise HTTPException(503) from None
        except ValueError:
            raise HTTPException(422) from None
