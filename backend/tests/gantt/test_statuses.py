"""Status → colour group (design §6.2)."""

import uuid

from app.gantt.statuses import GroupDef, resolve_group


def group(name, sort, role="normal", members=(), hide=False):
    return GroupDef(
        id=uuid.uuid4(),
        name=name,
        bg="#000000",
        fg="#FFFFFF",
        sort=sort,
        role=role,
        hide_on_gantt=hide,
        show_in_legend=True,
        members=frozenset(members),
    )


ASSIGNED = group("Назначено", 1, members={"утвержден", "завершен"})
DOP = group("Доп. работы", 2, members={"доп работы"})
HIDDEN = group("Не показывать", 3, members={"не делаем"}, hide=True)
EMPTY = group("Без статуса", 7, role="empty")
OTHER = group("Прочее", 8, role="other")
GROUPS = [OTHER, HIDDEN, EMPTY, DOP, ASSIGNED]


def test_group_resolution():
    assert resolve_group("Утверждён", GROUPS) is ASSIGNED
    assert resolve_group("  утвержден ", GROUPS) is ASSIGNED


def test_empty_status_group():
    assert resolve_group(None, GROUPS) is EMPTY
    assert resolve_group("  ", GROUPS) is EMPTY


def test_unknown_status_other():
    assert resolve_group("Инспекция не пройдена", GROUPS) is OTHER


def test_dop_status_group():
    assert resolve_group("Доп работы", GROUPS) is DOP


def test_hidden_group():
    assert resolve_group("Не делаем", GROUPS).hide_on_gantt is True


def test_first_group_by_sort_wins():
    later = group("Дубль", 5, members={"утвержден"})
    assert resolve_group("Утвержден", [later, ASSIGNED, EMPTY, OTHER]) is ASSIGNED
