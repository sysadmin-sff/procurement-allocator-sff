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


def test_calendar_daily_counts_when_gmail_unavailable(monkeypatch):
    from unittest.mock import Mock

    from app.pm import channels

    creds = Mock(token="fake")
    factory = Mock(return_value=creds)
    monkeypatch.setattr(channels.service_account.Credentials, "from_service_account_file", factory)
    monkeypatch.setattr(channels, "ring", lambda *_: iter(()))
    event = {"id": "1", "status": "confirmed", "start": {"dateTime": "2026-03-09T01:00:00Z"}}

    def fetch(url, *_):
        if "gmail.googleapis.com" in url:
            raise RuntimeError("Unavailable")
        assert "/calendar/" in url
        return {"items": [event, event, {**event, "id": "2", "status": "cancelled"}]}

    monkeypatch.setattr(channels, "request", fetch)
    data = channels.collect(START, END, {J: "j@example.com", R: "r@example.com"})
    assert [c.kwargs["scopes"] for c in factory.call_args_list] == [
        ["https://www.googleapis.com/auth/calendar.events.owned.readonly"],
        ["https://www.googleapis.com/auth/gmail.metadata"],
    ] * 2
    assert data[str(J)] == {
        "calendar": {"total": 1},
        "daily": {"calendar": {"2026-03-08": {"total": 1}}},
    }


def test_mail_counts_metadata_only_and_partial_team(monkeypatch):
    from app.pm import channels
    from app.pm.report import activity

    monkeypatch.setattr(channels, "_mail_cache", {})
    monkeypatch.setattr(channels, "google_headers", lambda mail, scope: mail)
    monkeypatch.setattr(channels, "ring", lambda *_: iter(()))
    messages = {
        "later": (END, []),
        "sent": (END - 1, ["SENT", "INBOX"]),
        "draft": (START + 1, ["DRAFT"]),
        "archived": (START, []),
        "early": (START - 1, ["INBOX"]),
    }

    def fetch(url, user, params):
        if "/calendar/" in url or user == "r@example.com":
            raise RuntimeError
        if url.endswith("/messages"):
            assert params["fields"] == "nextPageToken,messages(id)"
            assert params["includeSpamTrash"] == "false" and "q" not in params
            if "pageToken" in params:
                return {"messages": [{"id": i} for i in ("sent", "archived", "early")]}
            return {
                "messages": [{"id": i} for i in ("later", "sent", "draft")],
                "nextPageToken": "next",
            }
        assert params == {"format": "metadata", "fields": "internalDate,labelIds"}
        t, labels = messages[url.rsplit("/", 1)[1]]
        return {"internalDate": str(t * 1000), "labelIds": labels}

    monkeypatch.setattr(channels, "request", fetch)
    data = channels.collect(START, END, {J: "j@example.com", R: "r@example.com"})
    counts = dict(total=2, incoming=1, outgoing=1)
    assert data[str(J)] == {"gmail": counts, "daily": {"gmail": {"2026-03-08": counts}}}
    assert activity(list(data.values()), "gmail", START, END, True) is None
    assert activity([data[str(J)]], "gmail", START, END, True) == counts
    assert activity([data[str(J)]], "gmail", END, END + 86400, True) == dict(
        total=0, incoming=0, outgoing=0
    )
