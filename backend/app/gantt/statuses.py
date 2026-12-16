"""Status → colour group (design §6.2)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from app.gantt.rules import norm_text


@dataclass(frozen=True)
class GroupDef:
    id: uuid.UUID
    name: str
    bg: str
    fg: str
    sort: int
    role: str
    """normal | empty (no status) | other (a status in no group)."""
    hide_on_gantt: bool
    show_in_legend: bool
    members: frozenset[str]
    """Normalised status texts (`norm_text`)."""


def resolve_group(status_text: str | None, groups: Sequence[GroupDef]) -> GroupDef:
    ordered = sorted(groups, key=lambda group: group.sort)
    key = norm_text(status_text)
    if not key:
        return next(group for group in ordered if group.role == "empty")
    for group in ordered:
        if group.role == "normal" and key in group.members:
            return group
    return next(group for group in ordered if group.role == "other")
