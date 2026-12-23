"""CLI for the isolated local PM pilot."""

import argparse
import json
import subprocess
import time
from datetime import date
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from .store import DB, add_note, connect, latest, save
from .verdict import Verdict, record

HERE = Path(__file__).resolve().parent
UI = HERE.parents[2] / "frontend" / "dist-pm"


def refresh():
    stop = int(time.time())
    start = stop - 30 * 86400

    def src(name):
        return (HERE / name).read_text(encoding="utf-8")

    # Keep the SSH command constant. Only reader source and timestamps travel to tech.
    program = src("remote.py").split("if __name__")[0]
    program += (
        "\nexecute("
        + ",".join(map(repr, (src("amo_read.py"), src("channels.py"), start, stop)))
        + ")"
    )
    run = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "tech", "python3", "-"],
        input=program.encode(),
        capture_output=True,
        timeout=1200,
    )
    if run.returncode:
        raise RuntimeError("PM import failed. Previous snapshot retained.")
    data = json.loads(run.stdout)
    with connect() as db:
        save(db, start, stop, data)
        view = latest(db)
        print(view["end"], len(view["rows"]), list(view["work"]["team"]))


def export(path):
    with connect() as db:
        data = json.dumps(latest(db, False), ensure_ascii=False).replace("<", r"\u003c")
    js = (UI / "pm.js").read_text(encoding="utf-8").replace("</script", r"<\/script")
    css = (UI / "pm.css").read_text(encoding="utf-8")
    template = (UI / "pm.html").read_text(encoding="utf-8")
    import re

    html = re.sub(
        r'<script[^>]+src="[^"]*pm.js"[^>]*></script>|<link[^>]+href="[^"]*pm.css"[^>]*>',
        "",
        template,
    )
    html = html.replace("</head>", f"<style>{css}</style></head>").replace(
        "</body>",
        f'<script>window.PM_DATA={data}</script><script type="module">{js}</script></body>',
    )
    with path.open("x", encoding="utf-8") as f:
        f.write(html)


class Note(BaseModel):
    snapshot: int
    note: str = Field(min_length=1, max_length=1200)


def create_app(path=DB):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )

    @app.get("/")
    def home():
        return FileResponse(UI / "pm.html")

    @app.get("/pm.js")
    def script():
        return FileResponse(UI / "pm.js", media_type="text/javascript")

    @app.get("/pm.css")
    def style():
        return FileResponse(UI / "pm.css", media_type="text/css")

    @app.get("/api/pm")
    def snapshot(since: date | None = None, until: date | None = None):
        with connect(path) as db:
            try:
                data = latest(db, since=since, until=until)
            except ValueError:
                raise HTTPException(422) from None
            return JSONResponse(data, headers={"Cache-Control": "no-store"})

    @app.post("/api/pm/{task}/notes")
    def add(
        task: int,
        body: Note,
        request: Request,
        since: date | None = None,
        until: date | None = None,
    ):
        if (
            request.headers.get("origin") != str(request.base_url).rstrip("/")
            or request.headers.get("x-pm") != "review"
        ):
            raise HTTPException(403)
        if not body.note.strip():
            raise HTTPException(422)
        with connect(path) as db:
            if not add_note(db, task, body.note.strip()):
                raise HTTPException(409)
            try:
                return latest(db, since=since, until=until)
            except ValueError:
                raise HTTPException(422) from None

    @app.post("/api/pm/verdict")
    def decide(
        body: Verdict, request: Request, since: date | None = None, until: date | None = None
    ):
        if (
            request.headers.get("origin") != str(request.base_url).rstrip("/")
            or request.headers.get("x-pm") != "review"
        ):
            raise HTTPException(403)
        with connect(path) as db:
            try:
                return record(db, body, "Локально", since, until)
            except ValueError:
                raise HTTPException(422) from None

    return app


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["refresh", "serve", "export"])
    p.add_argument("--output", type=Path)
    p.add_argument("--port", type=int, default=8846)
    args = p.parse_args()
    if args.command == "refresh":
        refresh()
    elif args.command == "export":
        if not args.output:
            p.error("Specify --output")
        export(args.output)
    else:
        with connect() as db:
            latest(db)
        uvicorn.run(create_app(), host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
