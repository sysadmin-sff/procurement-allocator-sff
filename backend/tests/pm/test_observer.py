from datetime import date, timedelta

from app.pm import observer, store
from app.pm.report import midnight
from app.pm.watch_rules import analyze

D = date(2026, 12, 24)
AT = midnight(D) + 7 * 3600


def sample(i=1):
    lead = dict(
        id=i,
        responsible_user_id=10219178,
        custom_fields_values=[dict(field_id=603389, values=[dict(value=AT + 86400)])],
    )
    tasks = [
        dict(id=8, is_completed=False, text="Детали NOC не публикуем", complete_till=AT - 86400)
    ]
    return analyze(lead, "Монтаж", "выполнить бетон", AT, tasks, {8: 12}, [], D)


def test_first_retry_history_and_skip(tmp_path):
    path = tmp_path / "test.db"
    calls = []

    def reader(today):
        calls.append(today)
        return [sample()]

    observer.observe(AT - 3600, path, reader)
    observer.observe(AT - 1800, path, reader)
    observer.observe(AT, path, reader)
    observer.observe(AT + 900, path, reader)
    assert calls == [D, D]
    observer.observe(AT + 86400, path, lambda _: 1 / 0)
    with store.connect(path) as db:
        v = observer.view(db)
        assert v["failed"] and v["previous"] is None
        assert "не публикуем" not in str(v)
        assert v["groups"]["team"]["urgent"] == 1
        assert v["groups"]["Jackie"]["old"] == 1
        assert v["groups"]["team"]["repeated"] == 1
        assert not v["rows"][0].get("deadlines")
    observer.observe(AT + 86400 + 900, path, lambda _: [sample(2)])
    with store.connect(path) as db:
        v = observer.view(db)
        assert v["previous"] and not v["failed"]
        assert v["groups"]["team"]["new"] == 1
        assert v["left"][0]["id"] == 1
        assert observer.view(db, D)["previous"] is None
    observer.observe(AT + 86400 * 3, path, reader)
    with store.connect(path) as db:
        assert not observer.view(db)["previous"]
    observer.observe(AT + 86400 * 35, path, reader)
    with store.connect(path) as db:
        assert D.isoformat() not in observer.view(db)["dates"]


def test_compare_changed_and_same():
    new = sample()
    new.update(pm="Robert", stage="Монтаж", priority=2)
    assert observer.compare([new], [sample()]) == []
    assert new["delta"] == "changed" and len(new["changes"]) == 3
    row = sample()
    observer.compare([row], [sample()])
    assert row["delta"] == "same"
    assert observer.compare([], [sample()])[0]["id"] == 1


def test_florida_dst_and_empty_day(tmp_path):
    path = tmp_path / "test.db"
    d = date(2026, 3, 8)

    def run(date, hour):
        observer.observe(midnight(date) + hour * 3600, path, lambda _: [])

    run(d - timedelta(days=1), 7)
    run(d, 5)
    with store.connect(path) as db:
        assert len(observer.view(db)["dates"]) == 1
    run(d, 6)
    with store.connect(path) as db:
        assert observer.view(db)["previous"]
        assert observer.view(db)["groups"]["team"]["total"] == 0


def test_read_only_all_pipelines():
    class Client:
        def get_object(self, path):
            if path == "/account":
                return {"id": 32002014}
            return {
                "_embedded": {
                    "pipelines": [
                        {
                            "name": "Документы",
                            "id": 10,
                            "_embedded": {"statuses": [{"name": "Новая заявка", "id": 33}]},
                        }
                    ]
                }
            }

        def iter_pages(self, path, key, params):
            if path == "/leads":
                yield [
                    dict(id=i, pipeline_id=10, status_id=status, responsible_user_id=10640566)
                    for i, status in [(1, 33), (2, 142), (3, 143)]
                ]
            elif path.endswith("notes"):
                yield [
                    dict(
                        note_type="common",
                        created_at=AT,
                        created_by=1,
                        params={"text": "Замер 24.12 в 10 утра"},
                    )
                ]
            else:
                yield []

    rows = observer.collect(Client(), D)
    assert len(rows) == 1 and rows[0]["pm"] == "Robert" and rows[0]["priority"] == 1
    assert "10 утра" not in str(rows)
