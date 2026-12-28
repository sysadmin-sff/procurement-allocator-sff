"""Column names follow the accounting workbook. All amounts use decimal arithmetic."""

import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from itertools import combinations

MONTHS = "Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь Октябрь Ноябрь Декабрь".split()
TYPES = ["New Cage", "Repair", "Motorized", "Бетон", "Доп. работы", "Прочее"]
OVERHEAD = "Прочие расходы отдела"
# Confirmed against the historical workbook. A new $1 entry is real revenue.
INCOME_MARKERS = {
    *(f"other:2025-{m:02}" for m in range(6, 13)),
    *(f"other:2026-{m:02}" for m in (1, 2, 5, 6, 7, 9)),
}
MANUAL = "F V X Z AB AD AJ".split()
MONEY = "V X Z AB AD".split()
TOTALS = "L V X Z AB AD AG AI M O Q R S T U G".split()


def amount(x):
    return Decimal(str(x or 0))


def rounded(x):
    return float(x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def ratio(row, a, b, mult=100):
    if row.get(a) is None or not row.get(b):
        return None
    return rounded(amount(row[a]) * mult / amount(row[b]))


def purchase_total(row):
    return rounded(sum(amount(row.get(k)) for k in "QRS") - amount(row.get("T")))


def crm_candidates(source):
    """Keep original accounting values separate from the latest CRM observation."""
    costs = source.get("crm_costs")
    if costs is not None and str(source.get("A")).endswith("_motorized"):
        return {
            key: rounded(amount(value))
            for key, value in (("Z", source.get("Q")), ("AB", costs.get("AB")))
            if value not in (None, -1)
        }
    if costs is None or not str(source.get("A")).isdigit():
        return {}
    result = {
        key: rounded(amount(costs[key]))
        for key in ("V", "X", "AB", "AD")
        if costs.get(key) not in (None, -1)
    }
    purchases = [source.get(k) for k in "QRST"]
    if -1 not in purchases and any(v is not None for v in purchases):
        result["Z"] = purchase_total(source)
    return result


def accounting_controls(source, edits, key):
    if key in edits:
        return True
    if key not in source:
        return False
    # ADR-0108: use the dashboard period and a stable cutoff across year changes.
    end = edits.get("E", source.get("E"))
    return (
        source[key] is not None or not str(source.get("A")).isdigit() or (end or "") < "2026-01-01"
    )


def is_concrete(row):
    if row.get("other"):
        return False
    if str(row.get("A") or "").endswith("_beton"):
        return True
    kind = str(row.get("F") or "").strip().casefold()
    if kind:
        return kind == "бетон"
    return row["id"].startswith("legacy:") and row["C"].strip().casefold().endswith(" бетон")


def work_records(records):
    """Resolve CRM parts across periods without changing stored rows or edits."""
    records = list(records)
    sources = {
        r["id"]: r["source"]
        for r in records
        if r.get("active", True) and not r["source"].get("motor_disabled")
    }

    def sold(key):
        return amount(sources.get(key, {}).get("L")) > 0

    for record in records:
        key = record["id"]
        base, _, part = key.partition("_")
        source = record["source"]
        if (
            key not in sources
            or not re.fullmatch(r"id:[0-9]+", base)
            or ("crm_costs" not in sources.get(base, {}) and "crm_costs" not in source)
        ):
            yield record
            continue
        issue = None
        primary = sources.get(base, {})
        repair = amount(primary.get("repair_cost"))
        if repair > 0 and sold(base):
            issue = (
                f"Structure Cost ${amount(primary['L']):,.2f} и Repair Cost ${repair:,.2f}. "
                "Проверьте обе суммы в amoCRM. Вся сделка вне итогов."
            )
        elif (
            part == "beton"
            and source.get("unavailable")
            and not sources.get(base, {}).get("unavailable")
        ):
            issue = "Проверьте наличие бетонных работ в amoCRM"
        elif part == "beton" and not sold(base):
            issue = "Бетон без стоимости постройки"
        elif not sold(key) and (part or repair <= 0):
            if not part and (sold(base + "_motorized") or sold(base + "_beton")):
                yield {**record, "excluded": True}
                continue
            issue = "Проверьте стоимость работы в amoCRM"
        if issue:
            yield {**record, "source": {**source, "cost_issue": issue, "pending": True}}
        else:
            yield record


def project(record):
    r = {**record["source"], **record["edits"]}
    # Older snapshots retain the original workbook columns for archival purposes.
    r.pop("AE", None)
    r.pop("AF", None)
    r.update(id=record["id"], version=record["version"], other=record["id"].startswith("other:"))
    if record["id"] in INCOME_MARKERS and "L" not in record["edits"] and r.get("L") == 1:
        r["L"] = None
        r["income_marker"] = True
    if amount(r.get("repair_cost")) > 0 and amount(r.get("L")) <= 0:
        r["F"] = "Repair"
        r["L"] = r["repair_cost"]
    elif "crm_costs" in record["source"] and str(r.get("A")).isdigit() and amount(r.get("L")) > 0:
        r["structure"] = True
        if r.get("F") in (None, "", "Motorized", "Бетон"):
            r["F"] = "New Cage"
    r.pop("crm_costs", None)
    r["manual"] = record["id"].startswith("manual:")
    if not r["other"] and not r["manual"]:
        for key, value in crm_candidates(record["source"]).items():
            if accounting_controls(record["source"], record["edits"], key):
                if r.get(key) is not None and amount(r[key]) != amount(value):
                    r["comparison_" + key] = value
                continue
            r["origin_" + key] = (
                "formula" if key == "Z" and not str(r.get("A")).endswith("_motorized") else "crm"
            )
            r[key] = value
    if str(r.get("A")).endswith("_motorized"):
        r["F"] = "Motorized"
    r["concrete"] = is_concrete(r)
    r["U"] = purchase_total(r)
    r["AG"] = rounded(sum(amount(r.get(k)) for k in ("V", "X", "Z", "AB")))
    r["AI"] = rounded(amount(r.get("L")) - amount(r["AG"]))
    for key, num in zip("HIJ", ["L", "Z", "AB"], strict=True):
        r[key] = ratio(r, num, "G", 1)
    percentages(r, None if r["other"] else r.get("L"))
    return r


def percentages(r, income):
    for k, n in zip(
        ["N", "P", "W", "Y", "AA", "AC", "AH"], ["M", "O", "V", "X", "Z", "AB", "AG"], strict=True
    ):
        r[k] = ratio({"cost": r.get(n), "income": income}, "cost", "income")


def total(rows):
    r = {k: rounded(sum((amount(i.get(k)) for i in rows), Decimal(0))) for k in TOTALS}
    r["count"] = sum(not i["other"] for i in rows)
    r["margin"] = ratio(r, "AI", "L")
    percentages(r, r["L"])
    return r


def project_number(row):
    name = " ".join(str(row.get("C") or "").casefold().split())
    return name.removeprefix("#").strip().removesuffix(" бетон").strip()


def order_projects(rows):
    """Place attached work immediately after its project, within one reporting group only."""
    ordered = sorted(
        rows, key=lambda r: (bool(r.get("other")), r.get("E") or "", str(r.get("C") or ""))
    )
    by_id = {}
    by_number = defaultdict(list)
    parts = []
    for row in ordered:
        if row.get("other") or row.get("manual"):
            continue
        key = str(row.get("A") or "")
        if key.endswith(("_beton", "_motorized")) or (
            not key.isdigit()
            and (
                row.get("F") == "Бетон"
                or str(row.get("C") or "").strip().casefold().endswith(" бетон")
            )
        ):
            parts.append(row)
        else:
            if key.isdigit():
                by_id[key] = row
            by_number[project_number(row)].append(row)

    children = defaultdict(list)
    attached = set()
    for row in sorted(parts, key=lambda r: str(r.get("A")).endswith("_motorized")):
        key = str(row.get("A") or "")
        parent = by_id.get(key.removesuffix("_beton").removesuffix("_motorized"))
        if parent is None and key.endswith("_motorized"):
            continue
        if parent is None:
            number = project_number(row)
            candidates = by_number[number]
            # An old workbook row can lack an ID. Never override two conflicting CRM IDs.
            if len(candidates) != 1 or not re.search(r"[0-9]", number):
                continue
            parent = candidates[0]
            if key and parent.get("A"):
                continue
        children[parent["id"]].append(row)
        attached.add(row["id"])

    result = []
    for row in ordered:
        if row["id"] not in attached:
            result.append(row)
            result.extend(children[row["id"]])
    return result


def order_review(rows):
    periods = defaultdict(list)
    for row in rows:
        periods[(row.get("E") or row.get("D") or "9999-99")[:7]].append(row)
    return [r for key in sorted(periods) for r in order_projects(periods[key])]


def product_totals(types, stats):
    products = {name: item for name, item in types.items() if name != OVERHEAD}
    overhead = types.get(OVERHEAD)
    if not overhead:
        return products

    cage = products["New Cage"].copy()
    products["New Cage"] = cage
    # Keep direct costs intact. Only the product's total cost includes overhead.
    cage["allocated"] = overhead["AG"]
    cage["AG"] = rounded(amount(cage["AG"]) + amount(overhead["AG"]))
    cage["AI"] = rounded(amount(cage["L"]) - amount(cage["AG"]))
    cage["AH"] = ratio(cage, "AG", "L")
    cage["margin"] = ratio(cage, "AI", "L")
    if overhead["L"]:
        products["Прочая выручка"] = dict(
            total([dict(other=True, L=overhead["L"], AI=overhead["L"])]),
            rows=overhead["rows"],
            overhead=True,
            margin=None,
            share=overhead["share"],
        )
    for item in (cage, products.get("Прочая выручка")):
        if item:
            item["AIShare"] = ratio({"part": item["AI"], "all": stats["AI"]}, "part", "all")
    return products


def summarize(group, plan, include_concrete):
    selected = [r for r in group if include_concrete or not r["concrete"]]
    stats = total(selected)
    stats["plan"] = plan
    stats["progress"] = ratio(stats, "L", "plan")
    buckets = {t: [] for t in [*TYPES, "Без типа", OVERHEAD]}
    for row in selected:
        kind = OVERHEAD if row["other"] else "Бетон" if row["concrete"] else row.get("F")
        buckets[kind if kind in buckets else "Без типа"].append(row)
    types = {}
    for name, items in buckets.items():
        if name == "Бетон" and not include_concrete:
            continue
        if name == OVERHEAD and not items:
            continue
        item = total(items)
        if name == OVERHEAD:
            item["overhead"] = True
            item["margin"] = None
            percentages(item, stats["L"])
        item["share"] = ratio({"part": item["L"], "all": stats["L"]}, "part", "all")
        for key in ("count", "AI"):
            item[key + "Share"] = ratio({"part": item[key], "all": stats[key]}, "part", "all")
        item["rows"] = len(items)
        types[name] = item
    overhead = types.get(OVERHEAD, {})
    costs = {}
    for key in ("Z", "AB", "X", "V", "other"):
        value = (
            amount(overhead.get("AG"))
            if key == "other"
            else amount(stats[key]) - amount(overhead.get(key))
        )
        costs[key] = dict(
            value=rounded(value),
            revenue=ratio({"v": value, **stats}, "v", "L"),
            expense=ratio({"v": value, **stats}, "v", "AG"),
        )
    return dict(stats=stats, types=types, costs=costs, products=product_totals(types, stats))


def mean(values):
    valid = [amount(v) for v in values if v is not None]
    return rounded(sum(valid) / len(valid)) if valid else None


def expense_series(periods, names):
    points = []
    for period_data in periods:
        parts = [period_data["types"][k] for k in names] if names else [period_data["stats"]]
        data = {k: sum(amount(p.get(k)) for p in parts) for k in ("L", "AB", "Z", "count")}
        points.append(
            {
                "AB": rounded(data["AB"]) if data["count"] or data["AB"] else None,
                "Z": rounded(data["Z"]) if data["count"] or data["Z"] else None,
                "AC": ratio(data, "AB", "L"),
                "AA": ratio(data, "Z", "L"),
            }
        )
    return dict(
        months=points[:-1],
        annual=points[-1],
        average={k: mean(p[k] for p in points[:-1]) for k in points[-1]},
        samples={k: sum(p[k] is not None for p in points[:-1]) for k in points[-1]},
    )


def overview(months, annual):
    metrics = ("L", "AG", "AI", "count", "plan")
    running = {}
    for month in months:
        for k in metrics:
            value = month["stats"][k]
            if value is not None:
                running[k] = running.get(k, Decimal(0)) + amount(value)
        month["cumulative"] = {k: rounded(v) for k, v in running.items()}
    annual["average"] = {
        k: mean(m["stats"][k] for m in months if k == "plan" or m["stats"]["count"])
        for k in metrics
    }
    products = [k for k in TYPES[:4] if k in annual["types"]]
    periods = [*months, annual]
    annual["trends"] = {"all": expense_series(periods, ())}
    for size in range(1, len(products) + 1):
        for names in combinations(products, size):
            annual["trends"]["|".join(names)] = expense_series(periods, names)


def period(group, plan):
    return dict(
        **summarize(group, plan, False),
        combined=summarize(group, plan, True),
        concrete=total([r for r in group if r["concrete"]]),
    )


def report(records, year, plans):
    rows = [project(r) for r in records]
    months = []
    annual = []
    for m, name in enumerate(MONTHS, 1):
        key = f"{year}-{m:02}"
        group = order_projects([r for r in rows if (r.get("E") or "")[:7] == key])
        annual.extend(group)
        months.append(dict(name=name, month=m, rows=group, **period(group, plans[m - 1])))
    plan = (
        rounded(sum(map(amount, plans), Decimal(0))) if any(p is not None for p in plans) else None
    )
    summary = period(annual, plan)
    overview(months, summary)
    overview([m["combined"] for m in months], summary["combined"])
    return {
        "months": months,
        "annual": summary,
        "undated": order_review([r for r in rows if not r.get("E")]),
    }


def closed_months(start: date, today: date):
    current = start.replace(day=1)
    while current < today.replace(day=1):
        following = (current.replace(day=28) + timedelta(days=4)).replace(day=1)
        end = following - timedelta(days=1)
        yield (
            "other:" + end.isoformat()[:7],
            {"C": "Прочее " + MONTHS[end.month - 1].lower(), "E": end.isoformat(), "F": "Прочее"},
        )
        current = following


def review_rows(raw):
    """Read-only exceptions. Never add them to project totals or infer a match by name."""
    if not raw:
        return []
    loose = set(raw["unlinked"])
    rows = []
    by_id = {}
    for source, items in (("n8ndata", raw["feed"]), ("Проекты", raw["incomplete"])):
        for r in items:
            if source == "n8ndata" and r.get("A") is not None and str(r["A"]) not in loose:
                continue
            # Only expose the columns used by the registry, never cached workbook totals.
            fields = {k: r.get(k) for k in ["A", "C", "D", "E", "G", "K", "L", "M", "O", *"QRST"]}
            key = str(r.get("A"))
            if r.get("A") is not None and key in by_id:
                existing = by_id.pop(key)
                existing["review"] = "n8ndata + Проекты"
                for k, value in fields.items():
                    if existing[k] is None:
                        existing[k] = value
                continue
            rows.append(dict(fields, review=source, id=f"review:{len(rows)}"))
            if source == "n8ndata" and r.get("A") is not None:
                by_id[key] = rows[-1]
    return rows
