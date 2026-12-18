"""Adapter for the `depot_locations` table (added 19-Dec-2026).

Live sync: depot_locations_sync.gs, which reads the separate "Depots"
Google Sheet (one row per track machine depot / workshop: Latitude,
Longitude, Depot Code, Depot Name) and pushes one row a day. The office
keeps the depots in their own sheet, NOT in any division's RDPS survey
sheet, so that:
  * a depot is never mistaken for a surveyed track route or counted as
    part of the division whose file it happened to sit in, and
  * a new or moved depot reaches the website the same day, without
    re-syncing a whole RDPS division.

Payload shape (as pushed by the sync):
    {"depotCount": 3,
     "depots": [{"code": "<code, e.g. ZBD/YPR>", "name": "<depot name>",
                 "lat": <decimal degrees>, "lon": <decimal degrees>}, ...]}

Used by sources/network_map.py to place the depot pins at the office's
exact coordinates with the office's own names. If this table is missing
or empty (e.g. before its SQL has been run), or a row is unusable, the
map keeps its built-in depot positions for those depots -- nothing is
dropped and nothing is guessed.
"""
import re

import supabase_client

TABLE = "depot_locations"

# A coordinate outside this box cannot be a depot used by this zone's
# machines (the box covers mainland India with margin) -- most likely a
# swapped or mistyped Latitude/Longitude, so the row is skipped and the
# built-in position, if any, is kept.
LAT_RANGE = (6.0, 37.5)
LON_RANGE = (68.0, 98.0)


def fetch_payload():
    """-> (payload, updated_at), or (None, None) if the table has no rows
    yet. Network/HTTP errors (including the table not existing yet)
    propagate as supabase_client.SupabaseFetchError for the caller to
    degrade on."""
    got = supabase_client.fetch_latest_payload(TABLE, required=False)
    if not got:
        return None, None
    return got


def canon_code(code):
    """'STMRD / UBL', 'stmrd/ubl ' -> 'STMRD/UBL'. Upper case, single
    spaces, no spaces around '/'. Returns '' for a blank code."""
    s = re.sub(r'\s+', ' ', str(code or '')).strip().upper()
    return re.sub(r'\s*/\s*', '/', s)


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def extract_depots(payload):
    """-> {"depots": {canon_code: {"code", "name", "lat", "lon"}},
           "skipped": ["<reason>", ...]}

    Keeps the sheet's row order (first row wins if a code is listed
    twice). A row with no code, or a coordinate that is missing, not a
    number or outside India, is skipped with a reason -- never
    repaired or guessed."""
    depots, skipped = {}, []
    rows = (payload or {}).get('depots') if isinstance(payload, dict) else None
    for i, d in enumerate(rows or [], start=1):
        if not isinstance(d, dict):
            skipped.append(f"entry {i}: not a depot record")
            continue
        code = canon_code(d.get('code'))
        if not code:
            skipped.append(f"entry {i}: no depot code")
            continue
        lat, lon = _num(d.get('lat')), _num(d.get('lon'))
        if lat is None or lon is None:
            skipped.append(f"{code}: latitude/longitude missing or not a number")
            continue
        if not (LAT_RANGE[0] <= lat <= LAT_RANGE[1] and LON_RANGE[0] <= lon <= LON_RANGE[1]):
            skipped.append(f"{code}: {lat}, {lon} is outside India (latitude and longitude swapped?)")
            continue
        if code in depots:
            skipped.append(f"{code}: listed more than once -- first row used")
            continue
        name = re.sub(r'\s+', ' ', str(d.get('name') or '')).strip() or None
        depots[code] = dict(code=code, name=name, lat=lat, lon=lon)
    return dict(depots=depots, skipped=skipped)
