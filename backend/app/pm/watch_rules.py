"""Read-only triage. Free text is matched locally, never returned or stored."""

import re
from datetime import timedelta

from app.gantt.config import GanttFieldIds
from app.gantt.rules import build_works, extract_deal

from .report import PEOPLE, day

FIELDS = GanttFieldIds()
WORK = {
    "mount": "Монтаж",
    "concrete": "Бетон",
    "dop_mount": "Доп. монтаж",
    "dop_concrete": "Доп. бетон",
}

STEPS = {
    "новая заявка": "Проверить передачу из продаж, объём работ и первый контакт с клиентом.",
    "отправить и согласовать скетч": "Сверить размеры и версию скетча, получить решение клиента.",
    "изготовить инженерный план": (
        "Проверить изменения инженера и согласование последней версии с клиентом."
    ),
    "проверить документы": "Уточнить комплект документов, согласование HOA и готовность к подаче.",
    "загрузить пермит": "Проверить выдачу и загрузку разрешения, затем передачу в монтаж.",
    "контроль статуса пермита": (
        "Сверить оставшиеся проверки округа и назначить дату следующего контроля."
    ),
    "работа с замечаниями": (
        "Сверить замечания, назначить исполнителя исправлений и проверить повторную подачу."
    ),
    "требуется закрывающая инспекция": (
        "Проверить условия записи, документы и номер заявки на финальную инспекцию."
    ),
    "инспекция заказана": "Уточнить дату визита и кто зафиксирует итог инспекции.",
    "инспекция не пройдена": (
        "Разобрать замечания инспектора, согласовать исправления и повторную проверку."
    ),
    "инспекция пройдена": "Сверить сертификат и остаточные работы перед закрытием.",
    "ждем клиента (wait-list)": (
        "Уточнить вопрос к клиенту, последний ответ и дату следующего контакта."
    ),
    "пермит одобрен": "Сверить выданный документ, готовность объекта и график бригады.",
    "подготовка к монтажу": "Проверить готовность объекта, поставку, бригаду и согласие клиента.",
    "выполнить бетон": "Проверить результат бетонных работ и готовность к следующему этапу.",
    "закупить и доставить материалы": "Сверить спецификацию, полноту поставки и срок приёмки.",
    "произвести монтаж": "Подтвердить доступ на объект, состав бригады и результат выезда.",
    "завершить монтаж": "Сверить остаточные работы, приёмку и необходимость инспекции.",
    "получить полную оплату": "Сверить зачисление и остаток с бухгалтерией до напоминания клиенту.",
    "рекламация": "Проверить, устранён ли дефект. Уточнить дату выезда и следующей обратной связи.",
    "change order": "Сверить утверждённый объём, подписи и влияние изменения на график.",
}
TOPICS = [
    ("COI", r"\bcoi\b"),
    ("NOC", r"\bnoc\b"),
    ("HOA", r"\bhoa\b"),
    ("повторная подача", r"resubmittal required|заново подаваться|повторн\w* подач"),
    ("Drainage", r"drainage"),
    ("геодезия", r"survey|серве[йе]р"),
    ("перевод", r"\bwire\b|stripe"),
    ("замер", r"замер"),
    ("инженерный план", r"инженер|инж\.? план"),
    ("освещение", r"освещен"),
    ("протечка", r"протеч|\bлики?\b"),
    ("вентилятор", r"fan beam|ceiling fan"),
    ("материалы", r"доставк|материал"),
    ("подпись", r"подпис"),
    ("бригада", r"бригад"),
    ("оплата", r"оплат|платеж"),
    ("инспекция", r"инспекц"),
    ("пермит", r"пермит"),
    ("бетон", r"бетон|залити"),
    ("скетч", r"скетч"),
    ("связь с клиентом", r"связаться|позвонить|звонок"),
]


def topics(text):
    return [title for title, pattern in TOPICS if re.search(pattern, text, re.I)]


def analyze(lead, pipe, stage, entry, tasks, moves, notes, today):
    snap = extract_deal(lead, FIELDS)
    stagekey = stage.strip().lower().replace("ё", "е")
    works = sorted(
        (
            w
            for w in build_works(lead, FIELDS, ["Не делаем"])
            if w.start_date and w.start_date >= today
        ),
        key=lambda w: w.start_date,
    )
    schedule = [
        f"{WORK[w.kind]} {w.start_date:%d.%m.%y}" + (" · нет бригады" if not w.crew_label else "")
        for w in works
    ]
    opened = sorted(
        (t for t in tasks if not t["is_completed"]),
        key=lambda t: (t.get("complete_till") or 0, t["id"]),
    )
    deadlines = {str(t["id"]): t.get("complete_till") or 0 for t in opened}
    due = [day(v) for v in deadlines.values() if v]
    old = sum(d < today for d in due)
    has_next = any(d >= today for d in due)
    repeated = max((moves.get(t["id"], 0) for t in opened), default=0)
    labels = topics(" ".join(t.get("text") or "" for t in opened))[:6]
    evidence = []
    appointment = False
    for n in sorted(notes, key=lambda n: n["created_at"], reverse=True)[:2]:
        dt = day(n["created_at"])
        text = n["params"].get("text") or ""
        found = topics(text)
        if (
            "замер" in found
            and (today - dt).days <= 2
            and re.search(rf"(?<!\d)0?{today.day}[./]0?{today.month}(?!\d)", text)
        ):
            appointment = True
        if found:
            evidence.append(f"{dt:%d.%m} · " + ", ".join(found[:4]))
    flags = []
    urgent = False
    if appointment:
        flags.append("В заметке упомянут замер на сегодня")
        urgent = True
    if works:
        left = (works[0].start_date - today).days
        if left <= 4:
            urgent = True
            flags.append("Выезд в ближайшие 4 дня или сегодня")
        if left <= 14 and any(not w.crew_label for w in works if (w.start_date - today).days <= 14):
            flags.append("Ближайшие работы без указанной бригады")
        if left <= 14 and stagekey in {
            "контроль статуса пермита",
            "работа с замечаниями",
            "загрузить пермит",
            "проверить документы",
        }:
            flags.append("Проверить разрешение до выезда")
            urgent = True
        if left <= 14 and snap.materials_status in (
            "Не заказано",
            "Нужно просчитать",
            "Частично доставлено",
        ):
            flags.append("Проверить срок поставки")
        if any(
            w.kind == "concrete"
            and w.days
            and any(
                w.start_date <= u.start_date < w.start_date + timedelta(days=w.days)
                and u.kind == "mount"
                for u in works
            )
            for w in works
        ):
            flags.append("Даты бетона и монтажа пересекаются")
    if stagekey == "требуется закрывающая инспекция" and any("COI" in x for x in evidence):
        flags.append("Проверить COI перед записью")
        urgent = True
    if stagekey == "получить полную оплату" and snap.mount_status == "Рекламация":
        flags.append("В статусе монтажа указана рекламация")
    if stagekey == "получить полную оплату" and any("перевод" in x for x in evidence):
        flags.append("В заметках упомянут платёж · нужна сверка")
    if works and stagekey == "ждем клиента (wait-list)" and left <= 14:
        flags.append("В графике есть работы, но сделка ещё ждёт клиента")
    if not due:
        flags.append("Нет открытого срока по сделке")
    elif not has_next:
        flags.append("Все сроки до сегодняшнего дня")
    elif old:
        flags.append("Есть прошлые и новые сроки")
    if repeated >= 10:
        flags.append("10+ продлений одной задачи за 30 дней")
    if stagekey not in STEPS:
        flags.append("Проверить требования этапа")
    action = STEPS.get(stagekey, "Проверить результат этапа, ответственного и следующий срок.")
    if "рекламация" == stagekey and "протечка" in str(evidence):
        action = "Проверить актуальность протечки, наличие фото и дату осмотра. " + action
    if "NOC" in labels or any("NOC" in x for x in evidence):
        action += " Сверить принятие NOC."
    if "HOA" in labels:
        action += " Проверить решение HOA."
    if any("Drainage" in x for x in evidence):
        action += " Уточнить статус Drainage."
    if works and "Даты бетона и монтажа пересекаются" in flags:
        action += " Проверить последовательность работ с бригадами."
    if "Проверить срок поставки" in flags:
        action += " Подтвердить комплектность и дату поставки."
    if appointment:
        action = "Проверить время замера, подтверждение клиента и назначение замерщика. " + action
    if not has_next:
        action += " Если вопрос ещё открыт, определить исполнителя и следующий срок."
    if any("COI" in x for x in evidence) and "инспекц" in stagekey:
        action = "Проверить получение и принятие COI. " + action
    if works and (works[0].start_date - today).days <= 14:
        action += f" Сверить готовность к работам {works[0].start_date:%d.%m}."
    return dict(
        id=lead["id"],
        number=snap.deal_number or str(lead["id"]),
        pm=PEOPLE[lead["responsible_user_id"]],
        pipe=pipe,
        stage=stage,
        entry=day(entry).isoformat() if entry else None,
        schedule=schedule,
        materials=snap.materials_status,
        deadlines=deadlines,
        opened=len(opened),
        old=old,
        onlyOld=bool(old and not has_next),
        next=min((d.isoformat() for d in due if d >= today), default=None),
        earliest=min((d.isoformat() for d in due), default=None),
        repeats=repeated,
        topics=labels,
        evidence=evidence,
        flags=flags,
        action=action,
        priority=1 if urgent else 2 if flags else 3,
    )
