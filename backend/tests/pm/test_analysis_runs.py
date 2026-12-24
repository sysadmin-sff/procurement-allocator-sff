import json

from app.pm import analysis_runs as runs
from app.pm import store

from .test_observer import AT, sample


def test_cohort_history_and_failures(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB", tmp_path / "db")

    def launch(last, ids, fail=None):
        with store.connect(store.DB) as db:
            n = runs.start(db, last)
        with store.connect(store.DB) as db:
            assert runs.start(db, n) is None

        def ask(packet, prev, at):
            if packet["lead"] == fail:
                raise ValueError()
            return dict(step=str(n))

        runs.process(n, lambda: [(sample(i), dict(lead=i, facts=["private"])) for i in ids], ask)
        with store.connect(store.DB) as db:
            return runs.view(db)

    with store.connect(store.DB) as db:
        db.execute("INSERT INTO pm_observation VALUES('pilot',?,'[]')", (AT,))
        db.execute(
            "INSERT INTO pm_ai_review VALUES('pilot',1,?,?)", (AT, json.dumps(dict(step="pilot")))
        )
    a = launch(0, [1, 2])
    assert a["cards"][0]["previous"]["pilot"]
    assert a["groups"]["team"]["first"] == 1
    assert "private" not in str(a)
    b = launch(1, [1, 3], 1)
    assert b["current"]["state"] == "partial"
    assert b["left"][0]["id"] == 2 and b["groups"]["Jackie"]["entered"] == 1
    c = launch(2, [1, 3])
    assert c["groups"]["team"]["compared"] == 2
    assert c["cards"][0]["previous"]["answer"]["step"] == "1"
    with store.connect(store.DB) as db:
        assert runs.view(db, 1)["cards"] == a["cards"]
    with store.connect(store.DB) as db:
        assert runs.start(db, 1) is None
