import re
from decimal import Decimal, InvalidOperation

from app.gantt.rules import _Values

# Verified against the Finance group, ADR-0111. Enum IDs differ per slot.
SLOTS = {
    "1": (533651, 533653, 390521, 390523, 390525),
    "2": (533849, 533899, 390619, 390621, 390623),
    "3": (533951, 533955, 390647, 390649, 390651),
    "4": (533957, 533959, 390653, 390655, 390657),
    "5": (533961, 533963, 390679, 390681, 390683),
}


def payment_fields(lead: dict) -> tuple[dict[str, str], dict[str, str]]:
    values = {
        f["field_id"]: f["values"][0]
        for f in lead.get("custom_fields_values") or []
        if f.get("values") and f.get("field_id")
    }
    amounts, statuses = {}, {}
    # Reserved snapshot keys are removed before the slot map reaches the API.
    if isinstance(lead.get("price"), (int, float)) and lead["price"] > 0:
        amounts["budget"] = str(lead["price"])
    if values.get(716701, {}).get("enum_id") == 525701:
        amounts["paid_in_full"] = "1"
    source = _Values(lead)
    for key, field_id in (("finish", 780775), ("concrete_end", 780877)):
        day = source.day(field_id)
        if day:
            amounts[key] = day.isoformat()
    for slot, (amount_id, status_id, paid, unpaid, waiting) in SLOTS.items():
        if amount_id not in values:
            continue
        raw = str(values[amount_id].get("value")).strip().replace(" ", "").replace("\xa0", "")
        if not re.fullmatch(r"-?\d+(?:[.,]\d+)?", raw):
            continue
        try:
            amount = Decimal(raw.replace(",", "."))
            if amount == amount.quantize(Decimal("0.01")):
                amounts[slot] = f"{amount:,.2f}"
        except InvalidOperation:
            continue
        if slot in amounts:
            enum = values.get(status_id, {}).get("enum_id")
            statuses[slot] = {
                paid: "paid",
                unpaid: "unpaid",
                waiting: "waiting",
                None: "unset",
            }.get(enum, "unknown")
    return amounts, statuses
