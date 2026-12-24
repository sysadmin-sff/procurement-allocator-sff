import json

import pytest

from app.pm import ai_review as ai
from app.pm import observer, store

from .test_observer import sample


def test_excerpts_only():
    assert not ai.clean("Email: somebody@example.com")
    assert not ai.clean("номер карты 4111111111111111")
    for value in ("+1 (234) 555-0021", "123 Main Street", "https://example.com/id", "123.456.7890"):
        assert value not in ai.clean("запрос " + value)
    assert ai.clean("Контроль 26.12 в 10:00") == "Контроль 26.12 в 10:00"
    packet = ai.context(
        sample(123456789),
        [],
        {},
        [],
        [
            dict(created_at=123, note_type=kind, created_by=1, params=dict(text=title))
            for kind, title in [
                ("common", "Нужна инспекция"),
                ("sms_in", "private"),
                ("common", "SMS private"),
                ("mail", "private"),
            ]
        ],
    )
    context = json.dumps(packet["facts"], ensure_ascii=False)
    assert "Нужна инспекция" in context
    assert "private" not in context and "123456789" not in context


def test_fixed_scope_and_validated_evidence(tmp_path):
    assert len(ai.IDS) == 10
    i = next(iter(ai.IDS))
    packet = dict(
        lead=i,
        facts=[["S1", "Частный текст"], ["S2", "Подробности"]],
        sources={"S1": "График", "S2": "Задача"},
    )
    answer = ai.Review(
        evidence="Факт",
        uncertainty="Вопрос",
        step="Проверить",
        check="Результат",
        refs=["S1", "S2"],
    )

    def fail(_):
        pytest.fail("Unexpected request")

    with store.connect(tmp_path / "test.db") as db:
        db.execute(
            "INSERT INTO pm_observation VALUES (?,?,?)",
            (ai.PILOT, 123, json.dumps([sample(i), sample(1)])),
        )
        with pytest.raises(ValueError):
            ai.save_review(db, {**packet, "lead": 1}, fail)
        with pytest.raises(ValueError):
            ai.save_review(db, packet, lambda _: answer.model_copy(update={"refs": ["S2", "S4"]}))
        assert ai.save_review(db, packet, lambda _: answer)
        assert not ai.save_review(db, packet, fail)
        v = observer.view(db)
        assert v["groups"]["team"]["ai"] == 1
        assert "Частный текст" not in str(v)
        assert next(x for x in v["rows"] if x["id"] == i)["ai"]["sources"] == ["График", "Задача"]
        db.execute("DELETE FROM pm_observation")
        assert not db.execute("SELECT 1 FROM pm_ai_review").fetchone()
