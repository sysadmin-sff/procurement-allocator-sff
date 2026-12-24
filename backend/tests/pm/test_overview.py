import json
from datetime import timedelta

from app.pm import store
from app.pm.report import kpi, midnight

from .test_observer import AT, D, sample
from .test_pilot import R, task


def test_overview_separates_observation_dates_and_people(tmp_path):
    yesterday = D - timedelta(days=1)
    with store.connect(tmp_path / "test.db") as db:
        tasks = [task(i, due=AT - 86400, entity_id=7) for i in (1, 2)]
        tasks.append(task(3, due=AT + 3600, owner=R))
        store.save(db, midnight(yesterday), AT + 600, dict(rows=tasks, channels={}, missing=0))
        db.execute(
            "INSERT INTO pm_observation VALUES(?,?,?)", (D.isoformat(), AT, json.dumps([sample(7)]))
        )
        groups = store.latest(db)["panels"]["day"]
        team = groups["team"]["overview"]
        assert team["active"] == team["count"] == 1
        assert team["violations"] == 2
        assert groups["Robert"]["overview"]["active"] == 0
        assert groups["Robert"]["pending"] == 1
        assert groups["Robert"]["overview"]["count"] == 0
        assert "deadlines" not in team["deals"][0]
        assert (
            store.latest(db, since=yesterday, until=yesterday)["panels"]["day"]["team"]["overview"][
                "active"
            ]
            is None
        )
        today = store.latest(db, since=D, until=D)["panels"]["day"]["team"]
        assert today["kpi"]["score"] is None
        assert [p["score"] for p in today["overview"]["trend"]] == [0, None]


def test_contribution_is_normalized_and_excludes_empty_categories():
    k = kpi(dict(ok=3, rated=4), [])
    assert k["items"]["task"]["points"] == k["score"] == 7.5
    assert k["items"]["risk"]["points"] is None
