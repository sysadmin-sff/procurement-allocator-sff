"""All PM scoring, assignments and time conversions are performed here."""

from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
PEOPLE = {10219178: "Jackie", 10640566: "Robert"}
LABELS = {"ok": "В срок", "late": "С опозданием", "open": "Просрочено", "empty": "Без результата"}


def stamp(t):
    return datetime.fromtimestamp(t, ET).strftime("%d.%m.%Y %H:%M") if t else None


def percent(n, d):
    if not d:
        return None
    return float((Decimal(n) * 100 / d).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def describe(t, end):
    def events(kind):
        return [x for x in t["history"] if x[0] == kind]

    moves = events("task_deadline_changed")
    transfers = events("entity_responsible_changed")

    def at(log, value, instant):
        return next((x[3] for x in log if x[1] > instant), value)

    def coherent(log, last):
        return all(
            x[3] and x[4] == (log[i + 1][3] if i + 1 < len(log) else last)
            for i, x in enumerate(log)
        )

    if not coherent(moves, t["due"]) or not coherent(transfers, t["owner"]):
        return None
    finished = events("task_completed")
    if t["closed"] != bool(finished) or len(finished) > 1:
        return None
    closed = next((x for x in finished if x[1] < end), None)
    done = closed[1] if closed else None
    original = moves[0][3] if moves else t["due"]
    latest = at(moves, t["due"], end - 1)
    result = next((x[1] for x in events("task_result_added") if x[1] < end), None)
    changes = [x for x in moves if x[1] < end]

    def person(uid):
        return PEOPLE.get(uid, "Другой сотрудник" if uid else "Система")

    row = dict(
        id=t["id"],
        kind=t["kind"],
        entity=t["entity"],
        entityId=t["entity_id"],
        created=stamp(t["created"]),
        closed=stamp(done),
        result=stamp(result) if t["result"] else None,
        actor=person(closed[2]) if closed else None,
        first=stamp(original),
        last=stamp(latest),
        changes=len(changes),
        past=sum(x[1] > x[3] and x[4] > x[3] for x in changes),
        moves=[[stamp(x[1]), person(x[2]), stamp(x[3]), stamp(x[4])] for x in changes],
        transfers=[[stamp(x[1]), person(x[3]), person(x[4])] for x in transfers if x[1] < end],
    )
    for mode, due in (("first", original), ("last", latest)):
        owner = at(transfers, t["owner"], due)
        state = "open"
        if done:
            state = (
                "late"
                if done > due
                else ("ok" if t["result"] and result and result <= due else "empty")
            )
        row[mode + "Info"] = dict(
            pm=PEOPLE.get(owner),
            due=due,
            state=state,
            other=bool(closed and owner != closed[2]),
            before=t["created"] > due,
        )
    return row


def summary(rows, mode):
    details = [x[mode + "Info"] for x in rows]
    counts = {k: sum(d["state"] == k for d in details) for k in LABELS}
    total = len(details)
    return dict(
        **counts,
        total=total,
        score=percent(counts["ok"], total),
        bars=[percent(counts[k], total) or 0 for k in LABELS],
        moved=sum(bool(x["changes"]) for x in rows),
        past=sum(bool(x["past"]) for x in rows),
        other=sum(d["other"] for d in details),
        before=sum(d["before"] for d in details),
        personal=sum(d["state"] == "ok" and not d["other"] for d in details),
        closed=sum(bool(x["closed"]) for x in rows),
    )


def report(start, end, tasks, channels, missing):
    rows = []
    for task in tasks:
        d = describe(task, end)
        if not d:
            missing += 1
        elif any(
            start <= d[m + "Info"]["due"] < end and d[m + "Info"]["pm"] for m in ("first", "last")
        ):
            rows.append(d)
    panels = {}
    for mode in ("first", "last"):
        panels[mode] = {}
        for pm in ["team", *PEOPLE.values()]:
            group = [
                x
                for x in rows
                if (info := x[mode + "Info"])["pm"]
                and start <= info["due"] < end
                and (pm == "team" or pm == info["pm"])
            ]
            group.sort(
                key=lambda x: (
                    x[mode + "Info"]["state"] != "open",
                    -x[mode + "Info"]["due"],
                    x["id"],
                )
            )
            panels[mode][pm] = dict(**summary(group, mode), ids=[x["id"] for x in group])
    work = {}
    for pm in ["team", *PEOPLE.values()]:
        users = [channels.get(str(i), {}) for i, name in PEOPLE.items() if pm in ("team", name)]
        work[pm] = {}
        for k in ("call", "sms", "calendar", "gmail"):
            if all(k in x for x in users):
                work[pm][k] = {f: sum(x[k][f] for x in users) for f in users[0][k]}
    return dict(
        start=stamp(start),
        end=stamp(end),
        rows={x["id"]: x for x in rows},
        panels=panels,
        work=work,
        missing=missing,
        labels=LABELS,
    )
