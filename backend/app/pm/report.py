"""All PM scoring, assignments and time conversions are performed here."""

from datetime import datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
PEOPLE = {10219178: "Jackie", 10640566: "Robert"}
LABELS = {"ok": "В срок", "late": "С опозданием", "open": "Просрочено", "empty": "Без результата"}


LABELS.update(pending="Остаток дня", review="На проверке")
WEIGHTS = {"deal": 4, "task": 3, "response": 2, "risk": 1}


def day(t):
    return datetime.fromtimestamp(t, ET).date()


def midnight(d):
    return int(datetime.combine(d, time.min, ET).timestamp())


def interval(start, end, since, until):
    low, high = day(start), day(end - 1)
    a, b = since or low, until or high
    if not low <= a <= b <= high:
        raise ValueError("Период вне среза")
    return (
        max(start, midnight(a)),
        min(end, midnight(b + timedelta(days=1))),
        dict(
            min=low.isoformat(),
            max=high.isoformat(),
            since=a.isoformat(),
            until=b.isoformat(),
            week=max(low, high - timedelta(days=6)).isoformat(),
        ),
    )


def kpi(group, cases):
    items = {}
    weighted = Decimal(0)
    weight = 0
    for kind, w in WEIGHTS.items():
        sample = [x for x in cases if x["kind"] == kind and x["action"] != "undo"]
        ok, total = (
            (group["ok"], group["rated"])
            if kind == "task"
            else (sum(x["action"] == "accept" for x in sample), len(sample))
        )
        items[kind] = dict(ok=ok, total=total, weight=w, score=percent(ok, total))
        if total:
            weighted += Decimal(ok * w) / total
            weight += w
    score = (
        float((10 * weighted / weight).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
        if weight
        else None
    )
    for item in items.values():
        item["points"] = (
            float(
                (Decimal(10 * item["weight"] * item["ok"]) / (weight * item["total"])).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
            )
            if item["total"]
            else None
        )
    return dict(
        score=score,
        size=sum(x["total"] for x in items.values()),
        items=items,
        coverage=sum(bool(x["total"]) for x in items.values()),
    )


def stamp(t):
    return datetime.fromtimestamp(t, ET).strftime("%d.%m.%Y %H:%M") if t else None


def percent(n, d):
    if not d:
        return None
    return float((Decimal(n) * 100 / d).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def describe(t, end, decisions=None):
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
    extensions = [x for x in changes if day(x[4]) > day(x[3])]
    base = extensions[0][3] if extensions else latest
    key = (
        str(t["id"]) + "/" + ",".join(f"{x[1]}-{x[3]}-{x[4]}" for x in changes)
        if extensions
        else None
    )
    decision = (decisions or {}).get(key)
    action = decision["action"] if decision else "undo"
    due = latest if action == "accept" else min(base, latest)
    limit = midnight(day(due) + timedelta(days=1))
    owner = at(transfers, t["owner"], min(due, end - 1))
    if due >= end:
        state = "pending"
    elif done and done < limit and result and t["result"] and result < limit:
        state = "ok"
    elif key and action == "undo":
        state = "review"
    elif t["created"] > due and day(t["created"]) > day(due):
        state = "review"
    elif end < limit:
        state = "pending"
    elif not done:
        state = "open"
    elif done >= limit:
        state = "late"
    else:
        state = "empty"
    row.update(
        day=stamp(due),
        moveKey=key,
        decision=decision,
        dayInfo=dict(
            pm=PEOPLE.get(owner),
            due=due,
            state=state,
            other=bool(closed and owner != closed[2]),
            before=t["created"] > due,
        ),
    )
    return row


def summary(rows, mode):
    details = [x[mode + "Info"] for x in rows]
    counts = {k: sum(d["state"] == k for d in details) for k in LABELS}
    total = len(details)
    rated = total - counts["review"] - counts["pending"]
    return dict(
        **counts,
        rated=rated,
        total=total,
        score=percent(counts["ok"], rated),
        bars=[percent(counts[k], total) or 0 for k in LABELS],
        moved=sum(bool(x["changes"]) for x in rows),
        past=sum(bool(x["past"]) for x in rows),
        other=sum(d["other"] for d in details),
        before=sum(d["before"] for d in details),
        personal=sum(d["state"] == "ok" and not d["other"] for d in details),
        closed=sum(bool(x["closed"]) for x in rows),
    )


ACTIVITY_FIELDS = {
    "call": (
        "internal",
        "external",
        "unknown",
        "connected",
        "accepted",
        "missed",
        "voicemail",
        "otherInbound",
    ),
    "sms": ("delivered", "failed", "unconfirmed"),
}


def activity(users, k, start, end, narrowed):
    daily = [x.get("daily", {}).get(k) for x in users]
    if any(v is None for v in daily):
        if narrowed or not all(k in x for x in users):
            return None
        return {
            f: sum(x[k][f] for x in users)
            for f in users[0][k]
            if f in ("total", "incoming", "outgoing")
        }
    low, high = day(start).isoformat(), day(end - 1).isoformat()
    items = [item for v in daily for dt, item in v.items() if low <= dt <= high]
    keys = ["total"] if k == "calendar" else ["total", "incoming", "outgoing"]
    detailed = k in ACTIVITY_FIELDS and all(x.get(k, {}).get("detailed") for x in users)
    if detailed:
        keys.extend(ACTIVITY_FIELDS[k])
    counts = {key: sum(item.get(key, 0) for item in items) for key in keys}
    if detailed:
        counts["uniqueNumbers"] = len({peer for item in items for peer in item.get("peers", [])})
    return counts


def report(start, end, tasks, channels, missing, *, narrowed=False, decisions=None, cases=()):
    def included(info, mode):
        due = info["due"]
        return (
            info["pm"]
            and start <= due
            and (
                due < end
                or (mode == "day" and day(due) == day(end - 1) and info["state"] == "pending")
            )
        )

    rows = []
    for task in tasks:
        if task["created"] >= end:
            continue
        d = describe(task, end, decisions)
        if not d:
            missing += 1
        elif any(included(d[m + "Info"], m) for m in ("day", "first", "last")):
            rows.append(d)
    panels = {}
    for mode in ("day", "first", "last"):
        panels[mode] = {}
        for pm in ["team", *PEOPLE.values()]:
            group = [
                x
                for x in rows
                if included(info := x[mode + "Info"], mode) and (pm == "team" or pm == info["pm"])
            ]
            group.sort(
                key=lambda x: (
                    x[mode + "Info"]["state"] != "open",
                    -x[mode + "Info"]["due"],
                    x["id"],
                )
            )
            panels[mode][pm] = dict(**summary(group, mode), ids=[x["id"] for x in group])
    for pm, group in panels["day"].items():
        group["kpi"] = kpi(group, [x for x in cases if pm in ("team", x["pm"])])
    work = {}
    for pm in ["team", *PEOPLE.values()]:
        users = [channels.get(str(i), {}) for i, name in PEOPLE.items() if pm in ("team", name)]
        work[pm] = {}
        for k in ("call", "sms", "gmail", "calendar"):
            values = activity(users, k, start, end, narrowed)
            if values is not None:
                work[pm][k] = values
    return dict(
        start=stamp(start),
        end=stamp(end),
        rows={x["id"]: x for x in rows},
        panels=panels,
        work=work,
        missing=missing,
        labels=LABELS,
    )
