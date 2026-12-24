"""Manual owner-only portfolio reviews, independent of daily snapshots."""

import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import ai_review as ai
from . import analysis_reader, store
from .report import PEOPLE, stamp

log = logging.getLogger(__name__)
TIMEOUT = 600


class ChangeReview(ai.Review):
    difference: str


def analyze(packet, previous, at):
    facts = packet["facts"]
    prior = None
    if previous:
        prior = {
            k: ai.clean(previous["answer"][k], 450)
            for k in ("evidence", "uncertainty", "step", "check")
        }
        prior["at"] = previous["at"]
    instructions = (
        ai.INSTRUCTIONS.replace("Сегодня 24.12.2026, утро ET.", f"Срез {stamp(at)} ET.")
        + """
Поле current — текущие источники. previous — прошлый вывод ИИ по той же сделке,
только гипотеза для сверки. В difference кратко укажи, что стало с прошлым шагом,
что фактически изменилось по новым источникам и что осталось не подтверждено.
Если данных нет, явно скажи об этом. Не считай пропажу задачи доказательством результата.
Если предыдущего вывода нет, напиши «Первый анализ».
Приоритет — ближайший ещё не прошедший срок. Не предлагай время контроля позже него
или в прошлом. Не путай бетон с монтажом. Не вставляй имена и коды источников в текст."""
    )
    result = ai.generate(
        dict(current=facts, previous=prior), instructions=instructions, schema=ChangeReview
    )
    if result:
        for k in ("difference", "evidence", "uncertainty", "step", "check"):
            setattr(result, k, re.sub(r"\bS\d+\b", "(см. источники)", getattr(result, k)))
    data = ai.checked(packet, result)
    if not previous:
        data["difference"] = "Первый анализ"
    return data


def start(db, expected):
    db.execute("BEGIN IMMEDIATE")
    now = int(time.time())
    head = db.execute("SELECT id,state,touched FROM pm_ai_run ORDER BY id DESC LIMIT 1").fetchone()
    if expected != (head[0] if head else 0):
        return None
    if head and head[1] == "running":
        if head[2] >= now - TIMEOUT:
            return None
        db.execute("UPDATE pm_ai_run SET state='interrupted' WHERE id=?", (expected,))
    return db.execute(
        "INSERT INTO pm_ai_run(started,touched,state) VALUES(?,?,'running')", (now, now)
    ).lastrowid


def previous_for(db, run, lead):
    old = db.execute(
        """SELECT r.started,i.result,i.card FROM pm_ai_item i
        JOIN pm_ai_run r ON r.id=i.run WHERE i.lead=? AND i.run<? AND i.status='ok'
        ORDER BY i.run DESC LIMIT 1""",
        (lead, run),
    ).fetchone()
    if old:
        card = json.loads(old[2])
        return dict(at=stamp(old[0]), answer=json.loads(old[1]), stage=card["stage"], pm=card["pm"])
    pilot = db.execute(
        "SELECT at,payload FROM pm_ai_review WHERE lead=? ORDER BY at DESC LIMIT 1", (lead,)
    ).fetchone()
    if pilot:
        return dict(at=stamp(pilot[0]), answer=json.loads(pilot[1]), pilot=True)


def prepare(db, run, items):
    db.execute("BEGIN IMMEDIATE")
    head = db.execute(
        "SELECT started FROM pm_ai_run WHERE id=? AND state='running' AND total IS NULL", (run,)
    ).fetchone()
    if not head:
        raise ValueError("Invalid run")
    old = db.execute(
        "SELECT id FROM pm_ai_run WHERE id<? AND total IS NOT NULL ORDER BY id DESC LIMIT 1", (run,)
    ).fetchone()
    portfolio = (
        {
            i: json.loads(card)
            for i, card in db.execute("SELECT lead,card FROM pm_ai_item WHERE run=?", (old[0],))
        }
        if old
        else {}
    )
    reviews = {}
    for row, packet in items:
        lead = row["id"]
        if lead != packet["lead"] or row["pm"] not in PEOPLE.values() or lead in reviews:
            raise ValueError("Invalid portfolio")
        prev = previous_for(db, run, lead)
        reviews[lead] = prev
        card = {
            k: row[k]
            for k in (
                "id",
                "number",
                "stage",
                "pipe",
                "pm",
                "priority",
                "next",
                "flags",
                "schedule",
            )
        }
        card["entered"] = bool(old and lead not in portfolio)
        portfolio.pop(lead, None)
        db.execute(
            "INSERT INTO pm_ai_item VALUES(?,?,?,NULL,'pending',?)",
            (run, lead, json.dumps(card), json.dumps(prev)),
        )
    db.execute(
        "UPDATE pm_ai_run SET total=?,departed=?,touched=? WHERE id=?",
        (len(items), json.dumps(list(portfolio.values()) if old else None), int(time.time()), run),
    )
    db.execute(
        "DELETE FROM pm_ai_run WHERE id NOT IN (SELECT id FROM pm_ai_run ORDER BY id DESC LIMIT 35)"
    )
    return reviews, head[0]


def results(items, prev, at, ask):
    with ThreadPoolExecutor(max_workers=3) as pool:
        for i in range(0, len(items), 3):
            batch = {
                pool.submit(ask, packet, prev[row["id"]], at): row["id"]
                for row, packet in items[i : i + 3]
            }
            for future in as_completed(batch):
                try:
                    value = future.result()
                except Exception as exc:
                    log.warning("AI review unavailable: %s", type(exc).__name__)
                    value = None
                yield batch[future], value


def process(run, reader=analysis_reader.receive, ask=analyze):
    try:
        items = reader()
        items.sort(key=lambda x: x[0]["priority"])
        with store.connect(store.DB) as db:
            prev, at = prepare(db, run, items)
        failed = 0
        for lead, value in results(items, prev, at, ask):
            if not value:
                failed += 1
            with store.connect(store.DB) as db:
                if not db.execute(
                    "UPDATE pm_ai_run SET touched=? WHERE id=? AND state='running'",
                    (int(time.time()), run),
                ).rowcount:
                    return
                db.execute(
                    "UPDATE pm_ai_item SET result=?,status=? WHERE run=? AND lead=?",
                    (json.dumps(value), "ok" if value else "failed", run, lead),
                )
        state = "partial" if failed else "done"
    except Exception as exc:
        log.error("AI analysis failed: %s", type(exc).__name__)
        state = "failed"
    with store.connect(store.DB) as db:
        db.execute(
            "UPDATE pm_ai_run SET state=?,touched=? WHERE id=? AND state='running'",
            (state, int(time.time()), run),
        )


def view(db, selected=None):
    db.execute("BEGIN")
    runs = [
        dict(
            id=i,
            at=stamp(at),
            state="interrupted"
            if state == "running" and touched < int(time.time()) - TIMEOUT
            else state,
            total=total,
        )
        for i, at, touched, state, total in db.execute(
            "SELECT id,started,touched,state,total FROM pm_ai_run ORDER BY id DESC"
        )
    ]
    if not runs:
        return dict(runs=[])
    current = next((r for r in runs if selected is None or r["id"] == selected), None)
    if current is None:
        raise LookupError
    run = current["id"]
    left = json.loads(
        db.execute("SELECT departed FROM pm_ai_run WHERE id=?", (run,)).fetchone()[0] or "null"
    )
    cards = [
        dict(
            **json.loads(card),
            status=status,
            answer=json.loads(result or "null"),
            previous=json.loads(prev),
        )
        for card, status, result, prev in db.execute(
            "SELECT card,status,result,previous FROM pm_ai_item WHERE run=? ORDER BY rowid", (run,)
        )
    ]
    groups = {}
    for name in ["team", *PEOPLE.values()]:
        group = [c for c in cards if name in ("team", c["pm"])]
        groups[name] = dict(
            total=len(group),
            done=sum(c["status"] == "ok" for c in group),
            failed=sum(c["status"] == "failed" for c in group),
            compared=sum(bool(c["previous"] and c["answer"]) for c in group),
            first=sum(not c["previous"] and bool(c["answer"]) for c in group),
            entered=sum(c["entered"] for c in group),
            left=sum(name in ("team", c["pm"]) for c in left or []),
        )
    return dict(runs=runs, current=current, cards=cards, groups=groups, left=left)
