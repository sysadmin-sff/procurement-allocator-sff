"""Backfill of the gantt tables. Dry-run by default.

    python -m app.gantt.scripts.backfill [--apply]

Reads the crew/status reference and every lead of the gantt pipelines. Holds
the worker's advisory lock, so the two never run together. Prints counters
only, never client data or the token.
"""

import argparse
import sys
from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from app.amo.client import AmoClient, AmoError
from app.gantt.config import GanttConfigError, GanttSettings
from app.gantt.sync import SyncContext, run_backfill
from app.gantt.worker import (
    CONFIG_ERROR_EXIT,
    LOCK_BUSY_EXIT,
    LOCK_BUSY_MESSAGE,
    acquire_lock,
    make_engine,
    release_lock,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def main(
    argv: list[str] | None = None,
    *,
    settings: GanttSettings | None = None,
    engine: Engine | None = None,
    client: AmoClient | None = None,
    now: Callable[[], datetime] = _utcnow,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write (default: dry-run)")
    args = parser.parse_args(argv)

    owns_client = client is None
    owns_engine = engine is None
    if settings is None:
        settings = GanttSettings()
    if client is None:
        try:
            settings.validate_for_worker(require_amo=True)
        except GanttConfigError as exc:
            print(f"invalid gantt settings: {exc}", file=sys.stderr)
            return CONFIG_ERROR_EXIT
        client = AmoClient(settings.amo_base_url, settings.amo_access_token)
    if engine is None:
        from app.core.config import settings as core_settings  # noqa: PLC0415

        engine = make_engine(core_settings.database_url)

    lock = acquire_lock(engine)
    if lock is None:
        print(LOCK_BUSY_MESSAGE, file=sys.stderr)
        return LOCK_BUSY_EXIT
    try:
        with sessionmaker(bind=engine, autoflush=False)() as session:
            ctx = SyncContext(db=session, client=client, settings=settings, now=now)
            counters = run_backfill(ctx, apply=args.apply)
        print(f"mode: {'apply' if args.apply else 'dry-run'}")
        for name in sorted(counters):
            print(f"{name}: {counters[name]}")
        print("APPLIED" if args.apply else "DRY-RUN: nothing written, re-run with --apply")
        return 0
    except AmoError as exc:
        print(f"backfill stopped: {type(exc).__name__}", file=sys.stderr)
        if exc.status_code is not None:
            print(f"http_status: {exc.status_code}", file=sys.stderr)
        print("Safe to re-run: every write is an idempotent upsert.", file=sys.stderr)
        return 1
    finally:
        release_lock(lock)
        if owns_client:
            client.close()
        if owns_engine:
            engine.dispose()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
