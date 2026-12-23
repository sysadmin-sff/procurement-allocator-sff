"""No Postgres required. Run pytest --confcutdir=tests/pm tests/pm."""

from fastapi.testclient import TestClient

from app.pm.__main__ import create_app
from app.pm.report import report
from app.pm.store import connect, latest, save

J, R = 10219178, 10640566


def task(i=1, **kw):
    return dict(
        dict(
            id=i,
            owner=J,
            due=150,
            created=95,
            closed=False,
            result=False,
            kind="Test",
            entity="leads",
            entity_id=7,
            history=[],
        ),
        **kw,
    )


def test_time_window_and_transfer():
    t = task(
        owner=R,
        closed=True,
        result=True,
        history=[
            ["task_deadline_changed", 130, J, 120, 150],
            ["entity_responsible_changed", 131, J, J, R],
            ["task_completed", 148, J, None, None],
            ["task_result_added", 150, J, None, None],
        ],
    )
    view = report(100, 200, [t, task(2, due=200), task(3, due=100)], {}, 0)
    assert view["panels"]["first"]["Jackie"]["late"] == 1
    assert view["panels"]["last"]["Robert"]["score"] == 100
    assert view["panels"]["last"]["Robert"]["other"] == 1
    assert view["panels"]["last"]["team"]["score"] == 50
    assert view["panels"]["last"]["team"]["past"] == 1
    assert view["panels"]["last"]["team"]["open"] == 1
    assert view["panels"]["first"]["Robert"]["score"] is None


def test_as_of_end_and_incomplete_history():
    t = task(due=250, history=[["task_deadline_changed", 205, J, 150, 250]])
    invalid = task(2, closed=True)
    source = {str(J): {"sms": {"total": 0}}}
    view = report(100, 200, [t, invalid], source, 0)
    assert view["missing"] == 1
    assert view["panels"]["last"]["team"]["open"] == 1
    assert view["work"]["Jackie"]["sms"]["total"] == 0
    assert "sms" not in view["work"]["team"]


def test_end_at_2359():
    import datetime

    due = int(datetime.datetime.fromisoformat("2026-12-22T23:59:00-05:00").timestamp())
    tasks = [task(i, due=due) for i in range(9)]
    for end, n in [(due - 25140, 0), (due + 1, 9)]:
        assert report(due - 86400, end, tasks, {}, 0)["panels"]["last"]["team"]["open"] == n


def test_result_timing_and_no_self_credit():
    t = task(
        closed=True,
        result=True,
        history=[["task_completed", 149, R, None, None], ["task_result_added", 151, R, None, None]],
    )
    panel = report(100, 200, [t], {}, 0)["panels"]["last"]["team"]
    assert panel["empty"] == 1 and panel["ok"] == 0 and panel["personal"] == 0


def test_snapshot_and_local_notes(tmp_path):
    path = tmp_path / "test.db"
    data = {"channels": {}, "rows": [task()], "missing": 0}
    with connect(path) as db:
        assert save(db, 100, 200, data)
        assert not save(db, 100, 200, data)
    with TestClient(create_app(path)) as client:
        payload = {"note": "Review", "snapshot": 200}
        headers = {"origin": "http://testserver", "x-pm": "review"}
        url = "/api/pm/1/notes"
        assert client.post(url, json=payload).status_code == 403
        assert client.post(url, json=payload, headers=headers).status_code == 200
        assert client.get("/api/pm").json()["notes"]["1"][0]["note"] == "Review"
        assert client.post("/api/pm/2/notes", json=payload, headers=headers).status_code == 409
    with connect(path) as db:
        assert latest(db, False)["notes"] == {}
