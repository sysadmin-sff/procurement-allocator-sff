"""Payment balances by work period, not a bank transaction ledger (ADR-0113)."""

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

MONTHS = "Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь Октябрь Ноябрь Декабрь".split()
Tab = Literal["all", "open", "expected", "other", "wait", "paid", "unpaid", "unset", "review"]
Sort = Literal["period", "balance", "deal", "start"]


def windows(today, start=None, end=None):
    monday = today - timedelta(days=today.weekday())
    return [
        ("Эта неделя", monday, monday + timedelta(days=6)),
        ("Следующая неделя", monday + timedelta(days=7), monday + timedelta(days=13)),
        ("Свой период", start, end)
        if start
        else (
            MONTHS[today.month - 1],
            today.replace(day=1),
            today.replace(day=monthrange(today.year, today.month)[1]),
        ),
    ]


def money(amount):
    return f"${amount:,.2f}" if amount % 1 else f"${amount:,.0f}"


def formatted(values):
    return {key: money(value) for key, value in values.items()}


def positive_slots(amounts):
    return {slot for slot, value in (amounts or {}).items() if Decimal(value.replace(",", "")) > 0}


def report(
    rows,
    today: date,
    *,
    period=0,
    tab="open",
    owner=None,
    archive=False,
    include_paid=False,
    search="",
    sort="period",
    start=None,
    end=None,
):
    ranges = windows(today, start, end)
    cards = [dict.fromkeys(("open", "wait", "paid", "other"), 0) for _ in ranges]
    signals = dict.fromkeys(("wait", "unpaid", "unset"), 0)
    totals = dict.fromkeys(("total", "paid", "remaining", "selected"), 0)
    owners = {}
    result = []
    reviews = 0
    missing = 0
    search = search.strip().casefold()
    for row in rows:
        uid = row["responsible_id"]
        owners[uid] = row["responsible"]
        if (owner is not None and owner != uid) or (row["archived"] and not archive):
            continue
        notes = row["notes"]
        first = min(d for d in (row["mount"], row["concrete"]) if d)
        anchor = row["end"] or first
        in_period = ranges[period][1] <= anchor <= ranges[period][2]
        payments = []
        negative_slots = []
        total = paid = waiting = selected = 0
        for slot, raw in sorted((row["amounts"] or {}).items()):
            amount = Decimal(raw.replace(",", ""))
            if amount <= 0:
                if amount < 0:
                    negative_slots.append(slot)
                continue
            state = row["statuses"].get(slot, "unknown")
            total += amount
            if state == "paid":
                paid += amount
            elif state == "waiting":
                waiting += amount
                signals["wait"] += amount
            elif state in signals:
                signals[state] += amount
            hit = {
                "open": in_period and state != "paid",
                "expected": in_period and state == "waiting",
                "other": in_period and state not in ("paid", "waiting"),
                "all": state != "paid",
                "review": True,
                "paid": in_period and state == "paid",
                "wait": state == "waiting",
                "unpaid": state == "unpaid",
                "unset": state == "unset",
            }[tab]
            if hit:
                selected += amount
            payments.append(
                dict(
                    slot=slot,
                    amount=money(amount),
                    state=state,
                    hit=hit,
                    method=notes.get("method" + slot, ""),
                )
            )
        remaining = total - paid
        budget = Decimal(row["budget"]) if row.get("budget") else None
        mismatch = budget is not None and total != budget
        review = (
            mismatch
            or not payments
            or bool(negative_slots)
            or any(p["state"] == "unknown" for p in payments)
        )
        if review:
            reviews += 1
        if not payments:
            missing += 1
        for i, (_, a, b) in enumerate(ranges):
            if a <= anchor <= b:
                cards[i]["open"] += remaining
                cards[i]["wait"] += waiting
                cards[i]["paid"] += paid
                cards[i]["other"] += remaining - waiting
        if tab == "all":
            if not payments or (remaining == 0 and not include_paid):
                continue
        elif tab == "review":
            if not review:
                continue
        elif not any(p["hit"] for p in payments):
            continue
        if (
            search
            and search
            not in " ".join((row["number"], row["name"] or "", notes.get("comment", ""))).casefold()
        ):
            continue
        totals["total"] += total
        totals["paid"] += paid
        totals["remaining"] += remaining
        totals["selected"] += selected
        label = (
            "Сверить"
            if review
            else "Оплачено"
            if row["fully_paid"]
            else "Ожидаем"
            if waiting
            else "Частично"
            if paid
            else "Не оплачено"
        )
        key = {
            "period": (
                remaining == 0,
                not waiting,
                min(
                    abs((d - today).days) for d in (row["mount"], row["concrete"], row["end"]) if d
                ),
            ),
            "start": first,
            "balance": -remaining,
            "deal": row["number"].lstrip("#").zfill(20),
        }[sort]
        result.append(
            dict(
                lead_id=row["lead_id"],
                number=row["number"],
                url=row["url"],
                responsible=row["responsible"],
                mount=row["mount"],
                concrete=row["concrete"],
                start=first,
                end=row["end"],
                anchor=anchor,
                comment=notes.get("comment", ""),
                label=label,
                payments=payments,
                negative_slots=negative_slots,
                budget=money(budget) if budget else None,
                mismatch=mismatch,
                total=money(total),
                paid=money(paid),
                remaining=money(remaining),
                share=max(0, min(100, round(paid * 100 / total, 1))) if total else 0,
                selected=money(selected),
                sort_key=key,
            )
        )
    result.sort(key=lambda r: r["sort_key"])
    for item in result:
        del item["sort_key"]
    periods = [
        dict(title=title, start=a, end=b, **formatted(values))
        for (title, a, b), values in zip(ranges, cards, strict=True)
    ]
    return dict(
        today=today,
        owners=sorted(owners.items(), key=lambda item: item[1].casefold()),
        cards=periods,
        signals=formatted(signals),
        reviews=reviews,
        rows=result,
        totals=formatted(totals),
        missing=missing,
    )
