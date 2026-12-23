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


@pytest.mark.parametrize(
    "scenario", ["success", "stale", "timeout", "reject", "fact", "mismatch", "readback"]
)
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
        if scenario == "readback" and patches:
            return httpx.Response(503)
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
            with pytest.raises(HTTPException) as error:
                transfer(*args)
            if scenario == "readback":
                assert "перечитать" in error.value.detail
            if scenario == "reject":
                assert "HTTP 403" in error.value.detail
            if scenario == "timeout":
                assert "перед повтором" in error.value.detail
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
@pytest.mark.parametrize("live", [False, True])
@pytest.mark.parametrize("planned", [False, True])
def test_endpoint_requires_admin_and_opt_in(
    login, api_db, monkeypatch, crew, day, days, live, planned
):
    import copy
    from types import SimpleNamespace

    from app.gantt import moves
    from app.gantt.models import GanttCrew, GanttWork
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
    if planned:
        lead["custom_fields_values"].pop(0)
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

    if live:
        from app.models import User

        monkeypatch.setenv("GANTT_OWNER_MOVES", "proxy")
        monkeypatch.setattr(moves, "writer_ready", lambda: True)
        monkeypatch.delenv("GANTT_MOVE_TEST_IDS")
        monkeypatch.delenv("GANTT_MOVES_ENABLED")
        assert timeline(admin)["movable"]
        assert login("accountant").post(path, json=body).status_code == 403
        admin = login("admin")
        owner = db.get(User, api_db[1][-1])
        monkeypatch.setattr("app.models.user.OWNER_EMAIL", owner.email)
        assert owner.effective_role == "superadmin"
        monkeypatch.setenv("MEASUREMENTS_AMO_BASE_URL", "https://example.amocrm.com")
        monkeypatch.setenv("MEASUREMENTS_AMO_ACCESS_TOKEN", "mock")
    assert timeline(admin)["resizable"]
    plan_for = "concrete" if "concrete" in crew else "dop" if crew.startswith("dop") else "mount"
    plans = {c.plan_for: str(c.id) for c in db.query(GanttCrew).filter_by(kind="plan")}
    source = plans[plan_for] if planned else str(work.crew_id)
    assert set(timeline(admin)["move_crew_ids"]) == {source, str(target_id)}
    assert timeline(login("project_manager"))["movable"] is live
    for role in ("employee", "gantt_viewer"):
        reader = login(role)
        bar = timeline(reader)
        assert not bar["movable"] and not bar["resizable"]
        assert reader.post(path, json=body).status_code == 403
    from uuid import uuid4

    if live:
        from app.auth.cookies import CSRF_HEADER, SESSION_COOKIE

        def fake_writer(request):
            assert request.url.path == f"/move/{work.id}"
            assert request.headers[CSRF_HEADER] == admin.headers[CSRF_HEADER]
            assert request.headers["cookie"] == f"{SESSION_COOKIE}={admin.cookies[SESSION_COOKIE]}"
            assert json.loads(request.content)["crew_id"] == str(target_id)
            return httpx.Response(409, json={"detail": "conflict"})

        monkeypatch.setattr(
            moves,
            "writer_client",
            lambda: httpx.Client(
                transport=httpx.MockTransport(fake_writer), base_url="http://writer"
            ),
        )
        proxied = admin.post(path, json=body)
        assert proxied.status_code == 409 and proxied.json()["detail"] == "conflict"
        monkeypatch.setenv("GANTT_OWNER_MOVES", "writer")
        assert login("employee").post(path, json=body).status_code == 403
        if planned:
            admin = login("project_manager")
        elif crew != "crew":
            admin = login("admin")
    assert admin.post(path, json={**body, "crew_id": str(uuid4())}).status_code == 422
    for key, plan_id in plans.items():
        if not planned or key != plan_for:
            assert admin.post(path, json={**body, "crew_id": plan_id}).status_code == 422

    account_id = 1

    def mock(request):
        if request.url.path == "/api/v4/account":
            assert live
            return httpx.Response(200, json={"id": account_id})
        if request.method == "PATCH":
            changes = json.loads(request.content)["custom_fields_values"]
            if planned and len(changes) == 1 and lead["updated_at"] == 30:
                assert changes[0]["field_id"] == field_id(day)
                lead["custom_fields_values"][0] = changes[0]
                return httpx.Response(200, json=lead)
            if lead["updated_at"] >= 31:
                n = 5 if lead["updated_at"] == 31 else 1
                value = str(n)
                assert changes == [{"field_id": field_id(days), "values": [{"value": value}]}]
                lead["custom_fields_values"][2] = changes[0]
                lead["updated_at"] += 1
                return httpx.Response(200, json=lead)
            assert [v["field_id"] for v in changes] == [field_id(day), field_id(crew)]
            assert changes[1]["values"] == [{"enum_id": 8}]
            if planned:
                lead["custom_fields_values"].insert(0, target["custom_fields_values"][0])
            else:
                lead["custom_fields_values"][0] = target["custom_fields_values"][0]
            lead["custom_fields_values"][1] = changes[0]
            lead["updated_at"] = 31
        return httpx.Response(200, json=lead)

    def client(**kwargs):
        return httpx.Client(transport=httpx.MockTransport(mock), **kwargs)

    monkeypatch.setattr(moves, "httpx", SimpleNamespace(Client=client, HTTPError=httpx.HTTPError))
    if live:
        assert admin.post(path, json=body).status_code == 503
        account_id = 32002014
    if planned:
        for day_num in (12, 8):
            shift = {**body, "crew_id": source, "start": f"2026-12-{day_num:02}"}
            assert admin.post(path, json=shift).status_code == 200
            assert work.start_date == date(2026, 12, day_num)
            assert work.crew_id is None and work.crew_enum_id is None and work.days == 3
            body["version"] = work.updated_at.isoformat()
    assert admin.post(path, json=body).status_code == 200
    journal = login("admin").get("/gantt/history?lead_id=15").json()
    assert {x["kind"] for x in journal["items"][0]["changes"]} == {"crew", "date"}
    assert journal["items"][0]["state"] == "ok"
    assert work.crew_id == target_id
    assert work.start_date == date(2026, 12, 15)
    assert admin.post(path, json=body).status_code == 409
    version = work.updated_at.isoformat()
    for invalid in ({"days": 0}, {"days": 1.2}, {"finish": "2026-12-14"}, {**body, "days": 2}):
        assert admin.post(path, json={**invalid, "version": version}).status_code == 422
    end = {"finish": "2026-12-19", "version": version}
    assert admin.post(path, json=end).status_code == 200
    assert work.days == 5
    assert admin.post(path, json=end).status_code == 409
    one = {"days": 1, "version": work.updated_at.isoformat()}
    assert admin.post(path, json=one).status_code == 200
    assert work.days == 1 and work.crew_id == target_id and work.start_date == date(2026, 12, 15)
    lead["updated_at"] = 34
    lead["custom_fields_values"][1]["values"][0]["value"] += 86400
    apply_lead(db, lead, cfg, [], datetime.now(timezone.utc))
    assert work.start_date == date(2026, 12, 16)
