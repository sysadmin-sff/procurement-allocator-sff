"""docker-compose.yml wiring of gantt-worker (ADR-0065)."""

import shutil
import subprocess
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

ROOT = Path(__file__).resolve().parents[3]
SECRET_FILE = "backend/.env.gantt"


@pytest.fixture(scope="module")
def services() -> dict:
    return yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]


def _env_files(service: dict) -> list[str]:
    entries = service.get("env_file") or []
    if isinstance(entries, str):
        entries = [entries]
    return [entry if isinstance(entry, str) else entry["path"] for entry in entries]


def test_gantt_worker(services):
    worker = services["gantt-worker"]
    assert worker["profiles"] == ["gantt"]
    assert worker["build"] == services["backend"]["build"]
    assert worker["command"] == ["python", "-m", "app.gantt.worker"]
    assert worker["restart"] == "unless-stopped"
    assert worker["healthcheck"]["test"] == ["CMD", "python", "-m", "app.gantt.healthcheck"]
    assert worker["depends_on"] == {"postgres": {"condition": "service_healthy"}}


def test_only_gantt_worker_gets_the_secret(services):
    assert _env_files(services["gantt-worker"]) == ["backend/.env", SECRET_FILE]
    for name, service in services.items():
        if name != "gantt-worker":
            assert SECRET_FILE not in _env_files(service), name
            assert "gantt-worker" not in (service.get("depends_on") or {}), name


def test_secret_file_is_git_ignored():
    if shutil.which("git") is None:
        pytest.skip("git is not available")
    result = subprocess.run(["git", "check-ignore", "-q", SECRET_FILE], cwd=ROOT)
    assert result.returncode == 0


def test_compose_published_modules(services):
    env = services["backend"]["environment"]
    assert env["GANTT_PUBLISHED"] == env["INSTALLATION_PUBLISHED"] == "1"
    assert services["gantt-writer"]["environment"]["GANTT_PUBLISHED"] == "1"
    assert env["GANTT_MOVES_ENABLED"] == "0"
    assert env["GANTT_SYNC_ENABLED"] == "false"


def test_gantt_writer_is_an_isolated_profile(services):
    writer = services["gantt-writer"]
    assert writer["profiles"] == ["gantt-live"]
    assert "ports" not in writer and "--uds" in writer["command"]
    assert writer["environment"]["GANTT_OWNER_MOVES"] == "writer"
    assert services["backend"]["environment"]["GANTT_OWNER_MOVES"] == "proxy"
    assert services["backend"]["volumes"] == ["gantt_socket:/run/gantt:ro", "pm_data:/data/pm"]
    assert writer["volumes"] == ["gantt_socket:/run/gantt"]
