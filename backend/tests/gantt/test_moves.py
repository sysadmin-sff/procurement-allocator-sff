import json
from datetime import date, datetime, timezone
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from app.gantt.config import GanttSettings
from app.gantt.moves import allowed_ids, transfer


def test_disabled(monkeypatch):
    monkeypatch.setenv("GANTT_MOVE_TEST_IDS", "15")
    monkeypatch.delenv("GANTT_MOVES_ENABLED", raising=False)
    assert not allowed_ids()
    monkeypatch.setenv("GANTT_MOVES_ENABLED", "1")
    assert allowed_ids() == {15}


@pytest.mark.parametrize("scenario", ["success", "stale", "timeout", "reject", "fact", "mismatch"])
def test_move(scenario):
    cfg = GanttSettings(_env_file=None)
    f = cfg.fields
    fields = {
        f.crew: {"enum_id": 7},
        f.mount_plan: {"value": 1796126400},
        f.mount_days: {"value": 3},
    }
    if scenario == "fact":
        fields[f.mount_fact] = {"value": 1796126400}
    w = SimpleNamespace(
        kind="mount",
        seq=0,
        lead_id=15,
        days=3,
        start_date=datetime.fromtimestamp(1796126400, timezone.utc).date(),
        crew_enum_id=7,
    )
    deal = SimpleNamespace(amo_updated_at=datetime.fromtimestamp(30, timezone.utc))
    patches = []

    def mock(request):
        if request.method == "PATCH":
            patches.append(json.loads(request.content)["custom_fields_values"])
            if scenario == "timeout":
                raise httpx.ReadTimeout("timeout")
            if scenario == "reject":
                return httpx.Response(403)
            if scenario != "mismatch":
                for item in patches[-1]:
                    fields[item["field_id"]] = item["values"][0]
            return httpx.Response(200)
        return httpx.Response(
            200,
            json={
                "id": 15,
                "pipeline_id": next(iter(cfg.pipeline_ids)),
                "updated_at": 31 if scenario == "stale" else 30,
                "custom_fields_values": [{"field_id": k, "values": [v]} for k, v in fields.items()],
            },
        )

    with httpx.Client(
        transport=httpx.MockTransport(mock), base_url="https://test.invalid"
    ) as client:
        args = (client, w, deal, date(2026, 12, 20), 8, cfg)
        if scenario == "success":
            transfer(*args)
            transfer(*args)
            assert len(patches) == 1
            assert {v["field_id"] for v in patches[0]} == {f.mount_plan, f.crew}
        else:
            with pytest.raises(
                httpx.HTTPError if scenario in ("timeout", "reject") else HTTPException
            ):
                transfer(*args)
            assert len(patches) == (0 if scenario in ("stale", "fact") else 1)


@pytest.mark.parametrize(
    "crew,day,days",
    [
        ("crew", "mount_plan", "mount_days"),
        ("concrete_partner", "concrete_start", "concrete_days"),
        ("dop_concrete_partner", "dop_concrete_date", "dop_concrete_days"),
        *((f"dop_crew_{i}", f"dop_date_{i}", f"dop_days_{i}") for i in range(1, 4)),
    ],
)
def test_endpoint_requires_admin_and_opt_in(login, api_db, monkeypatch, crew, day, days):
    import copy
    from types import SimpleNamespace

    from app.gantt import moves
    from app.gantt.models import GanttWork
    from app.gantt.store import apply_lead
    from tests.gantt.leads import field_id, make_lead

    db, _ = api_db
    cfg = GanttSettings(_env_file=None)
    lead = dict(
        id=15,
        pipeline_id=8740506,
        updated_at=30,
        custom_fields_values=[
            dict(field_id=field_id(crew), values=[dict(value="A", enum_id=7)]),
            dict(field_id=field_id(day), values=[dict(value=1796126400)]),
            dict(field_id=field_id(days), values=[dict(value=3)]),
        ],
    )
    apply_lead(db, copy.deepcopy(lead), cfg, [], datetime.now(timezone.utc))
    target = make_lead(16, **{crew: ("B", 8), day: date(2026, 12, 20), days: 2})
    apply_lead(db, target, cfg, [], datetime.now(timezone.utc))
    db.commit()
    target_id = db.query(GanttWork).filter_by(lead_id=16).one().crew_id
    work = db.query(GanttWork).filter_by(lead_id=15).one()
    path = f"/gantt/works/{work.id}/move"
    body = dict(crew_id=str(target_id), start="2026-12-15", version=work.updated_at.isoformat())
    monkeypatch.delenv("GANTT_MOVES_ENABLED", raising=False)
    admin = login("admin")
    assert admin.post(path, json=body).status_code == 403
    monkeypatch.setenv("GANTT_MOVES_ENABLED", "1")
    monkeypatch.setenv("GANTT_MOVE_TEST_IDS", "15")
    monkeypatch.setenv("GANTT_MOVE_TEST_URL", "https://example.amocrm.com")
    monkeypatch.setenv("GANTT_MOVE_TEST_TOKEN", "test")
    assert login("project_manager").post(path, json=body).status_code == 403
    assert login("employee").post(path, json=body).status_code == 403

    def timeline(client):
        response = client.get("/gantt/timeline", params={"anchor": "2026-12-01"})
        assert response.status_code == 200
        return [
            bar
            for section in response.json()["sections"]
            for row in section["crews"]
            for bar in row["bars"]
            if bar["work_id"] == str(work.id)
        ][0]

    assert set(timeline(admin)["move_crew_ids"]) == {str(work.crew_id), str(target_id)}
    assert not timeline(login("project_manager"))["movable"]
    from uuid import uuid4

    assert admin.post(path, json={**body, "crew_id": str(uuid4())}).status_code == 422

    def mock(request):
        if request.method == "PATCH":
            changes = json.loads(request.content)["custom_fields_values"]
            assert [v["field_id"] for v in changes] == [field_id(day), field_id(crew)]
            assert changes[1]["values"] == [{"enum_id": 8}]
            lead["custom_fields_values"][0] = target["custom_fields_values"][0]
            lead["custom_fields_values"][1] = changes[0]
            lead["updated_at"] = 31
        return httpx.Response(200, json=lead)

    def client(**kwargs):
        return httpx.Client(transport=httpx.MockTransport(mock), **kwargs)

    monkeypatch.setattr(moves, "httpx", SimpleNamespace(Client=client, HTTPError=httpx.HTTPError))
    assert admin.post(path, json=body).status_code == 200
    assert work.crew_id == target_id
    assert work.start_date == date(2026, 12, 15)
    assert admin.post(path, json=body).status_code == 409
    lead["updated_at"] = 32
    lead["custom_fields_values"][1]["values"][0]["value"] += 86400
    apply_lead(db, lead, cfg, [], datetime.now(timezone.utc))
    assert work.start_date == date(2026, 12, 16)
