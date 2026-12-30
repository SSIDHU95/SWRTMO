"""Adapter for the `shortfall_reasons` table.

Live sync: shortfall_reasons_sync.gs. One row, re-pushed daily, covering a
DIFFERENT workbook than its name might suggest - "AVAILABILITY" (division-
wise machine availability + two fleet-utilization snapshots) and
"UTILISATION" (a flat per-machine-type table with its own Shortfall
remarks column) and "Machine wise short fall" (down-days, tamping vs
non-tamping, grouped by machine type). This is NOT the Daily Progress
shortfall-category log that run_pipeline.py's extract_shortfall_records
(base) reads (Task #53's still-open gap, ~15,000 Remarks rows classified
into 19 categories) - confirmed by the .gs file's own header comment
("NOT wired into any dashboard tab today"), and by this source's sheet
names simply not matching anything in input-data-specification.md. Synced
for later use, same as cumulative_failure/hq_summary/monthly_machine/
daily_positions. Payload shape:
    {
      "divisionAvailability": {"period", "headers", "rows", "total"},
      "fleetUtilizationSept": {"asOf", "headers", "rows"},
      "fleetUtilizationOct": {"asOf", "headers", "rows"},
      "machineWiseShortfall": {"tamping": {...}|None, "nonTamping": {...}|None}
    }

Kept as a thin, honest pass-through - see cumulative_failure.py's
docstring for why this project doesn't invent extraction logic for a
source no dashboard tab reads yet.
"""
import re

import supabase_client

TABLE = "shortfall_reasons"


def fetch_payload():
    return supabase_client.fetch_latest_payload(TABLE)


_NAME_COLUMNS = ("Machine Type & No.", "Machine No.", "Machine Type and No.")


def _machine(row):
    name = next((row[c] for c in _NAME_COLUMNS if row.get(c)), None)
    return re.sub(r"[^A-Z0-9]", "", str(name).upper()) if name else None


def keep_one_period(tables):
    """The sheet can hold the table of more than one period. If an earlier
    period arrives together with the present one, every machine is there
    twice and all its days are counted twice. The figures are cumulative, so
    the period with the most "Total days" is the present one: only its rows
    are kept.

    Acts only when at least half of the machines are repeated. A single
    repeated name is left as it is in the sheet.
    Returns (tables, number of periods found)."""
    seen, period_of, days = {}, {}, {}
    for t, table in (tables or {}).items():
        period = 0
        for i, row in enumerate((table or {}).get("rows") or []):
            name = _machine(row) if row.get("rowType") == "machine" else None
            if name:
                seen[name] = seen.get(name, 0) + 1
                period = max(period, seen[name])     # a name seen again: the next period has begun
                d = row.get("Total days")
                if isinstance(d, (int, float)) and not isinstance(d, bool):
                    days.setdefault(period, []).append(d)
            period_of[(t, i)] = period
    repeated = sum(1 for n in seen.values() if n > 1)
    if not repeated or repeated * 2 < len(seen) or not days:
        return tables, 1
    # The middle machine of each period; the one written first wins if equal.
    best = max(days, key=lambda n: (sorted(days[n])[len(days[n]) // 2], -n))
    return {t: dict(table, rows=[r for i, r in enumerate(table.get("rows") or []) if period_of[(t, i)] == best]) if table else table
            for t, table in tables.items()}, max(seen.values())


def extract_shortfall_reasons(payload):
    """-> {divisionAvailability, fleetUtilizationSept, fleetUtilizationOct,
    machineWiseShortfall}, unchanged from the live payload. Returns an
    all-empty shape if the payload is missing."""
    p = payload or {}
    machine_wise, periods = keep_one_period(p.get('machineWiseShortfall') or {})
    if periods > 1:
        print(f"WARN: shortfall sheet: tables of {periods} periods came together; only the latest is used.")
    return dict(
        divisionAvailability=p.get('divisionAvailability') or {},
        fleetUtilizationSept=p.get('fleetUtilizationSept') or {},
        fleetUtilizationOct=p.get('fleetUtilizationOct') or {},
        machineWiseShortfall=machine_wise,
    )
