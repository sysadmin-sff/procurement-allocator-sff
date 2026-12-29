"""Payment balances by check date (ADR-0120)."""

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

MONTHS = "Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь Октябрь Ноябрь Декабрь".split()
Tab = Literal[
    "period",
    "all",
    "open",
    "expected",
    "other",
    "wait",
    "paid",
    "unpaid",
    "unset",
    "review",
    "no_plan",
    "no_paid",
]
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
    scopes = [dict(deals=0, with_balance=0, settled=0, paid_open=0, paid_settled=0) for _ in ranges]
    unset_months = {}
    signals = dict.fromkeys(("wait", "unpaid", "unset"), 0)
    signal_counts = {key: dict(checks=0, deals=0) for key in signals}
    undated = {k: dict(checks=0, amount=0) for k in ("no_plan", "no_paid")}
    scoped = tab in ("period", "open", "expected", "other", "paid", "no_plan", "no_paid")
    conflicts = 0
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
        buckets = [dict(open=0, wait=0, paid=0) for _ in ranges]
        selected_paid = 0
        days = []
        payments = []
        negative_slots = []
        total = paid = waiting = selected = 0
        seen_signals = set()
        for slot, raw in sorted((row["amounts"] or {}).items()):
            amount = Decimal(raw.replace(",", ""))
            if amount <= 0:
                if amount < 0:
                    negative_slots.append(slot)
                continue
            state = row["statuses"].get(slot, "unknown")
            is_paid = state == "paid"
            raw_day = notes.get(("paid" if is_paid else "plan") + slot)
            day = date.fromisoformat(raw_day) if raw_day else None
            in_period = False
            if day:
                if not is_paid:
                    days.append(day)
                for i, (_, a, b) in enumerate(ranges):
                    if a <= day <= b:
                        in_period |= i == period
                        buckets[i]["paid" if is_paid else "open"] += amount
                        if state == "waiting":
                            buckets[i]["wait"] += amount
            else:
                group = undated["no_paid" if is_paid else "no_plan"]
                group["checks"] += 1
                group["amount"] += amount
            total += amount
            if state == "paid":
                paid += amount
            elif state == "waiting":
                waiting += amount
                signals["wait"] += amount
            elif state in signals:
                signals[state] += amount
            signal = "wait" if state == "waiting" else state
            if signal in signals:
                signal_counts[signal]["checks"] += 1
                seen_signals.add(signal)
            if state == "unset":
                month = day.strftime("%Y-%m") if day else ""
                item = unset_months.setdefault(month, dict(amount=0, checks=0))
                item["amount"] += amount
                item["checks"] += 1
            hit = {
                "period": in_period,
                "no_plan": not day and not is_paid,
                "no_paid": not day and is_paid,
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
                if is_paid:
                    selected_paid += amount
            payments.append(
                dict(
                    slot=slot,
                    amount=money(amount),
                    state=state,
                    hit=hit,
                    day=day,
                    plan=notes.get("plan" + slot) or None,
                    method=notes.get("method" + slot, ""),
                )
            )
        for signal in seen_signals:
            signal_counts[signal]["deals"] += 1
        remaining = total - paid
        conflict = bool(row.get("paid_in_full") and remaining > 0)
        if conflict:
            conflicts += 1
        budget = Decimal(row["budget"]) if row.get("budget") else None
        mismatch = budget is not None and total != budget
        review = (
            mismatch
            or conflict
            or not payments
            or bool(negative_slots)
            or any(p["state"] == "unknown" for p in payments)
        )
        if review:
            reviews += 1
        if not payments:
            missing += 1
        for i, bucket in enumerate(buckets):
            if bucket["open"] or bucket["paid"]:
                scope = scopes[i]
                scope["deals"] += 1
                scope["with_balance" if remaining else "settled"] += 1
                scope["paid_open" if remaining else "paid_settled"] += bucket["paid"]
                for k, value in bucket.items():
                    cards[i][k] += value
                cards[i]["other"] += bucket["open"] - bucket["wait"]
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
        totals["total"] += selected if scoped else total
        totals["paid"] += selected_paid if scoped else paid
        totals["remaining"] += selected - selected_paid if scoped else remaining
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
                not days,
                min((abs((d - today).days) for d in days), default=0),
                not waiting,
                abs((anchor - today).days),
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
                crm_owner=row.get("crm_owner"),
                mount=row["mount"],
                concrete=row["concrete"],
                start=first,
                end=row["end"],
                anchor=anchor,
                comment=notes.get("comment", ""),
                label=label,
                payments=payments,
                negative_slots=negative_slots,
                conflict=conflict,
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
        dict(
            title=title,
            start=a,
            end=b,
            **formatted(values),
            **{
                **scope,
                "paid_open": money(scope["paid_open"]),
                "paid_settled": money(scope["paid_settled"]),
            },
        )
        for (title, a, b), values, scope in zip(ranges, cards, scopes, strict=True)
    ]
    return dict(
        today=today,
        owners=sorted(owners.items(), key=lambda item: item[1].casefold()),
        cards=periods,
        signals=formatted(signals),
        undated={
            k: dict(checks=v["checks"], amount=money(v["amount"])) for k, v in undated.items()
        },
        signal_counts=signal_counts,
        unset_months=[
            dict(month=key, checks=item["checks"], amount=money(item["amount"]))
            for key, item in sorted(unset_months.items())
        ],
        conflicts=conflicts,
        reviews=reviews,
        rows=result,
        totals=formatted(totals),
        missing=missing,
    )
