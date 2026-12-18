"""Adapter for the `rdps_points` table.

Live sync: rdps_sync.gs - three standalone copies (one per division:
MYS/SBC/UBL), run BY HAND whenever a fresh survey-correction pass is
ready, not on a daily trigger. Static track-survey data: one real row per
KM/station point (not the {id, payload jsonb, updated_at} shape every
other sync in this project uses), columns: division, route, km,
distance_m, lat, lon, station_code, station_name, review_notes. Feeds the
SWR Network Map tab's station database - not read by run_pipeline.py's
run() at all (the Network Map is a separate concept doc/prototype -
docs/network-map-tab-concept.md - not yet wired into the main
aggregation payload).

Uses supabase_client.fetch_rows() rather than fetch_latest_payload() since
this table has no `payload` column to unwrap.
"""
import re

import supabase_client

TABLE = "rdps_points"


RDPS_FETCH_BUDGET_SECONDS = 240


def fetch_rows(division=None):
    """-> list of raw rdps_points rows. Pass division='MYS'/'SBC'/'UBL' to
    fetch just one division's points (cheaper - this table can hold tens
    of thousands of rows across all three); omit for everything.

    Fixed 14-Nov-2026: this table holds ~430,000 rows total (UBL 210,502
    / SBC 173,018 / MYS 46,850) - far past supabase_client.fetch_rows()'s
    old default `limit=20000`, which silently truncated every call here
    to a small fraction of one division. `limit` is now raised well past
    the real total (the fetch still stops as soon as a page comes back
    short, via the pagination fix in supabase_client.fetch_rows() itself,
    so this is just a safety ceiling, not the actual request size).

    Fixed 26-Nov-2026: passes a stable `order` through to
    supabase_client.fetch_rows() now - see that function's own 26-Nov-2026
    docstring entry for why an unordered paginated fetch of this many rows
    could silently skip/duplicate rows (confirmed: it was).

    Changed 1-Dec-2026 (Task #117): also fetches `id` (the survey sheet's
    own row order), with `id` added as the last sort key so rows sharing
    a km come back in a fixed order. The station list keeps reading rows
    in the same division/route/km order as before; the track builder
    (sources/track_network.py) re-sorts each route by `id` itself."""
    params = f"&division=eq.{division}" if division else ""
    return supabase_client.fetch_rows(
        TABLE,
        select="id,division,route,km,distance_m,lat,lon,station_code,station_name,review_notes",
        params=params,
        limit=500000,
        order="division,route,km,id",
        # Added 19-Dec-2026: a normal full fetch takes about 2 minutes. If
        # Supabase is so slow that it needs more than 4, this fetch gives
        # up (the map/infra map are left out for the day) rather than let
        # page retries push the whole daily refresh past its 15-minute
        # limit. Worst case, both callers each use 4 min + one page.
        time_budget_seconds=RDPS_FETCH_BUDGET_SECONDS,
    )


def _is_depot_tab(route):
    return bool(re.match(r'^\s*depots?\s*$', str(route or ''), re.I))


def extract_points(rows):
    """-> {division: [{"id","route","km","distanceM","lat","lon","stationCode",
    "stationName","reviewNotes"}, ...], ...}, grouped by division and
    reshaped to camelCase keys (matching this pipeline's own output-field
    naming convention elsewhere) rather than the raw snake_case column
    names Supabase returns."""
    out = {}
    for r in rows or []:
        div = r.get('division')
        if not div:
            continue
        # Added 19-Dec-2026: depots are kept in their own sheet
        # (sources/depot_locations.py), never in a division's RDPS sheet.
        # If a "Depots" tab was ever synced in with the survey routes, its
        # rows are not track or station points -- leave them out so they
        # can never draw a false track line or count under a division.
        if _is_depot_tab(r.get('route')):
            continue
        out.setdefault(div, []).append(dict(
            id=r.get('id'), route=r.get('route'), km=r.get('km'), distanceM=r.get('distance_m'),
            lat=r.get('lat'), lon=r.get('lon'), stationCode=r.get('station_code'),
            stationName=r.get('station_name'), reviewNotes=r.get('review_notes'),
        ))
    return out
