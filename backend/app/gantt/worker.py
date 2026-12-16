"""The gantt worker: python -m app.gantt.worker (ADR-0065, as ADR-0051 §1, §4).

One instance at a time (Postgres advisory lock, shared with the backfill).
SIGTERM rolls back the open transaction, releases the lock and exits 0. An
invalid configuration never stops the process: it reports `config_error`,
keeps the heartbeat and re-reads the settings hourly.
"""

import logging
import signal
import sys
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from datetime import time as day_time

from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session, sessionmaker

from app.amo.client import AmoAuthError, AmoClient
from app.gantt.config import ZONE, GanttConfigError, GanttSettings
from app.gantt.models import GanttSyncState
from app.gantt.sync import (
    SyncContext,
    prune_log,
    run_poll_cycle,
    run_reconcile,
    run_reference_cycle,
)
from app.measurements.schedule import reconcile_due, reference_due

logger = logging.getLogger("app.gantt.worker")

LOCK_KEY = 510065  # ADR-0065
LOCK_BUSY_EXIT = 3
CONFIG_ERROR_EXIT = 2
AUTH_RECHECK = timedelta(hours=1)
CONFIG_RECHECK = timedelta(hours=1)
RECONCILE_AT = day_time(3, 45)
DEFAULT_POLL_SECONDS = 120
LOCK_BUSY_MESSAGE = "another gantt worker or backfill holds the advisory lock; exiting"
STOP_SIGNALS = (signal.SIGTERM, signal.SIGINT)


class StopRequested(BaseException):
    """Raised from the SIGTERM handler. Not an Exception, so stream handlers let it pass."""


def make_engine(url: str) -> Engine:
    return create_engine(
        url,
        pool_size=2,
        max_overflow=0,
        pool_pre_ping=True,
        connect_args={"options": "-c statement_timeout=60000 -c lock_timeout=5000"},
    )


def acquire_lock(engine: Engine) -> Connection | None:
    connection = engine.connect()
    acquired = connection.execute(
        text("select pg_try_advisory_lock(:key)"), {"key": LOCK_KEY}
    ).scalar()
    connection.commit()
    if not acquired:
        connection.close()
        return None
    return connection


def release_lock(connection: Connection | None) -> None:
    if connection is None:
        return
    try:
        connection.execute(text("select pg_advisory_unlock(:key)"), {"key": LOCK_KEY})
        connection.commit()
    except Exception:  # noqa: BLE001 - the invalidate below ends the session anyway
        logger.warning("advisory unlock failed; closing the connection instead")
    finally:
        connection.invalidate()
        connection.close()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def describe_config_error(exc: Exception) -> str:
    """Names the invalid settings only. pydantic's own message would echo the values."""
    if isinstance(exc, ValidationError):
        fields = sorted({".".join(str(part) for part in error["loc"]) for error in exc.errors()})
        return "cannot parse: " + ", ".join(fields)
    return str(exc)


class Worker:
    def __init__(
        self,
        engine: Engine,
        *,
        load_settings: Callable[[], GanttSettings],
        make_client: Callable[[GanttSettings], AmoClient],
        now: Callable[[], datetime] = _utcnow,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._engine = engine
        self._load_settings = load_settings
        self._make_client = make_client
        self._now = now
        self._sleep = sleep
        self._sessions = sessionmaker(bind=engine, autoflush=False)
        self._settings: GanttSettings | None = None
        self._client: AmoClient | None = None
        self._config_checked_at: datetime | None = None
        self._auth_blocked_until: datetime | None = None

    def run(self) -> int:
        lock = acquire_lock(self._engine)
        if lock is None:
            logger.error(LOCK_BUSY_MESSAGE)
            return LOCK_BUSY_EXIT
        previous = self._install_stop_handler()
        session = self._sessions()
        try:
            while True:
                self.tick(session)
                self._sleep(self._poll_seconds())
        except StopRequested:
            logger.info("gantt worker stopping on a stop signal")
            return 0
        finally:
            try:
                session.rollback()
            finally:
                session.close()
                release_lock(lock)
                self._restore_stop_handler(previous)

    def tick(self, session: Session) -> None:
        now = self._now()
        settings = self._ensure_settings(now)
        if settings is None:
            self._heartbeat(session, "config_error")
            return
        if not settings.sync_enabled:
            self._heartbeat(session, "ok")
            return
        if self._auth_blocked_until is not None and now < self._auth_blocked_until:
            self._heartbeat(session, "auth_failed")
            return

        self._heartbeat(session, "running")
        ctx = SyncContext(
            db=session,
            client=self._client,
            settings=settings,
            now=self._now,
            heartbeat=lambda: self._heartbeat(session, "running"),
        )
        try:
            if reference_due(self._last_attempt(session, "reference"), now):
                run_reference_cycle(ctx)
            run_poll_cycle(ctx)
            if reconcile_due(self._last_attempt(session, "reconcile"), now, ZONE, RECONCILE_AT):
                run_reconcile(ctx)
                prune_log(session, now)
        except AmoAuthError:
            self._auth_blocked_until = now + AUTH_RECHECK
            logger.error("amo rejected the token; polling paused until the next check")
            self._heartbeat(session, "auth_failed")
            return
        self._auth_blocked_until = None
        self._heartbeat(session, "ok")

    def _ensure_settings(self, now: datetime) -> GanttSettings | None:
        if self._settings is not None:
            return self._settings
        if self._config_checked_at is not None and now - self._config_checked_at < CONFIG_RECHECK:
            return None
        self._config_checked_at = now
        try:
            settings = self._load_settings()
            settings.validate_for_worker()
        except (ValidationError, GanttConfigError) as exc:
            logger.error(
                "invalid gantt settings, rechecking hourly: %s", describe_config_error(exc)
            )
            return None
        self._settings = settings
        if settings.sync_enabled:
            self._client = self._make_client(settings)
        return settings

    def _poll_seconds(self) -> float:
        return self._settings.poll_interval_seconds if self._settings else DEFAULT_POLL_SECONDS

    def _heartbeat(self, session: Session, status: str) -> None:
        state = session.get(GanttSyncState, "worker")
        if state is None:
            state = GanttSyncState(stream="worker", consecutive_failures=0, counters={})
            session.add(state)
        state.heartbeat_at = self._now()
        state.last_status = status
        session.commit()

    @staticmethod
    def _last_attempt(session: Session, stream: str) -> datetime | None:
        state = session.get(GanttSyncState, stream)
        return state.last_attempt_at if state else None

    @staticmethod
    def _install_stop_handler() -> dict:
        if threading.current_thread() is not threading.main_thread():
            return {}

        def stop(_signum, _frame):
            raise StopRequested

        return {signum: signal.signal(signum, stop) for signum in STOP_SIGNALS}

    @staticmethod
    def _restore_stop_handler(previous: dict) -> None:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    from app.core.config import settings as core_settings  # noqa: PLC0415

    engine = make_engine(core_settings.database_url)
    clients: list[AmoClient] = []

    def make_client(settings: GanttSettings) -> AmoClient:
        client = AmoClient(settings.amo_base_url, settings.amo_access_token)
        clients.append(client)
        return client

    try:
        return Worker(engine, load_settings=GanttSettings, make_client=make_client).run()
    finally:
        for client in clients:
            client.close()
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
