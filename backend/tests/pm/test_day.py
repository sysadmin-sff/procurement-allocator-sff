from datetime import date

from fastapi.testclient import TestClient

from app.pm.__main__ import create_app
from app.pm.report import kpi, midnight, report
from app.pm.store import connect, save

from .test_pilot import J, R, task

START = midnight(date(2026, 3, 8))
END = midnight(date(2026, 3, 9))
HEADERS = {"origin": "http://testserver", "x-pm": "review"}


def test_dst_midnight_and_result():
    assert END - START == 23 * 3600

    def done(i, at, result):
        return task(
            i,
            due=START + 500,
            closed=True,
            result=True,
            history=[
                ["task_completed", at, J, None, None],
                ["task_result_added", result, J, None, None],
            ],
        )

    rows = [
        done(1, END - 120, END - 1),
        done(2, END, END),
        done(3, END - 120, END),
        task(4, due=END - 60),
    ]
    group = report(START, END + 5, rows, {}, 0)["panels"]["day"]["team"]
    assert (group["ok"], group["late"], group["empty"], group["open"]) == (1, 1, 1, 1)
    group = report(START, END, rows, {}, 0)["panels"]["day"]["team"]
    assert (group["ok"], group["open"], group["empty"]) == (1, 2, 1)


def test_rest_of_day():
    rows = [task(i, due=END - 60) for i in range(9)] + [task(9, due=START + 1), task(10, due=END)]
    group = report(START, END - 7 * 3600, rows, {}, 0)["panels"]["day"]["team"]
    assert group["pending"] == 10 and group["open"] == group["rated"] == 0
    assert group["kpi"]["score"] is None


def test_range_and_approval(tmp_path):
    path = tmp_path / "db"
    row = task(
        due=END + 100,
        owner=R,
        history=[
            ["task_deadline_changed", START + 10, J, START + 20, END + 100],
            ["entity_responsible_changed", START + 50, J, J, R],
        ],
    )
    daily = {
        "sms": {
            "2026-03-08": {"total": 2, "incoming": 2},
            "2026-03-09": {"total": 1, "outgoing": 1},
        }
    }
    with connect(path) as db:
        save(
            db,
            START,
            END + 86400,
            dict(rows=[row], channels={str(J): {"daily": daily, "call": {"total": 90}}}, missing=0),
        )
    with TestClient(create_app(path)) as c:
        url = "/api/pm"
        assert c.get(url + "?since=2026-03-09&until=2026-03-08").status_code == 422
        assert c.get(url + "?until=2026-03-10").status_code == 422
        view = c.get(url + "?until=2026-03-08").json()
        assert view["work"]["Jackie"] == {"sms": {"total": 2, "incoming": 2, "outgoing": 0}}
        assert view["panels"]["day"]["Jackie"]["review"] == 1
        assert view["panels"]["day"]["team"]["rated"] == 0
        body = dict(
            kind="move", ref=view["rows"]["1"]["moveKey"], action="accept", proof="CRM event"
        )

        def post(**kw):
            return c.post(url + "/verdict", headers=HEADERS, json={**body, **kw})

        assert c.post(url + "/verdict", json=body).status_code == 403
        assert post().json()["panels"]["day"]["Robert"]["open"] == 1
        assert post().status_code == 409
        assert post(action="reject", previous=1).json()["panels"]["day"]["Jackie"]["open"] == 1
        assert post(action="undo", previous=2).json()["panels"]["day"]["team"]["review"] == 1
        item = dict(kind="risk", ref="Case1", pm="Robert", due="2026-03-09")
        assert post(**item).json()["panels"]["day"]["team"]["kpi"]["score"] == 10
        assert post(**item).status_code == 409
        assert post(**{**item, "kind": "deal"}).status_code == 409
        assert (
            post(**item, action="undo", previous=4).json()["panels"]["day"]["Robert"]["kpi"][
                "score"
            ]
            is None
        )
        assert len(c.get(url).json()["journal"]) == 5


def test_weighted_example():
    cases = [
        dict(kind=kind, action="accept" if i < n else "reject")
        for kind, n, total in [("risk", 1, 1), ("deal", 7, 8), ("response", 5, 6)]
        for i in range(total)
    ]
    group = {"ok": 10, "rated": 12}
    assert kpi(group, cases)["score"] == 8.7
    cases[-2]["action"] = "reject"
    assert kpi(group, cases)["score"] == 8.3
    cases[-2]["action"] = "accept"
    assert kpi(group, cases)["score"] == 8.7


def test_calendar_only_and_daily_counts(monkeypatch):
    from unittest.mock import Mock

    from app.pm import channels

    creds = Mock(token="fake")
    factory = Mock(return_value=creds)
    monkeypatch.setattr(channels.service_account.Credentials, "from_service_account_file", factory)
    monkeypatch.setattr(channels, "ring", lambda *_: iter(()))
    event = {"id": "1", "status": "confirmed", "start": {"dateTime": "2026-03-09T01:00:00Z"}}

    def fetch(url, *_):
        assert "/calendar/" in url
        return {"items": [event, event, {**event, "id": "2", "status": "cancelled"}]}

    monkeypatch.setattr(channels, "request", fetch)
    data = channels.collect(START, END, {J: "j@example.com", R: "r@example.com"})
    assert factory.call_count == 2 and factory.call_args.kwargs["scopes"] == [
        "https://www.googleapis.com/auth/calendar.events.owned.readonly"
    ]
    assert data[str(J)] == {
        "calendar": {"total": 1},
        "daily": {"calendar": {"2026-03-08": {"total": 1}}},
    }
