import json
from datetime import date, datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

from app.auth.cookies import CSRF_HEADER
from app.gantt import comments
from app.gantt.config import GanttSettings
from app.gantt.models import GanttWork
from app.gantt.store import apply_lead
from tests.gantt.leads import make_lead


@pytest.fixture
def crm(api_db, monkeypatch):
    db, _ = api_db
    lead = make_lead(
        15,
        mount_plan=date(2027, 1, 1),
        mount_days=2,
        concrete_start=date(2027, 1, 5),
        concrete_days=1,
    )
    apply_lead(db, lead, GanttSettings(_env_file=None), [], datetime.now(timezone.utc))
    db.commit()
    work = db.query(GanttWork).filter_by(lead_id=15, kind="concrete").one()
    state = SimpleNamespace(
        path=f"/gantt/works/{work.id}/comments",
        patches=[],
        values={753239: "A", 770811: "B", 533965: "Finance", 783317: "Extra"},
        account=32002014,
        accept=True,
    )

    def mock(request):
        if request.url.path == "/api/v4/account":
            return httpx.Response(200, json={"id": state.account})
        assert request.url.path == "/api/v4/leads/15"
        if request.method == "PATCH":
            patch = json.loads(request.content)["custom_fields_values"]
            state.patches.append(patch)
            if state.accept:
                for item in patch:
                    state.values[item["field_id"]] = (
                        item["values"][0]["value"] if item["values"] else ""
                    )
        fields = [{"field_id": k, "values": [{"value": v}]} for k, v in state.values.items() if v]
        return httpx.Response(
            200, json={**lead, "custom_fields_values": lead["custom_fields_values"] + fields}
        )

    def client(**kwargs):
        return httpx.Client(transport=httpx.MockTransport(mock), **kwargs)

    monkeypatch.setattr(
        comments, "httpx", SimpleNamespace(Client=client, HTTPError=httpx.HTTPError)
    )
    monkeypatch.setenv("GANTT_OWNER_MOVES", "writer")
    monkeypatch.setenv("MEASUREMENTS_AMO_BASE_URL", "https://example.amocrm.com")
    monkeypatch.setenv("MEASUREMENTS_AMO_ACCESS_TOKEN", "mock")
    return state


def test_refresh_reads_latest_deal_without_patch(login, crm, api_db):
    from app.gantt.models import GanttDeal, GanttHistory

    db, _ = api_db
    path = crm.path.replace("/comments", "/refresh")
    crm.values[769259] = "Заказано"
    for role in ("gantt_viewer", "employee"):
        assert login(role).post(path).status_code == 403
    manager = login()
    assert manager.post(path).json() == {"ok": True}
    assert db.get(GanttDeal, 15).materials_status == "Заказано"
    assert not crm.patches
    assert db.query(GanttHistory).count() == 0
    crm.account = 1
    assert manager.post(path).status_code == 503


def test_comments_round_trip(login, crm):
    client = login()
    assert client.get(crm.path).json() == {"permit": "A", "mount": "B", "concrete": ""}
    crm.values[770811] = "Changed externally"
    changes = {
        "changes": {
            "permit": {"before": "A", "after": ""},
            "concrete": {"before": "", "after": "C\nD"},
        }
    }
    response = client.patch(crm.path, json=changes)
    assert response.json() == {"permit": "", "mount": "Changed externally", "concrete": "C\nD"}
    assert crm.patches == [
        [{"field_id": 753239, "values": None}, {"field_id": 533647, "values": [{"value": "C\nD"}]}]
    ]
    assert client.patch(crm.path, json=changes).status_code == 200
    assert len(crm.patches) == 1
    journal = login("admin").get("/gantt/history?lead_id=15").json()
    assert journal["total"] == 1
    assert journal["items"][0]["state"] == "ok"
    assert len(journal["items"][0]["changes"]) == 2
    assert "C\nD" not in str(journal)


def test_conflict_and_readback(login, crm):
    client = login("admin")
    changes = {"changes": {"mount": {"before": "old", "after": "new"}}}
    assert client.patch(crm.path, json=changes).status_code == 409
    assert not crm.patches
    changes["changes"]["mount"]["before"] = "B"
    crm.accept = False
    assert client.patch(crm.path, json=changes).status_code == 409
    assert crm.patches == [[{"field_id": 770811, "values": [{"value": "new"}]}]]


def test_protection(login, crm, monkeypatch):
    changes = {"changes": {"permit": {"before": "A", "after": "new"}}}
    for role in ("employee", "gantt_viewer", "accountant"):
        client = login(role)
        assert client.get(crm.path).status_code == (403 if role == "accountant" else 200)
        assert client.patch(crm.path, json=changes).status_code == 403
    client = login()
    assert (
        client.patch(
            crm.path, json={"changes": {"533965": changes["changes"]["permit"]}}
        ).status_code
        == 422
    )
    crm.account = 1
    assert client.patch(crm.path, json=changes).status_code == 503
    del client.headers[CSRF_HEADER]
    assert client.patch(crm.path, json=changes).status_code == 403
    monkeypatch.delenv("GANTT_OWNER_MOVES")
    assert client.get(crm.path).status_code == 503
    assert not crm.patches


def test_refresh_proxy_does_not_repeat_the_move(login, monkeypatch):
    from uuid import uuid4

    from app.auth.cookies import SESSION_COOKIE

    work_id = uuid4()
    manager = login()
    calls = []

    def mock(request):
        assert request.headers[CSRF_HEADER] == manager.headers[CSRF_HEADER]
        assert request.headers["cookie"] == f"{SESSION_COOKIE}={manager.cookies[SESSION_COOKIE]}"
        calls.append((request.method, request.url.path))
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setenv("GANTT_OWNER_MOVES", "proxy")
    monkeypatch.setattr(
        comments,
        "writer_client",
        lambda: httpx.Client(base_url="http://writer", transport=httpx.MockTransport(mock)),
    )
    path = f"/works/{work_id}/refresh"
    assert manager.post("/gantt" + path).json() == {"ok": True}
    del manager.headers[CSRF_HEADER]
    assert manager.post("/gantt" + path).status_code == 403
    assert calls == [("POST", path)]


def test_proxy_forwards_session_and_csrf(login, monkeypatch):
    from uuid import uuid4

    from app.auth.cookies import SESSION_COOKIE

    work_id = uuid4()
    client = login()
    calls = []
    changes = {"changes": {"permit": {"before": "", "after": "OK"}}}

    def mock(request):
        assert request.url.path == f"/works/{work_id}/comments"
        assert request.headers["cookie"] == f"{SESSION_COOKIE}={client.cookies[SESSION_COOKIE]}"
        calls.append(request.method)
        if request.method == "PATCH":
            assert request.headers[CSRF_HEADER] == client.headers[CSRF_HEADER]
            assert json.loads(request.content) == changes
            return httpx.Response(409, json={"detail": "conflict"})
        return httpx.Response(200, json={"permit": "", "mount": "M", "concrete": "C"})

    monkeypatch.setenv("GANTT_OWNER_MOVES", "proxy")
    monkeypatch.setattr(
        comments,
        "writer_client",
        lambda: httpx.Client(base_url="http://writer", transport=httpx.MockTransport(mock)),
    )
    path = f"/gantt/works/{work_id}/comments"
    assert client.get(path).json()["mount"] == "M"
    assert client.patch(path, json=changes).status_code == 409
    assert calls == ["GET", "PATCH"]


@pytest.mark.parametrize(
    "kind,seq,day,days,comment",
    [
        ("dop_mount", 1, 783313, 783315, 783317),
        ("dop_mount", 2, 783809, 783811, 783813),
        ("dop_mount", 3, 783817, 783819, 783821),
        ("dop_concrete", 0, 783347, 783349, 783351),
        ("shift_mount", 1, 785451, 785453, 785455),
        ("shift_mount", 2, 785459, 785461, 785463),
        ("shift_concrete", 1, 785465, 785467, 785469),
        ("shift_concrete", 2, 785471, 785473, 785475),
    ],
)
def test_work_comment_roundtrip(login, crm, api_db, kind, seq, day, days, comment):
    db, _ = api_db
    crm.values.update({day: 1796126400, days: "2", comment: "Первый"})
    client = login()
    assert client.post(crm.path.replace("/comments", "/refresh")).status_code == 200
    work = db.query(GanttWork).filter_by(kind=kind, seq=seq).one()
    path = f"/gantt/works/{work.id}/comments"
    assert client.get(path).json()["work"] == "Первый"
    change = {"changes": {"work": {"before": "Первый", "after": "Новый"}}}
    assert login("gantt_viewer").patch(path, json=change).status_code == 403
    assert client.patch(crm.path, json=change).status_code == 422
    crm.values[comment] = "Коллега"
    assert client.patch(path, json=change).status_code == 409
    assert not crm.patches
    change["changes"]["work"]["before"] = "Коллега"
    assert client.patch(path, json=change).json()["work"] == "Новый"
    assert work.comment == "Новый"
    assert crm.patches == [[{"field_id": comment, "values": [{"value": "Новый"}]}]]
    clear = {"changes": {"work": {"before": "Новый", "after": ""}}}
    assert client.patch(path, json=clear).json()["work"] == ""
    assert work.comment is None
    assert crm.patches[-1] == [{"field_id": comment, "values": None}]
    journal = login("admin").get(f"/gantt/history?lead_id=15&work_id={work.id}").json()
    assert journal["total"] == 2
    assert "Новый" not in str(journal) and "Коллега" not in str(journal)
    del crm.values[day], crm.values[days]
    assert (
        client.patch(path, json={"changes": {"work": {"before": "", "after": "late"}}}).status_code
        == 409
    )
    assert len(crm.patches) == 2
