"""Settings of the gantt worker and module constants (ADR-0065, design §5).

The backend reads only the constants: it never builds `GanttSettings`, so it
never touches `.env.gantt` and the amo token.
"""

from typing import NamedTuple
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, SecretStr
from pydantic_settings import SettingsConfigDict

from app.gantt.flags import GanttFlags

ZONE = ZoneInfo("America/New_York")

PIPELINE_IDS: frozenset[int] = frozenset({8740498, 8740506, 8740510})
"""«Пермит», «Монтаж», «Завершение сделки» — all stages (owner, 2026-12-14)."""

LEAD_URL_TEMPLATE = "https://screenfactory.amocrm.ru/leads/detail/{lead_id}"

_AMO_DOMAINS = ("amocrm.ru", "amocrm.com")


class GanttConfigError(ValueError):
    """Names the invalid settings. The message never holds their values."""


class GanttFieldIds(BaseModel):
    """amo lead custom field ids (probe 2026-12-14, design §5.1)."""

    model_config = ConfigDict(frozen=True)

    deal_number: int = 530977
    crew: int = 533143
    mount_plan: int = 603389
    mount_fact: int = 603445
    mount_days: int = 782633
    concrete_partner: int = 533517
    concrete_start: int = 770817
    concrete_days: int = 782635
    dop_crew: tuple[int, int, int] = (783311, 783807, 783815)
    dop_date: tuple[int, int, int] = (783313, 783809, 783817)
    dop_days: tuple[int, int, int] = (783315, 783811, 783819)
    dop_comment: tuple[int, int, int] = (783317, 783813, 783821)
    dop_concrete_partner: int = 783345
    dop_concrete_date: int = 783347
    dop_concrete_days: int = 783349
    dop_concrete_comment: int = 783351
    shift_mount_date: tuple[int, int] = (785451, 785459)
    shift_mount_days: tuple[int, int] = (785453, 785461)
    shift_mount_comment: tuple[int, int] = (785455, 785463)
    shift_concrete_date: tuple[int, int] = (785465, 785471)
    shift_concrete_days: tuple[int, int] = (785467, 785473)
    shift_concrete_comment: tuple[int, int] = (785469, 785475)
    materials_status: int = 769259
    mount_status: int = 769263
    concrete_status: int = 769267
    region: int = 531277


SHIFT_KINDS = {"shift_mount": "mount", "shift_concrete": "concrete"}


class ExtraFields(NamedTuple):
    date: int
    days: int
    crew: int | None
    comment: int


def shift_blocks(f: GanttFieldIds, kind: str) -> list[ExtraFields]:
    return [
        ExtraFields(day, days, None, comment)
        for day, days, comment in zip(
            getattr(f, kind + "_date"),
            getattr(f, kind + "_days"),
            getattr(f, kind + "_comment"),
            strict=True,
        )
    ]


def _is_amo_url(url: str) -> bool:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return (
        parts.scheme == "https"
        and parts.username is None
        and any(host == domain or host.endswith(f".{domain}") for domain in _AMO_DOMAINS)
    )


class GanttSettings(GanttFlags):
    """Built only by the worker and its scripts, so the backend never holds the token."""

    model_config = SettingsConfigDict(
        env_file=(".env", ".env.gantt"), env_prefix="GANTT_", extra="ignore"
    )

    sync_enabled: bool = False
    amo_access_token: SecretStr | None = None
    amo_base_url: str | None = None
    pipeline_ids: frozenset[int] = PIPELINE_IDS
    poll_interval_seconds: int = 120
    fields: GanttFieldIds = GanttFieldIds()

    def validate_for_worker(self, *, require_amo: bool | None = None) -> None:
        """Raises listing every invalid setting at once (as MeasurementsSettings)."""
        problems: list[str] = []
        needs_amo = self.sync_enabled if require_amo is None else require_amo
        token = self.amo_access_token
        if needs_amo and (token is None or not token.get_secret_value().strip()):
            problems.append("amo_access_token is required")
        if self.amo_base_url is None:
            if needs_amo:
                problems.append("amo_base_url is required")
        elif not _is_amo_url(self.amo_base_url):
            problems.append("amo_base_url must be https on amocrm.ru or amocrm.com")
        if not self.pipeline_ids:
            problems.append("pipeline_ids must not be empty")
        if self.poll_interval_seconds < 30:
            problems.append("poll_interval_seconds must be at least 30")
        if problems:
            raise GanttConfigError("; ".join(problems))
