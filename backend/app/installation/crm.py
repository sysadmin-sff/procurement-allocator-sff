"""Read-only installation feed. Run locally as python -m app.installation.crm."""

import argparse
import json
import re
import subprocess
import time
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from html import unescape

from sqlalchemy import text

from app.installation.months import ZONE, ensure_months
from app.installation.snapshot import SOURCE

PIPELINES = (8740498, 8740506, 8740510)
FIELDS = dict(
    C=530977,
    D=603445,
    E=780775,
    G=763481,
    K=533143,
    L=756521,
    M=780777,
    O=770795,
    Q=780779,
    R=780781,
    S=780783,
    T=780785,
)
# Use the numeric Finance field, never the old free-text commission (736453).
COST_FIELDS = dict(V=785225, X=785227, AB=770803, AD=785229)
CONCRETE = dict(C=530977, D=770817, E=780877, K=533517, L=533567)
REPAIR_COST = 785483
MOTOR_COST = 785211
MOTOR_STATUS = 785213
MOTOR_SALE = 785217
MOTOR_INSTALL = 785221
MOTORIZED = dict(C=FIELDS["C"], D=FIELDS["D"], E=FIELDS["E"], K=785215, L=MOTOR_SALE, Q=785219)
CRM_FIELDS = (
    set(FIELDS.values())
    | set(CONCRETE.values())
    | set(COST_FIELDS.values())
    | set(MOTORIZED.values())
    | {MOTOR_STATUS, MOTOR_COST, MOTOR_INSTALL, REPAIR_COST}
)
ROW_KEY = r"[0-9]+(_beton|_motorized)?"
EXCLUDED = ("У клиента есть уже бетон (футинг)", "Клиент делает самостоятельно")

# Run inside the existing worker. Only the selected business fields leave the container.
READER = """
import json,os
from pydantic import SecretStr
try:
    from app.amo.client import AmoClient
except ImportError:
    from app.measurements.amo_client import AmoClient
client=AmoClient(os.environ['MEASUREMENTS_AMO_BASE_URL'],
                 SecretStr(os.environ['MEASUREMENTS_AMO_ACCESS_TOKEN']))
result={}
def fetch(params, allowed):
    for page in client.iter_pages('/leads','leads',params):
        for lead in page:
            if not allowed(lead):
                raise RuntimeError('Unexpected lead filter result')
            values={str(f['field_id']):f['values'][0].get('value')
                    for f in lead.get('custom_fields_values') or []
                    if f['field_id'] in fields and f.get('values')}
            result[lead['id']]=[lead['pipeline_id'],lead['status_id'],lead['updated_at'],values]
try:
    available={f['id'] for page in client.iter_pages('/leads/custom_fields','custom_fields')
               for f in page}
    if not set(fields).issubset(available):
        raise RuntimeError('Installation field missing')
    for pipeline in pipelines:
        fetch([('filter[pipeline_id][]',pipeline)],lambda l:l['pipeline_id']==pipeline)
    missing=sorted(set(ids)-result.keys())
    for i in range(0,len(missing),50):
        batch=missing[i:i+50]
        fetch([('filter[id][]',k) for k in batch],lambda l:l['id'] in batch)
    print(json.dumps(result))
finally:
    client.close()
"""


def fetch(ids):
    fields = sorted(CRM_FIELDS)
    program = f"fields={fields!r}\npipelines={PIPELINES!r}\nids={sorted(ids)!r}\n" + READER
    proc = subprocess.run(
        [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=10",
            "tech",
            "docker",
            "exec",
            "-i",
            "procurement-allocator-sff-measurements-worker-1",
            "python",
            "-",
        ],
        input=program.encode(),
        capture_output=True,
        timeout=180,
        check=False,
    )
    if proc.returncode:
        raise RuntimeError("CRM reader failed")
    result = json.loads(proc.stdout)
    if not result or not any(v[3] for v in result.values()):
        raise ValueError("Empty CRM response")
    return result


def convert(key, value):
    if value in (None, ""):
        return None
    if key in ("D", "E"):
        return datetime.fromtimestamp(int(value), timezone.utc).date().isoformat()
    if key in ("C", "K"):
        return unescape(str(value)).strip()
    number = Decimal(str(value))
    if not number.is_finite():
        raise ValueError("Non-finite CRM value")
    return float(number)


def expand(leads):
    result = {}
    for lead_id, (_, _, _, values) in leads.items():
        status = str(values.get(str(MOTOR_STATUS)) or "").strip()
        for fields, suffix in [(FIELDS, ""), (CONCRETE, "_beton"), (MOTORIZED, "_motorized")]:
            if suffix == "_motorized" and status.casefold() == "не делаем":
                continue
            row = {k: convert(k, values.get(str(fields.get(k)))) for k in SOURCE}
            if suffix == "_beton" and (
                row["K"] in EXCLUDED or (not row["K"] and (row["L"] or 0) <= 0)
            ):
                continue
            if not suffix:
                repair = convert("L", values.get(str(REPAIR_COST)))
                if (repair or 0) > 0:
                    row["repair_cost"] = repair
                row["crm_costs"] = {
                    k: convert(k, values.get(str(field_id))) for k, field_id in COST_FIELDS.items()
                }
            if suffix == "_motorized":
                if row["L"] is None:
                    row["L"] = convert("L", values.get(str(MOTOR_COST)))
                if not status and (row["L"] or 0) <= 0:
                    continue
                row["F"] = "Motorized"
                row["motor_status"] = status
                row["crm_costs"] = {"AB": convert("AB", values.get(str(MOTOR_INSTALL)))}
            row["A"] = lead_id + suffix
            if row["C"] and suffix:
                row["C"] += " бетон" if suffix == "_beton" else " Motorized"
            result[row["A"]] = row
    return result


def require_local(db):
    if db.get_bind().url.host not in ("localhost", "127.0.0.1"):
        raise RuntimeError("Local database required")


def pull(db):
    require_local(db)
    raw = db.scalar(
        text("SELECT raw_rows FROM installation_snapshots ORDER BY imported_at DESC LIMIT 1")
    )
    if not raw:
        raise RuntimeError("Missing historical snapshot")
    old = {str(r["A"]): r for r in raw["feed"] if re.fullmatch(ROW_KEY, str(r["A"]))}
    keys = set(old)
    keys.update(
        db.scalars(
            text(
                "SELECT source->>'A' FROM installation_rows "
                "WHERE (active OR source ? 'deleted_at') "
                "AND source->>'A' ~ :pattern"
            ),
            {"pattern": f"^{ROW_KEY}$"},
        )
    )
    db.rollback()
    ids = {int(k.split("_")[0]) for k in keys}
    leads = fetch(ids)
    fresh = expand(leads)
    print(
        "CRM leads, requested, absent, matched rows",
        len(leads),
        len(ids),
        len(ids - set(map(int, leads))),
        len(old.keys() & fresh.keys()),
    )

    print(
        "Differences",
        Counter(
            k
            for key in old.keys() & fresh.keys()
            for k in SOURCE
            if str(old[key][k]) != str(fresh[key][k]) and old[key][k] != fresh[key][k]
        ),
    )
    print(
        "Absent rows",
        Counter((k.endswith("_beton"), k in raw["unlinked"]) for k in old.keys() - fresh.keys()),
    )
    print(
        "Additional rows",
        Counter(
            (leads[k.split("_")[0]][1] in (142, 143), str(r["E"])[:4])
            for k, r in fresh.items()
            if k not in keys
        ),
    )
    return raw, leads, fresh, keys


def changes(existing, raw, leads, fresh, keys):
    """Never overwrite edits, legacy rows, or invent an identity from a project number."""
    archive = {str(r["A"]): r for r in raw["feed"]}
    received_at = datetime.now(timezone.utc).isoformat()
    for key in sorted(keys | fresh.keys()):
        identity = "id:" + key
        prior = existing.get(identity)
        lead = leads.get(key.split("_")[0])
        current = fresh.get(key)
        motor = key.endswith("_motorized")
        if key not in keys:
            if not lead or lead[0] not in PIPELINES or lead[1] == 143:
                continue
            # A newly discovered won deal can have just one of the two dates.
            # Admit both parts together, without backfilling old undated deals.
            if not motor and lead[1] == 142 and not current["E"]:
                sibling = key.removesuffix("_beton") if key.endswith("_beton") else key + "_beton"
                if sibling in keys or not fresh.get(sibling, {}).get("E"):
                    continue
        if not current and not prior and key not in archive:
            continue
        source = dict(prior or {})
        if prior is None:
            source["pending"] = True
            if key not in archive:
                source["received_at"] = received_at
            if key.endswith("_beton"):
                source["F"] = "Бетон"
        if motor and lead and not current:
            if not prior:
                continue
            source["motor_disabled"] = True
            source["pending"] = True
        elif current:
            source.pop("motor_disabled", None)
            source.pop("repair_cost", None)
            source.update(current)
            source.pop("unavailable", None)
        else:
            if not prior:
                source.update(archive[key])
            source["unavailable"] = True
        source["A"] = (prior or archive.get(key, {})).get("A", key)
        source["C"] = str(
            source.get("C")
            or (
                "Motorized без номера"
                if motor
                else "Бетон без номера"
                if key.endswith("_beton")
                else "Проект без номера"
            )
        )
        if source != prior:
            yield {"id": identity, "source": json.dumps(source, allow_nan=False)}


def number_key(value):
    return str(value or "").strip().casefold().removeprefix("#").strip()


def legacy_links(existing, leads):
    """Navigation only. Never use a number match to import or merge amounts."""
    by_number = {}
    for lead_id, (_, _, _, fields) in leads.items():
        number = number_key(fields.get(str(FIELDS["C"])))
        if number and any(c.isdigit() for c in number):
            by_number.setdefault(number, set()).add(lead_id)
    links = {}
    for identity, source in existing.items():
        if not identity.startswith("legacy:"):
            continue
        number = number_key(source.get("C"))
        matches = by_number.get(number, set()) | by_number.get(number.removesuffix(" бетон"), set())
        if len(matches) == 1:
            links[identity] = next(iter(matches))
    return links


def sync(db, apply):
    started = datetime.now(timezone.utc)
    if apply:
        # Commit the month before network I/O, including when CRM is offline.
        require_local(db)
        ensure_months(db, started.astimezone(ZONE).date())
    raw, leads, fresh, keys = pull(db)
    db.execute(text("SELECT pg_advisory_xact_lock(15672026)"))
    latest = db.execute(
        text("SELECT year,raw_rows FROM installation_snapshots ORDER BY imported_at DESC LIMIT 1")
    ).one()
    if latest.raw_rows != raw:
        raise RuntimeError("Snapshot changed while reading CRM")
    existing = dict(
        db.execute(
            text(
                "SELECT id,source FROM installation_rows "
                "WHERE active OR source ? 'deleted_at' FOR UPDATE"
            )
        ).all()
    )
    updates = list(changes(existing, raw, leads, fresh, keys))
    print(
        "New / changed",
        sum(i["id"] not in existing for i in updates),
        sum(i["id"] in existing for i in updates),
    )
    if not apply:
        db.rollback()
        return
    save_updates(
        db,
        updates,
        started,
        legacy_links(existing, leads),
        latest.year,
        routes({}, leads, keys, True),
    )
    db.commit()
    print("Synced", started.isoformat(), flush=True)


def routes(raw, leads, keys, full):
    result = {} if full else dict(raw.get("crm_routes", {}))
    for key in keys:
        result.pop(key.split("_")[0], None)
    result.update({key: list(lead[:2]) for key, lead in leads.items()})
    return result


def save_updates(db, updates, started, links, year, crm_routes):
    if updates:
        db.execute(
            text("""
          INSERT INTO installation_rows(id,source) VALUES (:id,CAST(:source AS jsonb))
          ON CONFLICT(id) DO UPDATE SET source=excluded.source,version=installation_rows.version+1
          WHERE installation_rows.active OR (installation_rows.source ? 'deleted_at'
            AND excluded.source->>'deleted_at' = installation_rows.source->>'deleted_at')
        """),
            updates,
        )
    db.execute(
        text("""
      UPDATE installation_snapshots SET raw_rows=raw_rows || CAST(:meta AS jsonb)
      WHERE year=:year
    """),
        dict(
            meta=json.dumps(
                {"crm_at": started.isoformat(), "legacy_links": links, "crm_routes": crm_routes}
            ),
            year=year,
        ),
    )


def main():
    from app.core.database import SessionLocal

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    while True:
        try:
            with SessionLocal() as db:
                sync(db, args.apply)
        except Exception as exc:
            if not args.watch:
                raise
            print("CRM sync failed", type(exc).__name__, flush=True)
        if not args.watch:
            return
        time.sleep(300)


if __name__ == "__main__":
    main()
