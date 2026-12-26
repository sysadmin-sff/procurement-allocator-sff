"""Writer-side audit and common field vocabulary (ADR-0093)."""

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import Depends, Request
from sqlalchemy import event, inspect, select, update

from app.core.database import SessionLocal, get_db
from app.gantt.access import require_gantt_edit
from app.gantt.config import SHIFT_KINDS, GanttFieldIds, shift_blocks
from app.gantt.models import (
    GanttCrew,
    GanttCrewBinding,
    GanttHistory,
    GanttSection,
    GanttSettingsRow,
    GanttStatusGroup,
    GanttStatusGroupMember,
)
from app.gantt.rules import _Values

COMMENTS = {"permit": 753239, "mount": 770811, "concrete": 533647}
WORKS = {
    "mount": "Монтаж",
    "concrete": "Бетон",
    "dop_concrete": "Доп. бетон",
    **{f"dop_mount{i}": f"Доп. монтаж {i}" for i in range(1, 4)},
    **{f"shift_mount{i}": f"Перенос монтажа {i}" for i in (1, 2)},
    **{f"shift_concrete{i}": f"Перенос бетона {i}" for i in (1, 2)},
    "deal": "Сделка",
}


def catalog(f):
    fields = {}

    def add(work, day, days, crew):
        fields[day] = (work, "date", "Начало")
        fields[days] = (work, "days", "Дней")
        fields[crew] = (work, "crew", "Бригада")

    add("mount", f.mount_plan, f.mount_days, f.crew)
    add("concrete", f.concrete_start, f.concrete_days, f.concrete_partner)
    add("dop_concrete", f.dop_concrete_date, f.dop_concrete_days, f.dop_concrete_partner)
    for i in range(3):
        add(f"dop_mount{i + 1}", f.dop_date[i], f.dop_days[i], f.dop_crew[i])
        fields[f.dop_comment[i]] = (f"dop_mount{i + 1}", "comment", "Комментарий")
    fields[f.dop_concrete_comment] = ("dop_concrete", "comment", "Комментарий")
    for kind in SHIFT_KINDS:
        for seq, block in enumerate(shift_blocks(f, kind), 1):
            key = f"{kind}{seq}"
            fields[block.date] = (key, "date", "Начало")
            fields[block.days] = (key, "days", "Дней")
            fields[block.comment] = (key, "comment", "Комментарий")
    for key, label in zip(COMMENTS, ["Permit", "монтаж", "бетон"], strict=True):
        fields[COMMENTS[key]] = ("deal", "comment", "Комментарий · " + label)
    fields[f.mount_fact] = ("mount", "fact", "Факт")
    fields[f.mount_status] = ("mount", "status", "Статус")
    fields[f.concrete_status] = ("concrete", "status", "Статус")
    fields[f.materials_status] = ("deal", "status", "Материалы")
    return fields


FIELDS = catalog(GanttFieldIds())


def change(fid, before, after, old_id=None, new_id=None):
    work, kind, label = FIELDS[fid]
    if kind == "comment":
        before, after = ("Есть" if before else None), ("Есть" if after else None)
        label += " · " + ("добавлен" if not before else "изменён" if after else "очищен")
    return dict(
        field=fid,
        work=WORKS[work],
        kind=kind,
        label=label,
        before=before,
        after=after,
        old_id=old_id,
        new_id=new_id,
    )


def local(user, changes, deal=None):
    return GanttHistory(
        id=str(uuid4()),
        at=datetime.now(timezone.utc),
        actor=f"user:{user.id}",
        name=user.name or user.email,
        changes=changes,
        lead_id=deal.lead_id if deal else None,
        number=deal.deal_number if deal else None,
        source="gantt",
        state="pending" if deal else "ok",
    )


class Attempt:
    """Commit before the HTTP request without releasing the deal lock."""

    def __init__(self, db, user, deal):
        self.db, self.user, self.deal = db, user, deal
        self.id = None

    def start(self, lead, patch):
        values = _Values(lead)
        changes = []
        for item in patch:
            fid = item["field_id"]
            kind = FIELDS[fid][1]
            new = (item["values"] or [{}])[0]
            if kind == "crew":
                old, old_id = values.select(fid)
                new_id = new["enum_id"]
                name = self.db.scalar(
                    select(GanttCrewBinding.amo_label).where(
                        GanttCrewBinding.field_id == fid, GanttCrewBinding.enum_id == new_id
                    )
                )
                changes.append(change(fid, old, name or str(new_id), old_id, new_id))
            elif kind == "date":
                new_day = _Values({"custom_fields_values": [item]}).day(fid)
                old_day = values.day(fid)
                changes.append(change(fid, old_day.isoformat() if old_day else None, str(new_day)))
            else:
                changes.append(
                    change(
                        fid, str(values.raw(fid) or "") or None, str(new.get("value") or "") or None
                    )
                )
        row = local(self.user, changes, self.deal)
        self.id = row.id
        with SessionLocal.begin() as session:
            session.add(row)

    def confirm(self):
        if self.id:
            self.db.execute(
                update(GanttHistory).where(GanttHistory.id == self.id).values(state="ok")
            )

    def reject(self):
        if self.id:
            with SessionLocal.begin() as session:
                session.execute(
                    update(GanttHistory).where(GanttHistory.id == self.id).values(state="rejected")
                )


SETTINGS = {
    GanttCrew: "Бригада",
    GanttSection: "Секция",
    GanttStatusGroup: "Группа",
    GanttStatusGroupMember: "Статус",
    GanttSettingsRow: "Настройки",
}
LABELS = {
    "name": "Название",
    "bg": "Цвет фона",
    "fg": "Цвет текста",
    "hide_on_gantt": "Скрывать на графике",
    "show_in_legend": "Показывать в легенде",
    "status_label": "Название статуса",
    "sort": "Порядок",
    "hidden": "Скрыта",
    "section_id": "Секция",
    "group_id": "Группа",
    "show_overlaps": "Пересечения",
    "track_from": "Начало учёта",
    "no_concrete_values": "Без бетона",
    "needs_review": "Требует проверки",
}


def watch_settings(request: Request, user=Depends(require_gantt_edit), db=Depends(get_db)):
    if request.method == "GET":
        yield
        return
    changes = []

    def display(session, key, value):
        if isinstance(value, bool):
            return "Да" if value else "Нет"
        if key in ("section_id", "group_id") and value:
            model = GanttSection if key == "section_id" else GanttStatusGroup
            obj = session.get(model, value)
            if obj:
                return obj.name
        return str(value) if value is not None else None

    def collect(session, *_):
        for obj in list(session.new) + list(session.dirty) + list(session.deleted):
            if type(obj) not in SETTINGS:
                continue
            name = getattr(obj, "name", None) or getattr(obj, "status_label", "")
            title = (SETTINGS[type(obj)] + " " + name).strip()
            if obj in session.new or obj in session.deleted:
                if isinstance(obj, GanttStatusGroupMember):
                    title += " · " + str(display(session, "group_id", obj.group_id))
                pairs = [("Запись", None, title) if obj in session.new else ("Запись", title, None)]
            else:
                pairs = []
                for col in inspect(obj).mapper.column_attrs:
                    hist = inspect(obj).attrs[col.key].history
                    if col.key == "days_off" and hist.has_changes():
                        before = set(next(iter(hist.deleted), []))
                        after = set(next(iter(hist.added), []))
                        for day in sorted(before ^ after):
                            pairs.append(
                                (
                                    f"Выходной · {day}",
                                    "Да" if day in before else "Нет",
                                    "Да" if day in after else "Нет",
                                )
                            )
                    elif hist.has_changes():
                        pairs.append(
                            (
                                LABELS.get(col.key, col.key),
                                display(session, col.key, next(iter(hist.deleted), None)),
                                display(session, col.key, next(iter(hist.added), None)),
                            )
                        )
            for label, old, new in pairs:
                changes.append(
                    dict(
                        work=title,
                        kind="settings",
                        label=label,
                        before=str(old) if old is not None else None,
                        after=str(new) if new is not None else None,
                    )
                )

    def save(session):
        session.flush()
        if changes:
            session.add(local(user, changes.copy()))
            changes.clear()

    event.listen(db, "before_flush", collect)
    event.listen(db, "before_commit", save)
    try:
        yield
    finally:
        event.remove(db, "before_flush", collect)
        event.remove(db, "before_commit", save)
