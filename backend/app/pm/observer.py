"""Owner-only PM observation. No outbound actions, only GETs to amoCRM."""

import json
import logging
import re
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from . import store
from .report import ET, PEOPLE, day, midnight, stamp
from .watch_rules import analyze

log = logging.getLogger(__name__)


def collect(client, today, packets=None):
    def read(path, params):
        for page in client.iter_pages("/" + path, path.split("/")[-1], params):
            yield from page

    if client.get_object("/account")["id"] != 32002014:
        raise ValueError("Wrong account")
    pipes = {p["id"]: p for p in client.get_object("/leads/pipelines")["_embedded"]["pipelines"]}
    stages = {x["id"]: x["name"] for p in pipes.values() for x in p["_embedded"]["statuses"]}

    def active():
        return {
            r["id"]: r
            for r in read("leads", [("filter[responsible_user_id][]", uid) for uid in PEOPLE])
            if r["responsible_user_id"] in PEOPLE
            and r["status_id"] not in (142, 143)
            and not r.get("is_deleted")
            and not r.get("closed_at")
        }

    leads = active()
    ids = sorted(leads)
    tasks = defaultdict(dict)
    history = defaultdict(list)
    entry = Counter()
    for j in range(0, len(ids), 10):
        batch = ids[j : j + 10]
        selection = [("filter[entity_id][]", i) for i in batch]
        params = [("filter[entity_type]", "leads")] + selection
        if packets is None:
            params.append(("filter[is_completed]", 0))
        for t in read("tasks", params):
            if t["entity_type"] != "leads" or t["entity_id"] not in batch:
                raise ValueError("Unexpected task")
            tasks[t["entity_id"]][t["id"]] = t
        for e in read(
            "events",
            [("filter[entity]", "lead"), ("filter[type][]", "lead_status_changed")] + selection,
        ):
            i = e["entity_id"]
            if packets is not None and i in batch:
                history[i].append(e)
            if i in batch and any(
                v.get("lead_status", {}).get("id") == leads[i]["status_id"]
                for v in e["value_after"]
            ):
                entry[i] = max(entry[i], e["created_at"])
    moves = Counter()
    seen = set()
    start = midnight(today - timedelta(days=30))
    if ids:
        for e in read(
            "events",
            [
                ("filter[entity]", "task"),
                ("filter[type][]", "task_deadline_changed"),
                ("filter[created_at][from]", start),
            ],
        ):
            if e["id"] in seen:
                continue
            seen.add(e["id"])
            a, b = [
                next((v["task_deadline"]["timestamp"] for v in e[k] if "task_deadline" in v), 0)
                for k in ("value_before", "value_after")
            ]
            if b > a > 0:
                moves[e["entity_id"]] += 1
    rows = []
    for i, r in leads.items():
        common = read(f"leads/{i}/notes", [("filter[note_type][]", "common")])
        excerpts = [] if packets is not None else None
        notes = []
        for n in common:
            if n.get("note_type") != "common" or not n.get("created_by"):
                continue
            if excerpts is not None:
                if n["entity_id"] != i:
                    raise ValueError("Unrelated note")
                excerpts.append(n)
            if n["created_at"] >= start and not re.search(
                r"@|sms|e-?mail|from:|subject:|входящ|исходящ|письмо|переслан|ringcentral|пароль|password",
                n["params"].get("text") or "",
                re.I,
            ):
                notes.append(n)
        rows.append(
            analyze(
                r,
                pipes[r["pipeline_id"]]["name"],
                stages[r["status_id"]],
                entry[i],
                tasks[i].values(),
                moves,
                notes,
                today,
            )
        )
        if packets is not None:
            from .ai_review import context

            packets[i] = context(rows[-1], history[i], stages, tasks[i].values(), excerpts)
    final = active()
    if set(final) != set(leads) or any(
        final[i][k] != r[k]
        for i, r in leads.items()
        for k in ("responsible_user_id", "status_id", "pipeline_id")
    ):
        raise ValueError("Portfolio changed during read")
    return rows


def fetch(today):
    from .sync import crm_client

    client = crm_client()
    try:
        return collect(client, today)
    finally:
        client.close()


def observe(now=None, path=store.DB, reader=fetch):
    at = int(now if now is not None else time.time())
    today = day(at)
    try:
        with store.connect(path) as db:
            head = db.execute("SELECT at FROM pm_observation ORDER BY day DESC LIMIT 1").fetchone()
            if head and (
                datetime.fromtimestamp(at, ET).hour < 7
                or (day(head[0]) == today and datetime.fromtimestamp(head[0], ET).hour >= 7)
            ):
                return
        rows = reader(today)
        with store.connect(path) as db:
            db.execute(
                "INSERT INTO pm_observation VALUES(?,?,?) ON CONFLICT(day) DO UPDATE "
                "SET at=excluded.at,payload=excluded.payload WHERE excluded.at>pm_observation.at",
                (today.isoformat(), at, json.dumps(rows, ensure_ascii=False)),
            )
            db.execute(
                "DELETE FROM pm_observation WHERE day<?",
                ((today - timedelta(days=34)).isoformat(),),
            )
            db.execute("INSERT OR REPLACE INTO pm_observer_attempt VALUES(1,?,1)", (at,))
        log.info("PM observer ok: %d leads", len(rows))
    except Exception as error:
        log.error("PM observer failed: %s", type(error).__name__)
        try:
            with store.connect(path) as db:
                db.execute("INSERT OR REPLACE INTO pm_observer_attempt VALUES(1,?,0)", (at,))
        except Exception:
            log.error("PM observer status unavailable")


def compare(rows, previous):
    before = {r["id"]: r for r in previous or []}
    for r in rows:
        old = before.pop(r["id"], None)
        changes = []
        if previous is not None and old is None:
            changes.append("Вчера сделка отсутствовала в выборке")
        if old:
            for key, title in [
                ("pm", "PM"),
                ("pipe", "Воронка"),
                ("stage", "Этап"),
                ("materials", "Материалы"),
            ]:
                if r[key] != old[key]:
                    changes.append(f"{title} · {old[key] or '—'} → {r[key] or '—'}")
            if r["priority"] != old["priority"]:
                changes.append(
                    "Приоритет вырос" if r["priority"] < old["priority"] else "Приоритет снизился"
                )
            if r["schedule"] != old["schedule"]:
                changes.append("Прежний график · " + (" / ".join(old["schedule"]) or "без дат"))
            if r["deadlines"] != old["deadlines"]:
                a, b = old["deadlines"], r["deadlines"]
                added, gone = len(b.keys() - a.keys()), len(a.keys() - b.keys())
                moved = sum(a[k] != b[k] for k in a.keys() & b.keys())
                if added or gone:
                    changes.append(f"Открытые задачи · добавилось {added}, выбыло {gone}")
                if moved:
                    changes.append(f"Изменились сроки задач · {moved}")
            if r["next"] != old["next"]:
                changes.append(f"Следующий срок · {old['next'] or '—'} → {r['next'] or '—'}")
            if r["old"] != old["old"]:
                changes.append(f"С прошедшей датой · {old['old']} → {r['old']}")
            if r["topics"] != old["topics"] or r["evidence"] != old["evidence"]:
                changes.append("Изменились темы задач или заметок")
            for flag in r["flags"]:
                if flag not in old["flags"]:
                    changes.append("+ " + flag)
            for flag in old["flags"]:
                if flag not in r["flags"]:
                    changes.append("Снят сигнал · " + flag)
        r["changes"] = changes
        r["delta"] = (
            "base" if previous is None else "new" if not old else "changed" if changes else "same"
        )
        r.pop("deadlines")
    return [
        dict(id=r["id"], number=r["number"], pm=r["pm"], stage=r["stage"]) for r in before.values()
    ]


def view(db, on=None):
    if not db.in_transaction:
        db.execute("BEGIN")
    dates = [r[0] for r in db.execute("SELECT day FROM pm_observation ORDER BY day DESC")]
    status = db.execute("SELECT at,ok FROM pm_observer_attempt").fetchone()
    out = dict(dates=dates, failed=stamp(status[0]) if status and not status[1] else None)
    if not dates:
        return out
    selected = on or date.fromisoformat(dates[0])
    yesterday = selected - timedelta(days=1)

    def get(d):
        return db.execute(
            "SELECT at,payload FROM pm_observation WHERE day=?", (d.isoformat(),)
        ).fetchone()

    current = get(selected)
    if not current:
        raise LookupError
    prev = get(yesterday)
    rows = json.loads(current[1])
    left = compare(rows, json.loads(prev[1]) if prev else None)
    reviews = {
        i: dict(json.loads(raw), at=stamp(at))
        for i, at, raw in db.execute(
            "SELECT lead,at,payload FROM pm_ai_review WHERE day=?", (selected.isoformat(),)
        )
    }
    for row in rows:
        if row["id"] in reviews:
            row["ai"] = reviews[row["id"]]
    rows.sort(key=lambda r: (r["priority"], not r["onlyOld"], -r["repeats"], r["number"]))
    groups = {}
    for name in ("team", *PEOPLE.values()):
        group = [r for r in rows if name in ("team", r["pm"])]
        groups[name] = dict(
            total=len(group),
            ai=sum("ai" in r for r in group),
            urgent=sum(r["priority"] == 1 for r in group),
            review=sum(r["priority"] == 2 for r in group),
            planned=sum(r["priority"] == 3 for r in group),
            old=sum(r["onlyOld"] for r in group),
            repeated=sum(r["repeats"] >= 10 for r in group),
            new=sum(r["delta"] == "new" for r in group),
            changed=sum(r["delta"] == "changed" for r in group),
            left=sum(name in ("team", r["pm"]) for r in left),
        )
    return dict(
        **out,
        groups=groups,
        rows=rows,
        left=left,
        at=stamp(current[0]),
        previous=stamp(prev[0]) if prev else None,
    )
