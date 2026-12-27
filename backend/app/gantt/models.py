"""Tables of the gantt module (ADR-0065, design §7).

Imported unconditionally from `app.models` so that alembic sees these tables.
Must not import `app.models` (same cycle rule as `app.measurements.models`).

amo ids are natural `BigInteger` keys. Our own entities (sections, crews,
works, status groups) use UUID keys so the UI and a future drag-and-drop can
hold a stable id.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

WORK_KINDS = ("mount", "concrete", "dop_mount", "dop_concrete", "shift_mount", "shift_concrete")
CREW_KINDS = ("crew", "plan", "test")
PLAN_FOR = ("mount", "concrete", "dop")
GROUP_ROLES = ("normal", "empty", "other")
SYNC_STATUSES = ("ok", "running", "error", "auth_failed", "aborted", "config_error")
LOG_SOURCES = ("poll", "reference", "reconcile", "backfill")
LOG_RESULTS = ("ok", "error", "auth_failed", "aborted")


def _one_of(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


class GanttDeal(Base):
    __tablename__ = "gantt_deals"

    lead_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    responsible_user_id: Mapped[int | None] = mapped_column(BigInteger)
    deal_number: Mapped[str | None] = mapped_column(String(64))
    name: Mapped[str | None] = mapped_column(Text)
    pipeline_id: Mapped[int | None] = mapped_column(BigInteger)
    status_id: Mapped[int | None] = mapped_column(BigInteger)
    region: Mapped[str | None] = mapped_column(String(255))
    materials_status: Mapped[str | None] = mapped_column(String(255))
    mount_status_enum_id: Mapped[int | None] = mapped_column(BigInteger)
    mount_status_text: Mapped[str | None] = mapped_column(String(255))
    concrete_status_enum_id: Mapped[int | None] = mapped_column(BigInteger)
    concrete_status_text: Mapped[str | None] = mapped_column(String(255))
    payment_amounts: Mapped[dict[str, str] | None] = mapped_column(JSONB)
    payment_statuses: Mapped[dict[str, str] | None] = mapped_column(JSONB)
    payment_notes: Mapped[dict[str, str] | None] = mapped_column(JSONB)
    raw: Mapped[Any | None] = mapped_column(JSONB)
    """Only the gantt fields of `custom_fields_values`, for diagnostics."""
    amo_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class GanttSection(Base):
    __tablename__ = "gantt_sections"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    sort: Mapped[int] = mapped_column(Integer, nullable=False)
    key: Mapped[str | None] = mapped_column(String(20))
    """`mount` / `concrete`: the sections the sync fills; the name is the admin's."""

    __table_args__ = (UniqueConstraint("key", name="uq_gantt_sections_key"),)


class GanttCrew(Base):
    __tablename__ = "gantt_crews"
    __table_args__ = (
        CheckConstraint(_one_of("kind", CREW_KINDS), name="ck_gantt_crews_kind"),
        CheckConstraint(
            f"plan_for IS NULL OR {_one_of('plan_for', PLAN_FOR)}", name="ck_gantt_crews_plan_for"
        ),
        CheckConstraint(
            "(kind = 'plan') = (plan_for IS NOT NULL)", name="ck_gantt_crews_plan_has_plan_for"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    section_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gantt_sections.id", ondelete="SET NULL")
    )
    sort: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    plan_for: Mapped[str | None] = mapped_column(String(10))
    hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    needs_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )

    @property
    def display_kind(self) -> str:
        """Legacy test rows behave like all other crews."""
        return "plan" if self.kind == "plan" else "crew"


class GanttCrewBinding(Base):
    """An amo select value bound to a crew (design §6.4): by enum id, not by text."""

    __tablename__ = "gantt_crew_bindings"

    field_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    enum_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    crew_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gantt_crews.id", ondelete="CASCADE"), nullable=False
    )
    amo_label: Mapped[str] = mapped_column(String(255), nullable=False)
    missing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GanttWork(Base):
    __tablename__ = "gantt_works"
    __table_args__ = (
        CheckConstraint(_one_of("kind", WORK_KINDS), name="ck_gantt_works_kind"),
        UniqueConstraint("lead_id", "kind", "seq", name="uq_gantt_works_lead_kind_seq"),
        Index("ix_gantt_works_start_date", "start_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    lead_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    crew_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gantt_crews.id", ondelete="SET NULL")
    )
    crew_enum_id: Mapped[int | None] = mapped_column(BigInteger)
    start_date: Mapped[date | None] = mapped_column(Date)
    days: Mapped[int | None] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text)
    status_text: Mapped[str | None] = mapped_column(String(255))
    flags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class GanttStatusGroup(Base):
    __tablename__ = "gantt_status_groups"
    __table_args__ = (CheckConstraint(_one_of("role", GROUP_ROLES), name="ck_gantt_groups_role"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    bg: Mapped[str] = mapped_column(String(7), nullable=False)
    fg: Mapped[str] = mapped_column(String(7), nullable=False)
    sort: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(10), nullable=False)
    hide_on_gantt: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    show_in_legend: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )


class GanttStatusGroupMember(Base):
    __tablename__ = "gantt_status_group_members"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gantt_status_groups.id", ondelete="CASCADE"), nullable=False
    )
    status_norm: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    status_label: Mapped[str] = mapped_column(String(255), nullable=False)


class GanttStatusValue(Base):
    """Values of the amo status select fields, for «new statuses» hints."""

    __tablename__ = "gantt_status_values"

    field_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    enum_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    sort: Mapped[int | None] = mapped_column(Integer)
    missing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GanttSettingsRow(Base):
    """The single row of UI-editable general settings."""

    __tablename__ = "gantt_settings"
    __table_args__ = (CheckConstraint("id = 1", name="ck_gantt_settings_single_row"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    show_overlaps: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    no_concrete_values: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    days_off: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    track_from: Mapped[date] = mapped_column(
        Date, nullable=False, server_default=text("'2026-10-01'")
    )
    """First day of tracking: works that end earlier are left out (owner, 2026-12-15)."""


class GanttSyncState(Base):
    __tablename__ = "gantt_sync_state"
    __table_args__ = (
        CheckConstraint(
            _one_of("last_status", SYNC_STATUSES), name="ck_gantt_sync_state_last_status"
        ),
    )

    stream: Mapped[str] = mapped_column(String(64), primary_key=True)
    watermark_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[str | None] = mapped_column(String(20))
    last_http_status: Mapped[int | None] = mapped_column(Integer)
    consecutive_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    counters: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


class GanttSyncLog(Base):
    __tablename__ = "gantt_sync_log"
    __table_args__ = (
        CheckConstraint(_one_of("source", LOG_SOURCES), name="ck_gantt_sync_log_source"),
        CheckConstraint(_one_of("result", LOG_RESULTS), name="ck_gantt_sync_log_result"),
        Index("ix_gantt_sync_log_started_at", "started_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    result: Mapped[str] = mapped_column(String(20), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    leads_seen: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    works_changed: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    error_class: Mapped[str | None] = mapped_column(String(100))


class GanttHistory(Base):
    __tablename__ = "gantt_history"
    __table_args__ = (
        Index("ix_gantt_history_at", "at"),
        Index("ix_gantt_history_lead", "lead_id", "at"),
    )
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lead_id: Mapped[int | None] = mapped_column(BigInteger)
    number: Mapped[str | None] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    changes: Mapped[list] = mapped_column(JSONB)
    reflection: Mapped[str | None] = mapped_column(Text)


class GanttHistoryCursor(Base):
    __tablename__ = "gantt_history_cursor"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
