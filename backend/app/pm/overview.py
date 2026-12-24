"""Management view of the existing PM snapshot (ADR-0100)."""

import json
from collections import defaultdict
from datetime import date, timedelta

from .report import day, kpi, midnight, report, stamp, summary


def history(source, pm, cases, start, end):
    by_date = defaultdict(list)
    manual = defaultdict(list)
    for i in source["panels"]["day"][pm]["ids"]:
        row = source["rows"][i]
        by_date[day(row["dayInfo"]["due"])].append(row)
    for item in cases:
        if pm in ("team", item["pm"]):
            manual[date.fromisoformat(item["due"])].append(item)
    result = []
    while start <= end:
        score = kpi(summary(by_date[start], "day"), manual[start])
        if start.weekday() < 5 or score["size"]:
            result.append(dict(date=start.isoformat(), score=score["score"], size=score["size"]))
        start += timedelta(days=1)
    return result


def overview(db, view, tasks, moves, cases, end):
    p = view["period"]
    first, last = map(date.fromisoformat, (p["since"], p["until"]))
    source = view
    if first == last:
        first = max(date.fromisoformat(p["min"]), last - timedelta(days=13))
        if first < last:
            source = report(midnight(first), end, tasks, {}, 0, decisions=moves)
    obs = db.execute("SELECT at,payload FROM pm_observation WHERE day=?", (p["until"],)).fetchone()
    leads = json.loads(obs[1]) if obs else []
    view["observed"] = stamp(obs[0]) if obs else None
    for pm, g in view["panels"]["day"].items():
        deals = [
            {
                k: r.get(k)
                for k in (
                    "id",
                    "pm",
                    "number",
                    "stage",
                    "pipe",
                    "priority",
                    "flags",
                    "next",
                    "action",
                    "schedule",
                )
            }
            for r in leads
            if pm in ("team", r["pm"])
        ]
        deals.sort(key=lambda r: (r["priority"], r["next"] or "", r["id"]))
        group = {r["id"]: r for r in deals}
        risks = {}
        for r in deals:
            if r["priority"] <= 2:
                risks[("leads", r["id"])] = dict(lead=r["id"], rank=0 if r["priority"] == 1 else 2)
        deviations = []
        events = []
        for i in g["ids"]:
            t = view["rows"][i]
            state = t["dayInfo"]["state"]
            key = (t["entity"], t["entityId"]) if t["entity"] == "leads" else ("task", i)
            if state in ("late", "open", "empty"):
                deviations.append(i)
            if state not in ("pending", "ok") or t["dayInfo"]["other"]:
                rank = {"open": 1, "review": 3}.get(state, 4)
                if key not in risks or rank < risks[key]["rank"]:
                    risks[key] = dict(
                        task=i,
                        rank=rank,
                        lead=key[1] if key[0] == "leads" and key[1] in group else None,
                    )
            for at, what in [
                (t["created"], "Создана"),
                (t["closed"], "Закрыта"),
                *((m[0], "Перенос") for m in t["moves"]),
            ]:
                if at:
                    iso = at[6:10] + "-" + at[3:5] + "-" + at[:2]
                    if p["since"] <= iso <= p["until"]:
                        events.append(dict(at=at, task=i, label=what, sort=iso + at[10:]))
        events.sort(key=lambda e: e["sort"], reverse=True)
        manual = [x for x in view["cases"] if pm in ("team", x["pm"]) and x["action"] == "reject"]
        g["overview"] = dict(
            trend=history(source, pm, cases, first, last),
            deals=deals if obs else None,
            active=len(deals) if obs else None,
            planned=sum(bool(r["next"]) for r in deals) if obs else None,
            attention=sorted(risks.values(), key=lambda x: x["rank"]),
            count=len(risks),
            deviations=deviations,
            rejected=manual,
            violations=len(manual) + len(deviations),
            events=events,
        )
