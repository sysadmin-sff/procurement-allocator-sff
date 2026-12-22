"""Role-protected Gantt writer. Served only via the shared Unix socket."""

import os

from fastapi import FastAPI, HTTPException

from app.gantt.comments import router as comments_router
from app.gantt.config import _is_amo_url
from app.gantt.moves import move_work, writer_ready

app = FastAPI(openapi_url=None)
app.include_router(comments_router)
app.add_api_route("/move/{work_id}", move_work, methods=["POST"])


@app.get("/health")
def health():
    if (
        os.getenv("GANTT_OWNER_MOVES") != "writer"
        or not os.getenv("MEASUREMENTS_AMO_ACCESS_TOKEN")
        or not _is_amo_url(os.getenv("MEASUREMENTS_AMO_BASE_URL", ""))
    ):
        raise HTTPException(503)
    return {"ok": True}


if __name__ == "__main__":
    raise SystemExit(0 if writer_ready() else 1)
