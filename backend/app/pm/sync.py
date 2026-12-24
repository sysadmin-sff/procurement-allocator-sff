"""Server-side PM sync (ADR-0091). Same readers as the pilot, run in-process."""

import logging
import os
import time

from pydantic import SecretStr

from app.amo.client import AmoClient

from . import amo_read, channels
from .store import DB, connect, mark, save

log = logging.getLogger("app.pm.sync")
WINDOW = 30 * 86400


def crm_client():
    return AmoClient(
        os.environ["MEASUREMENTS_AMO_BASE_URL"],
        SecretStr(os.environ["MEASUREMENTS_AMO_ACCESS_TOKEN"]),
    )


def collect(start, stop):
    client = crm_client()
    try:
        crm = amo_read.collect(client, start, stop)
    finally:
        client.close()
    users = crm.pop("users")
    crm["channels"] = channels.collect(start, stop, users)
    return crm


def sync_once(now=None, path=DB, fetch=collect):
    """A failure keeps the previous snapshot and is only flagged, never zero-filled."""
    stop = int(now or time.time())
    start = stop - WINDOW
    try:
        data = fetch(start, stop)
        with connect(path) as db:
            save(db, start, stop, data)
            mark(db, True, stop)
    except Exception as error:
        # Type only: messages from HTTP clients may carry URLs.
        log.error("PM sync failed: %s", type(error).__name__)
        with connect(path) as db:
            mark(db, False, stop)
        return False
    log.info("PM sync ok: %s tasks", len(data["rows"]))
    return True
