"""Synthetic, deterministic rows through the real dashboard calculation."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.installation.report import report

records = []
for m, sales in enumerate([168, 170, 272, 50, 158, 130, 146, 185, 130, 169, 156, 87], 1):
    for kind, share in [("New Cage", 0.8), ("Repair", 0.05), ("Motorized", 0.15), ("Бетон", 0.25)]:
        income = int(sales * share * 1000)
        source = dict(
            C=str(len(records)),
            E=f"2026-{m:02}-01",
            F=kind,
            L=income,
            Z=round(income * (0.32 + (m % 4) * 0.03)),
            AB=round(income * (0.15 + m % 5 * 0.02)),
            X=350,
            V=600,
        )
        records.append(dict(id=f"manual:{len(records)}", source=source, edits={}, version=1))
    records.append(
        dict(
            id=f"other:2026-{m:02}",
            source=dict(C="Expenses", E=f"2026-{m:02}-01", Z=3100),
            edits={},
            version=1,
        )
    )
data = report(records, 2026, [200000] + [250000] * 7 + [270000, 290000, 300000, 310000])
print(json.dumps(dict(**data, year=2026, years=[2026], month=12, review=[], unmatched=0)))
