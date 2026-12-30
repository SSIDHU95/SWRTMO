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
from sources import new_lines

TABLE = "rdps_points"


RDPS_FETCH_BUDGET_SECONDS = 240


SELECT = "id,division,route,km,distance_m,lat,lon,station_code,station_name,review_notes"


def fetch_rows(division=None):
    """-> list of raw rdps_points rows, in the order division, route, km,
    id -- exactly the order the database's own `order=division,route,km,id`
    gives. Pass division='MYS'/'SBC'/'UBL' to fetch just one division's
    points; omit for everything.

    History: 14-Nov-2026 paging past the 1000-row cap; 26-Nov-2026 a
    stable sort so no row is skipped or repeated; 1-Dec-2026 `id` added
    as the last sort key (the survey sheet's own row order).

    Changed 19-Dec-2026: that sorted, offset-paged download made the
    database sort the whole ~430,000-row table again for each of its ~431
    pages; it had grown to about 4 minutes and stopped at its 4-minute
    limit on 19-Dec-2026 (the map was left out). Now:
      1. every row is fetched in `id` order by
         supabase_client.fetch_rows_by_id() (primary-key index, no sort,
         four parts side by side, row count checked);
      2. for each division + route that has a station code, the database
         is asked to sort one of its rows by division, route
         (`id=in.(...)&order=division,route`, one small request); and
      3. order_like_database() puts all rows in division, route, km, id
         order, taking the order of divisions and routes from step 2.
    Why step 2: route names are text, and the database may sort text
    differently from Python (spaces, punctuation, upper/lower case) --
    on this data it does change results. The station list keeps the FIRST
    row of each station code in this order
    (network_map.build_stations_from_rdps), so the order of routes that
    hold station codes must be exactly the database's. Within a route the
    order is by numbers (km, id), which sort the same everywhere. The track
    builder sorts routes and points itself, so the order of rows without a
    station code does not change any line.

    If the new download fails for any reason other than its time limit
    (for example a request the server does not accept), the old sorted
    download is used for that run, so a run is never worse than before."""
    params = f"&division=eq.{division}" if division else ""
    try:
        rows = supabase_client.fetch_rows_by_id(
            TABLE, select=SELECT, params=params,
            time_budget_seconds=RDPS_FETCH_BUDGET_SECONDS,
        )
        return order_like_database(rows, _route_order_rows(rows))
    except supabase_client.SupabaseFetchError as e:
        if 'time limit' in str(e):
            raise
        supabase_client.log(f"WARN: fast rdps_points download failed ({e}); using the old sorted download this run.")
        return supabase_client.fetch_rows(
            TABLE, select=SELECT, params=params, limit=500000,
            order="division,route,km,id", time_budget_seconds=RDPS_FETCH_BUDGET_SECONDS,
        )


def _has_station_code(r):
    # Same test as network_map.build_stations_from_rdps(): blank or
    # spaces-only codes are not stations.
    return bool((r.get('station_code') or '').strip())


def _route_order_rows(rows):
    """One row per division + route that holds a station code, sorted by
    the database itself (division, route). -> [{"id","division","route"}]"""
    rep = {}
    for r in rows:
        if _has_station_code(r):
            rep.setdefault((r.get('division'), r.get('route')), r['id'])
    if not rep:
        return []
    ids = ",".join(str(i) for i in sorted(rep.values()))
    got = supabase_client.fetch_rows(
        TABLE, select="id,division,route", params=f"&id=in.({ids})",
        limit=len(rep) + 1, order="division,route",
        time_budget_seconds=RDPS_FETCH_BUDGET_SECONDS,
    )
    if len(got) != len(rep):
        raise supabase_client.SupabaseFetchError(
            f"rdps_points route order: asked for {len(rep)} rows, received {len(got)}.")
    return got

def order_like_database(rows, station_rows):
    """Sort `rows` by division, route, km, id, where the order of divisions
    and routes is the order in which they first appear in `station_rows`
    (rows already in the database's own division, route order). Divisions/routes with no
    station row follow in plain text order -- they hold no station code,
    so their place changes no station and no track line. Missing values
    sort last, as in the database (ascending order puts NULLs last)."""
    div_rank, route_rank = {}, {}
    for r in station_rows or []:
        d = r.get('division')
        div_rank.setdefault(d, len(div_rank))
        route_rank.setdefault((d, r.get('route')), len(route_rank))
    n_div, n_route = len(div_rank), len(route_rank)

    def text_key(v):
        return (1, '') if v is None else (0, v)

    def key(r):
        d, rt, km, rid = r.get('division'), r.get('route'), r.get('km'), r.get('id')
        dk = (0, div_rank[d], (0, '')) if d in div_rank else (1, n_div, text_key(d))
        rk = (0, route_rank[(d, rt)], (0, '')) if (d, rt) in route_rank else (1, n_route, text_key(rt))
        kk = (1, 0.0) if km is None else (0, float(km))
        ik = (1, 0) if rid is None else (0, rid)
        return (dk, rk, kk, ik)

    return sorted(rows or [], key=key)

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
        # Tabs of new lines (names start with NEW) are read by sources/new_lines.py only.
        if _is_depot_tab(r.get('route')) or new_lines.is_new_tab(r.get('route')):
            continue
        out.setdefault(div, []).append(dict(
            id=r.get('id'), route=r.get('route'), km=r.get('km'), distanceM=r.get('distance_m'),
            lat=r.get('lat'), lon=r.get('lon'), stationCode=r.get('station_code'),
            stationName=r.get('station_name'), reviewNotes=r.get('review_notes'),
        ))
    return out
