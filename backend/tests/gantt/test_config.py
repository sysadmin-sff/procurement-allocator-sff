"""Settings of the gantt module (ADR-0065, design §5)."""

import pytest
from pydantic import SecretStr

from app.gantt.config import (
    LEAD_URL_TEMPLATE,
    PIPELINE_IDS,
    GanttConfigError,
    GanttFieldIds,
    GanttSettings,
)
from app.gantt.flags import GanttFlags


def test_flags_off_by_default(monkeypatch):
    monkeypatch.delenv("GANTT_ENABLED", raising=False)
    assert GanttFlags(_env_file=None).enabled is False
    settings = GanttSettings(_env_file=None)
    assert settings.sync_enabled is False


def test_defaults_match_probe():
    fields = GanttFieldIds()
    assert fields.deal_number == 530977
    assert fields.crew == 533143
    assert (fields.mount_plan, fields.mount_fact, fields.mount_days) == (603389, 603445, 782633)
    assert (fields.concrete_partner, fields.concrete_start, fields.concrete_days) == (
        533517,
        770817,
        782635,
    )
    assert fields.dop_crew == (783311, 783807, 783815)
    assert fields.dop_date == (783313, 783809, 783817)
    assert fields.dop_days == (783315, 783811, 783819)
    assert fields.dop_comment == (783317, 783813, 783821)
    assert (
        fields.dop_concrete_partner,
        fields.dop_concrete_date,
        fields.dop_concrete_days,
        fields.dop_concrete_comment,
    ) == (783345, 783347, 783349, 783351)
    assert (fields.materials_status, fields.mount_status, fields.concrete_status) == (
        769259,
        769263,
        769267,
    )
    assert fields.region == 531277
    assert PIPELINE_IDS == frozenset({8740498, 8740506, 8740510})
    assert LEAD_URL_TEMPLATE.format(lead_id=5) == "https://screenfactory.amocrm.ru/leads/detail/5"
    settings = GanttSettings(_env_file=None)
    assert settings.pipeline_ids == PIPELINE_IDS
    assert settings.poll_interval_seconds == 120


def test_validate_requires_token_when_sync_enabled():
    settings = GanttSettings(_env_file=None, sync_enabled=True)
    with pytest.raises(GanttConfigError) as exc:
        settings.validate_for_worker()
    assert "amo_access_token is required" in str(exc.value)
    assert "amo_base_url is required" in str(exc.value)


def test_validate_rejects_non_amo_url():
    settings = GanttSettings(
        _env_file=None,
        sync_enabled=True,
        amo_access_token=SecretStr("t"),
        amo_base_url="https://evil.example.com",
    )
    with pytest.raises(GanttConfigError, match="amo_base_url must be https"):
        settings.validate_for_worker()


def test_validate_accepts_amo_url():
    GanttSettings(
        _env_file=None,
        sync_enabled=True,
        amo_access_token=SecretStr("t"),
        amo_base_url="https://screenfactory.amocrm.ru",
    ).validate_for_worker()
