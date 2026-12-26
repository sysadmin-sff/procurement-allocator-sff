"""The gantt migration: tables, seeds, round trip, no drift (ADR-0065, design §7)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from app.core.database import engine
from app.models import Base
from tests.db_guard import require_test_database_url

BACKEND_DIR = Path(__file__).resolve().parents[2]
PREVIOUS_HEAD = "c7e2a9d40b15"

MODULE_TABLES = {
    "gantt_deals",
    "gantt_works",
    "gantt_sections",
    "gantt_crews",
    "gantt_crew_bindings",
    "gantt_status_groups",
    "gantt_status_group_members",
    "gantt_status_values",
    "gantt_settings",
    "gantt_sync_state",
    "gantt_sync_log",
}


def _alembic(*args: str) -> None:
    require_test_database_url(os.environ["DATABASE_URL"])
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert result.returncode == 0, result.stderr


def _rows(sql: str) -> list:
    with engine.connect() as connection:
        return [tuple(row) for row in connection.execute(text(sql)).all()]


def test_upgrade_creates_every_module_table():
    assert MODULE_TABLES <= set(inspect(engine).get_table_names())


def test_seed_sections_and_plan_crews():
    assert _rows("select name from gantt_sections order by sort") == [("Бетон",), ("Монтаж",)]
    plan = set(
        _rows(
            "select c.name, c.plan_for, s.name from gantt_crews c "
            "join gantt_sections s on s.id = c.section_id where c.kind = 'plan'"
        )
    )
    assert plan == {
        ("ПЛАН (Б)", "concrete", "Бетон"),
        ("ПЛАН (М)", "mount", "Монтаж"),
        ("ПЛАН (Д)", "dop", "Монтаж"),
    }


def test_seed_section_keys():
    assert set(_rows("select key, name from gantt_sections")) == {
        ("concrete", "Бетон"),
        ("mount", "Монтаж"),
    }


def test_seed_track_from_is_october_2026():
    assert _rows("select track_from::text from gantt_settings") == [("2026-10-01",)]


def test_seed_status_groups():
    groups = _rows(
        "select name, bg, fg, role, hide_on_gantt, show_in_legend from gantt_status_groups "
        "order by sort"
    )
    assert [g[0] for g in groups] == [
        "Назначено",
        "Предварительно",
        "Пермит",
        "Рекламация",
        "Доп. работы",
        "Не показывать",
        "Без статуса",
        "Прочее",
        "Работы по переносу",
    ]
    by_name = {g[0]: g for g in groups}
    assert by_name["Назначено"][1:3] == ("#43A047", "#FFFFFF")
    assert by_name["Предварительно"][1:3] == ("#FB8C00", "#FFFFFF")
    assert by_name["Пермит"][1:3] == ("#CE93D8", "#4A148C")
    assert by_name["Рекламация"][1:3] == ("#E53935", "#FFFFFF")
    assert by_name["Доп. работы"][1:3] == ("#1E88E5", "#FFFFFF")
    assert by_name["Без статуса"][1:4] == ("#B0BEC5", "#263238", "empty")
    assert by_name["Прочее"][1:4] == ("#B0BEC5", "#263238", "other")
    assert by_name["Не показывать"][4:6] == (True, False)
    members: dict[str, set[str]] = {}
    for group, status in _rows(
        "select g.name, m.status_norm from gantt_status_group_members m "
        "join gantt_status_groups g on g.id = m.group_id"
    ):
        members.setdefault(group, set()).add(status)
    assert members["Назначено"] == {"материалы", "утвержден", "работают", "завершен"}
    assert members["Предварительно"] == {"предложение", "торги", "пермит одобрен"}
    assert members["Пермит"] == {"пермит"}
    assert members["Рекламация"] == {"рекламация"}
    assert by_name["Работы по переносу"][1:3] == ("#00796B", "#FFFFFF")
    assert members["Работы по переносу"] == {"работы по переносу"}
    assert members["Доп. работы"] == {"доп работы"}
    assert members["Не показывать"] == {"не делаем", "отменен"}


def test_seed_settings_row():
    assert _rows("select show_overlaps, no_concrete_values from gantt_settings") == [
        (False, ["У клиента есть уже бетон (футинг)", "Клиент делает самостоятельно"])
    ]


def test_upgrade_downgrade_upgrade_round_trip():
    try:
        _alembic("downgrade", PREVIOUS_HEAD)
        assert not {n for n in inspect(engine).get_table_names() if n.startswith("gantt_")}
        _alembic("upgrade", "head")
        assert MODULE_TABLES <= set(inspect(engine).get_table_names())
    finally:
        _alembic("upgrade", "head")


@pytest.fixture
def drift() -> list:
    with engine.connect() as connection:
        context = MigrationContext.configure(connection)
        return compare_metadata(context, Base.metadata)


def test_module_tables_have_no_drift(drift):
    def table_of(diff) -> str:
        if isinstance(diff, list):
            return diff[0][2]
        target = diff[1]
        if diff[0] in {"add_table", "remove_table"}:
            return target.name
        if diff[0] in {"add_column", "remove_column"}:
            return diff[2]
        return target.table.name

    assert [d for d in drift if table_of(d).startswith("gantt_")] == []
