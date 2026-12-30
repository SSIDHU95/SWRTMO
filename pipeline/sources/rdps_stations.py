"""Stations of the three RDPS survey sheets, sent every morning.

Table `rdps_stations` (one payload): {version, divisions: {UBL|SBC|MYS: [{route, n (row in
the sheet), km, dist, lat, lon, code, name, doubt?, far?}]}}, written by
rdps_stations_sync.gs.

`rdps_points` holds the full survey (about 430,000 points) and is copied by hand, so a
corrected station code, name or position did not reach the maps. The station rows are now
taken from here; the survey points still give the track lines and the chainage of works.

For every division in the payload its rows replace the station rows of the survey as a
whole, so a station that was removed or renamed in the sheet disappears as well. A division
that is missing, or far smaller than in the survey, keeps the survey's stations. With an
unchanged sheet the result is the same as from the survey alone: routes keep the
database's order, and rows inside a route go by km and then by their order in the sheet.

A station often stands on two or more routes, and the map takes the first of its rows. A
row that was corrected in the sheet therefore goes before the rows that were not, so one
correction is enough.
"""
import math

import supabase_client
from sources import new_lines

TABLE = "rdps_stations"
LEAST_SHARE = 0.6     # a division with fewer stations than this share of the survey's is not used
JUMP_KM = 3           # see _typing_mistake()
MOVED_KM = 0.01       # a position changed by more than this counts as corrected


def fetch_payload():
    return supabase_client.fetch_latest_payload(TABLE)


def _code(p):
    return (p.get('stationCode') or '').strip()


def _km(a, b):
    r = math.radians
    h = math.sin(r(b['lat'] - a['lat']) / 2) ** 2 + math.cos(r(a['lat'])) * math.cos(r(b['lat'])) * math.sin(r(b['lon'] - a['lon']) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def _num(v):
    """Fifteen digits, as in the survey table, so an unchanged value stays equal."""
    if v is None:
        return None
    x = float(f'{float(v):.15g}')
    return int(x) if x.is_integer() else x


def _placed(p):
    return p.get('lat') is not None and p.get('lon') is not None


def _typing_mistake(p, src, earlier):
    """The position cannot be used: missing or outside the railway, or it is far from the
    track beside it and also far from the station's earlier place on the same route."""
    if src.get('doubt') or not _placed(p):
        return True
    return bool(src.get('far')) and bool(earlier) and min(_km(p, e) for e in earlier) > JUMP_KM


def merge(rdps_by_div, payload):
    """-> (stations_by_div, note). `rdps_by_div` is rdps_points.extract_points(rows);
    stations_by_div has the same shape and holds only rows with a station code."""
    given = (payload or {}).get('divisions') or {}
    out, note = {}, dict(used=[], kept=[], mistakes=0, corrected=0, new=0, gone=0)
    for div, pts in (rdps_by_div or {}).items():
        old = [p for p in pts or [] if _code(p)]
        rows = [s for s in given.get(div) or [] if (s.get('code') or '').strip() and not new_lines.is_new_tab(s.get('route'))]
        codes_old, codes_new = {_code(p) for p in old}, {s['code'].strip() for s in rows}
        if not rows or len(codes_new) < LEAST_SHARE * len(codes_old):
            out[div] = old
            note['kept'].append(div)
            continue
        rank, before = {}, {}
        for p in old:
            route = (p.get('route') or '').strip()
            rank.setdefault(route, len(rank))
            if _placed(p):
                before.setdefault((_code(p), route), []).append(p)
        got = []
        for s in rows:
            route, code = (s.get('route') or '').strip(), s['code'].strip()
            p = dict(id=None, route=s.get('route'), km=_num(s.get('km')), distanceM=_num(s.get('dist')), lat=_num(s.get('lat')), lon=_num(s.get('lon')),
                     stationCode=code, stationName=(s.get('name') or '').strip() or None, reviewNotes=None)
            earlier = before.get((code, route)) or []
            if _typing_mistake(p, s, earlier):
                note['mistakes'] += 1
                if not earlier:
                    continue
                p['lat'], p['lon'] = earlier[0]['lat'], earlier[0]['lon']
            corrected = bool(earlier) and (min(_km(p, e) for e in earlier) > MOVED_KM or p['stationName'] not in {(e.get('stationName') or '').strip() or None for e in earlier})
            note['corrected'] += corrected
            km = p['km']
            got.append(((not corrected, rank.get(route, len(rank)), route if route not in rank else '', km is None, km or 0.0, s.get('n') or 0), p))
        out[div] = [p for _, p in sorted(got, key=lambda x: x[0])]
        note['used'].append(div)
        now = {_code(p) for p in out[div]}
        note['new'] += len(now - codes_old)
        note['gone'] += len(codes_old - now)
    # Commissioned stations of the new lines, unless the station is in the survey sheets already.
    known, note['opened'] = {_code(p) for pts in out.values() for p in pts}, 0
    for div, pts in new_lines.opened_stations(payload).items():
        for p in pts:
            if div in out and p['stationCode'] not in known:
                known.add(p['stationCode'])
                out[div].append(p)
                note['opened'] += 1
    return out, note
