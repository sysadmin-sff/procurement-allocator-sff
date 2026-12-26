import copy
import json
from datetime import date, datetime, timezone

import httpx
import pytest

from app.gantt.config import GanttSettings
from app.gantt.models import GanttWork
from app.gantt.moves import first_slot
from app.gantt.store import apply_lead
from tests.gantt.leads import FIELDS, make_lead


def test_partial_blocks_are_reserved():
    raw = make_lead(dop_days_2=0, dop_concrete_comment="reserved")["custom_fields_values"]
    assert first_slot(raw, FIELDS, "dop_mount") == 1
    assert first_slot(raw, FIELDS, "dop_concrete") is None
    raw += make_lead(dop_crew_1=("A", 17))["custom_fields_values"]
    assert first_slot(raw, FIELDS, "dop_mount") == 3
    raw += make_lead(dop_date_3=date.today())["custom_fields_values"]
    assert first_slot(raw, FIELDS, "dop_mount") is None


@pytest.mark.parametrize("scenario", ["plan", "crew", "race", "mismatch", "removed"])
def test_extra_work(login, api_db, monkeypatch, scenario):
    db, _ = api_db
    cfg = GanttSettings(_env_file=None)
    lead = make_lead(
        15,
        mount_plan=date(2026, 12, 2),
        mount_days=3,
        concrete_start=date(2026, 11, 1),
        concrete_days=2,
        dop_comment_1="reserved",
        dop_days_3=4,
    )
    sample = make_lead(
        16, dop_concrete_partner=("B", 8), dop_concrete_date=date(2026, 12, 1), dop_concrete_days=1
    )
    for item in (lead, sample):
        apply_lead(db, copy.deepcopy(item), cfg, [], datetime.now(timezone.utc))
    db.commit()
    work = db.query(GanttWork).filter_by(lead_id=15, kind="mount").one()
    path = f"/gantt/works/{work.id}"
    monkeypatch.setenv("GANTT_MOVES_ENABLED", "1")
    monkeypatch.setenv("GANTT_MOVE_TEST_IDS", "15")
    monkeypatch.setenv("GANTT_MOVE_TEST_URL", "https://example.amocrm.com")
    monkeypatch.setenv("GANTT_MOVE_TEST_TOKEN", "test")
    admin = login("admin")
    card = admin.get(path).json()
    mount, concrete = card["extra_options"][:2]
    assert mount == {"extra": "dop_mount", "slot": 2, "crews": {}}
    assert concrete["slot"] == 1
    crew = next(iter(concrete["crews"]))
    assigned = scenario in ("crew", "removed")
    option = concrete if assigned else mount
    body = dict(
        extra=option["extra"],
        slot=option["slot"],
        version=card["version"],
        start="2026-12-20",
        days=2,
        crew_id=crew if assigned else None,
    )
    path += "/move"
    assert login("employee").post(path, json=body).status_code == 403
    admin = login("admin")
    assert admin.post(path, json={**body, "slot": 3}).status_code == 409
    assert (
        admin.post(
            path, json={**body, "extra": "dop_mount", "slot": 2, "crew_id": crew}
        ).status_code
        == 422
    )
    if scenario == "race":
        lead["custom_fields_values"] += make_lead(dop_comment_2="late")["custom_fields_values"]
    if scenario == "removed":
        lead["custom_fields_values"] = [
            field
            for field in lead["custom_fields_values"]
            if field["field_id"] not in (FIELDS.concrete_start, FIELDS.concrete_days)
        ]
    patches = []

    def mock(request):
        assert request.url.path == "/api/v4/leads/15"
        if request.method == "PATCH":
            fields = json.loads(request.content)["custom_fields_values"]
            patches.append(fields)
            if scenario != "mismatch":
                if assigned:
                    assert fields[-1]["values"] == [{"enum_id": 8}]
                    fields[-1]["values"][0]["value"] = "B"
                lead["custom_fields_values"].extend(fields)
        return httpx.Response(200, json=lead)

    original = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(mock), **kw)
    )
    result = admin.post(path, json=body)
    if scenario in ("race", "mismatch", "removed"):
        assert result.status_code == 409
        assert len(patches) == int(scenario == "mismatch")
        return
    assert result.status_code == 200, result.text
    created = (
        db.query(GanttWork)
        .filter_by(lead_id=15, kind=option["extra"], seq=0 if assigned else 2)
        .one()
    )
    assert created.days == 2 and created.start_date == date(2026, 12, 20)
    assert (str(created.crew_id) == crew) if assigned else created.crew_id is None
    expected = [783347, 783349, 783345] if assigned else [783809, 783811]
    assert [field["field_id"] for field in patches[0]] == expected
    assert admin.post(path, json=body).status_code == 409
    assert len(patches) == 1
    event = admin.get("/gantt/history?lead_id=15").json()["items"][0]
    assert event["state"] == "ok"
    assert all(change["before"] is None for change in event["changes"])


@pytest.mark.parametrize(
    "main,fields,blocked",
    [
        ("mount", dict(mount_plan=date(2026, 12, 1), mount_days=2), "dop_concrete"),
        ("concrete", dict(concrete_start=date(2026, 12, 1), concrete_days=2), "dop_mount"),
        (
            "mount",
            dict(mount_fact=date(2026, 12, 1), mount_days=2, concrete_days=1),
            "dop_concrete",
        ),
    ],
)
def test_extra_requires_matching_main(login, api_db, monkeypatch, main, fields, blocked):
    db, _ = api_db
    cfg = GanttSettings(_env_file=None)
    apply_lead(db, make_lead(15, **fields), cfg, [], datetime.now(timezone.utc))
    db.commit()
    work = db.query(GanttWork).filter_by(lead_id=15, kind=main).one()
    path = f"/gantt/works/{work.id}"
    monkeypatch.setenv("GANTT_MOVES_ENABLED", "1")
    monkeypatch.setenv("GANTT_MOVE_TEST_IDS", "15")
    admin = login("admin")
    card = admin.get(path).json()
    assert [o["extra"] for o in card["extra_options"]] == ["dop_" + main, "shift_" + main]
    body = dict(extra=blocked, slot=1, start="2026-12-20", days=1, version=card["version"])
    result = admin.post(path + "/move", json={**body, "extra": blocked.replace("dop_", "shift_")})
    assert result.status_code == 409
    result = admin.post(path + "/move", json=body)
    assert result.status_code == 409
    assert "основн" in result.json()["detail"]


@pytest.mark.parametrize("main", ["mount", "concrete"])
@pytest.mark.parametrize("seq", [1, 2])
def test_shift_work(login, api_db, monkeypatch, main, seq):
    db, _ = api_db
    cfg = GanttSettings(_env_file=None)
    kind = "shift_" + main
    day = date(2026, 12, 1)
    fields = dict(
        mount_plan=day,
        mount_days=3,
        concrete_start=day,
        concrete_days=2,
        dop_days_1=1,
        dop_concrete_days=1,
    )
    if seq == 2:
        fields[kind + "_comment_1"] = "reserved"
        fields["crew" if main == "mount" else "concrete_partner"] = ("A", 7)
    lead = make_lead(15, **fields)
    apply_lead(db, copy.deepcopy(lead), cfg, [], datetime.now(timezone.utc))
    db.commit()
    parent = db.query(GanttWork).filter_by(kind=main).one()
    source = db.query(GanttWork).filter_by(kind="concrete" if main == "mount" else "mount").one()
    path = f"/gantt/works/{source.id}"
    monkeypatch.setenv("GANTT_MOVES_ENABLED", "1")
    monkeypatch.setenv("GANTT_MOVE_TEST_IDS", "15")
    monkeypatch.setenv("GANTT_MOVE_TEST_URL", "https://example.amocrm.com")
    monkeypatch.setenv("GANTT_MOVE_TEST_TOKEN", "test")
    admin = login("admin")
    card = admin.get(path).json()
    assert next(o["slot"] for o in card["extra_options"] if o["extra"] == kind) == seq
    body = dict(
        extra=kind, slot=seq, version=card["version"], start="2026-12-20", days=2, comment="Rain"
    )
    patches = []

    def mock(request):
        assert request.url.path == "/api/v4/leads/15"
        if request.method == "PATCH":
            patch = json.loads(request.content)["custom_fields_values"]
            patches.append([v["field_id"] for v in patch])
            lead["custom_fields_values"] = [
                item for item in lead["custom_fields_values"] if item["field_id"] not in patches[-1]
            ] + patch
        return httpx.Response(200, json=lead)

    original = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(mock), **kw)
    )
    assert admin.post(path + "/move", json={**body, "crew_id": str(source.id)}).status_code == 422
    result = admin.post(path + "/move", json=body)
    assert result.status_code == 200, result.text
    shift = db.query(GanttWork).filter_by(kind=kind).one()
    assert shift.seq == seq and shift.crew_id == parent.crew_id
    assert shift.comment == "Rain" and shift.days == 2
    base = {"mount": [785451, 785459], "concrete": [785465, 785471]}[main][seq - 1]
    assert patches == [[base, base + 2, base + 4]]
    assert admin.post(path + "/move", json=body).status_code == 409
    timeline = admin.get("/gantt/timeline?anchor=2026-12-01&work_type=dop").json()
    bar = next(
        b
        for section in timeline["sections"]
        for crew in section["crews"]
        for b in crew["bars"]
        if b["work_id"] == str(shift.id)
    )
    assert bar["bg"] == "#00796B" and "перенос" in bar["label"]
    assert len(bar["move_crew_ids"]) == 1
    url = f"/gantt/works/{shift.id}/move"
    move = dict(start="2026-12-21", crew_id=bar["move_crew_ids"][0], version=bar["version"])
    assert admin.post(url, json=move).status_code == 200
    assert (
        admin.post(url, json=dict(days=4, version=shift.updated_at.isoformat())).status_code == 200
    )
    assert patches[1:] == [[base], [base + 2]]
    assert parent.start_date == day
    history = admin.get(f"/gantt/history?lead_id=15&work_id={shift.id}")
    assert history.status_code == 200 and len(history.json()["items"]) == 3
    assert "Rain" not in history.text


@pytest.mark.parametrize("kind", ["shift_mount", "shift_concrete"])
def test_shift_slots_independent_of_dop_and_reserved_by_partial_values(kind):
    raw = make_lead(dop_days_1=1, dop_concrete_days=1, **{kind + "_days_2": 1})[
        "custom_fields_values"
    ]
    assert first_slot(raw, FIELDS, kind) == 1
    raw.extend(make_lead(**{kind + "_comment_1": "reserved"})["custom_fields_values"])
    assert first_slot(raw, FIELDS, kind) is None
