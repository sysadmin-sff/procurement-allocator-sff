import re
from decimal import Decimal, InvalidOperation

# Verified against the Finance group, ADR-0111. Enum IDs differ per slot.
SLOTS = {
    "1": (533651, 533653, 390521, 390523, 390525),
    "2": (533849, 533899, 390619, 390621, 390623),
    "3": (533951, 533955, 390647, 390649, 390651),
}


def payment_fields(lead: dict) -> tuple[dict[str, str], dict[str, str]]:
    values = {
        f["field_id"]: f["values"][0]
        for f in lead.get("custom_fields_values") or []
        if f.get("values") and f.get("field_id")
    }
    amounts, statuses = {}, {}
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
