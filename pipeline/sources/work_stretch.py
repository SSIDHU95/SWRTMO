"""Chainage (linear referencing) on the RDPS survey, for the Live Machine Map.

Added 21-Dec-2026. Two things:

1. Station chainage: every RDPS station row carries its route, whole km and
   metres (KM + "Distance (m)" columns), so a station's chainage on each
   route it lies on is exact. Shown on the map as km/metres rounded to the
   nearest 100 m (e.g. 24/200); kept exact here.

2. Work stretch: a Daily Progress row gives the block section (e.g.
   "BLRR-BPHI") and "worked at km" from/to as decimal km (198.4 = 198/400).
   The stretch is drawn along the surveyed RDPS line, never as a straight
   line, and only when it can be placed with confidence:
     - route: an RDPS route on which two stations named in the block
       section both lie, with the worked km between their chainages
       (1 km tolerance). UP/DN chosen from the line text (U/L, UP, D/L,
       DN); if the line is not stated the stretch is marked
       "line not stated".
     - geometry: the route's survey points in sheet order, each with
       chainage = km*1000 + metres; the stretch is every point whose
       chainage lies between the two worked chainages, with both ends
       interpolated between the neighbouring survey points. A jump of more
       than 300 m between consecutive points (a chainage discontinuity)
       breaks the line rather than joining across it.
     - yard work (one station named, km within 2 km of it, or the km is a
       yard-line chainage): no stretch, a station-level marker only.
     - anything else: no stretch, with the reason given.
   Reported progress is kept separately from the drawn span; the two can
   legitimately differ.
"""
import math
import re

STEP_M = 50          # chainage index keeps a point every ~50 m of chainage
JUMP_M = 300         # consecutive points further apart than this in chainage = discontinuity
BRACKET_M = 1000     # worked km may lie up to 1 km outside the two stations' chainages
YARD_M = 2000        # single named station: worked km within 2 km of it = work at that station


def chainage_m(km, metres):
    try:
        return float(km) * 1000 + float(metres or 0)
    except (TypeError, ValueError):
        return None


def fmt_chainage(ch):
    """198400.0 -> '198/400' (nearest 100 m; 950 m and above rolls to the next km)."""
    if ch is None:
        return None
    r = int(round(ch / 100.0)) * 100
    return f"{r // 1000}/{r % 1000:03d}"


def fmt_exact(ch):
    """198775.0 -> '198/775' (to the metre, for worked km as recorded)."""
    if ch is None:
        return None
    r = int(round(ch))
    return f"{r // 1000}/{r % 1000:03d}"


def build_chain_index(rdps_by_div):
    """-> {route: {"div", "pts": [[lat, lon, chainage_m], ...]}} in survey (sheet) order,
    thinned to about one point per STEP_M of chainage."""
    out = {}
    for div, pts in (rdps_by_div or {}).items():
        rows = sorted((p for p in pts or [] if p.get('lat') is not None and p.get('lon') is not None),
                      key=lambda p: (p.get('route') or '', p.get('id') or 0))
        for p in rows:
            ch = chainage_m(p.get('km'), p.get('distanceM'))
            if ch is None:
                continue
            r = out.setdefault(p['route'], {'div': div, 'pts': []})['pts']
            if r and abs(ch - r[-1][2]) < STEP_M and abs(ch - r[-1][2]) <= JUMP_M:
                continue
            r.append([round(p['lat'], 6), round(p['lon'], 6), round(ch, 1)])
    return out


def station_chainages(rdps_by_div):
    """-> {code: [{"route", "ch"}, ...]} one entry per route the station is surveyed on."""
    out = {}
    for div, pts in (rdps_by_div or {}).items():
        for p in pts or []:
            code = (p.get('stationCode') or '').strip().upper()
            ch = chainage_m(p.get('km'), p.get('distanceM'))
            if not code or ch is None:
                continue
            lst = out.setdefault(code, [])
            if not any(x['route'] == p.get('route') for x in lst):
                lst.append(dict(route=p.get('route'), ch=round(ch, 1)))
    return out


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _line_of(text):
    t = (text or '').upper()
    if re.search(r'\bU/?L\b|\bUP\b', t):
        return 'UP'
    if re.search(r'\bD/?L\b|\bDN\b|\bDOWN\b', t):
        return 'DN'
    return None


def _route_line(route):
    t = (route or '').upper()
    if re.search(r'\bUP\b|\(UP\)', t):
        return 'UP'
    if re.search(r'\bDN\b|\(DN\)', t):
        return 'DN'
    return None


def _extract(pts, a, b):
    """Geometry between chainages a < b along one route's points -> list of polylines."""
    lines, cur = [], []
    def interp(p, q, ch):
        t = (ch - p[2]) / (q[2] - p[2]) if q[2] != p[2] else 0
        return [round(p[0] + (q[0] - p[0]) * t, 6), round(p[1] + (q[1] - p[1]) * t, 6)]
    for i in range(1, len(pts)):
        p, q = pts[i - 1], pts[i]
        if abs(q[2] - p[2]) > JUMP_M:
            if len(cur) > 1:
                lines.append(cur)
            cur = []
            continue
        lo, hi = min(p[2], q[2]), max(p[2], q[2])
        if hi < a or lo > b:
            if len(cur) > 1:
                lines.append(cur)
            cur = []
            continue
        if not cur:
            start = p[2] if a <= p[2] <= b else (a if p[2] < a else b)
            cur.append([p[0], p[1]] if start == p[2] else interp(p, q, start))
        end = q[2] if a <= q[2] <= b else (b if q[2] > b else a)
        cur.append([q[0], q[1]] if end == q[2] else interp(p, q, end))
        if not (a <= q[2] <= b):
            if len(cur) > 1:
                lines.append(cur)
            cur = []
    if len(cur) > 1:
        lines.append(cur)
    return lines


def locate_work(machine, chain_index, st_chain, new_lines=None):
    """locate_on() on the survey first. If that gives no stretch, the lines under construction
    are tried: `new_lines` is (chain index, station chainages) from new_lines.chain_routes()."""
    out = locate_on(machine, chain_index, st_chain)
    if new_lines and out['kind'] != 'section':
        other = locate_on(machine, *new_lines)
        if other['kind'] == 'section':
            return dict(other, line='line under construction')
    return out


def locate_on(machine, chain_index, st_chain):
    """-> {"kind": "section"|"yard"|"none", ...} for one Daily Progress row."""
    block = str(machine.get('block') or machine.get('blockSection') or '')
    linetxt = block + ' ' + str(machine.get('line') or machine.get('majorSection') or '')
    k1, k2 = _num(machine.get('kmFrom', machine.get('locationFrom'))), _num(machine.get('kmTo', machine.get('locationTo')))
    codes = [c for c in re.findall(r'[A-Z]{2,5}', block.upper()) if c in st_chain]
    if k1 is None or k2 is None:
        return dict(kind='none', reason='No worked km in the Daily Progress')
    a, b = sorted((k1 * 1000, k2 * 1000))
    cands = []
    for i in range(len(codes)):
        for j in range(i + 1, len(codes)):
            for x in st_chain[codes[i]]:
                for y in st_chain[codes[j]]:
                    if x['route'] == y['route'] and x['route'] in chain_index:
                        lo, hi = sorted((x['ch'], y['ch']))
                        if lo - BRACKET_M <= a and b <= hi + BRACKET_M:
                            cands.append((x['route'], hi - lo))
    if cands:
        want = _line_of(linetxt)
        routes = sorted(set(cands), key=lambda c: c[1])
        pick = [r for r, _ in routes if want and _route_line(r) == want] or [r for r, _ in routes]
        route = pick[0]
        rl = _route_line(route)
        if want and rl == want:
            line = want
        elif rl is None:
            line = (f'{want} line stated; RDPS has one survey line here' if want else 'RDPS has one survey line here')
        else:
            line = 'line not stated'
        geom = _extract(chain_index[route]['pts'], a, b)
        if geom:
            return dict(kind='section', route=route, line=line, chFrom=fmt_exact(a), chTo=fmt_exact(b),
                        pts=geom, stations=[codes[0], codes[-1]] if len(codes) > 1 else codes)
        return dict(kind='none', reason='Survey line has a gap at these chainages')
    for c in codes:
        for x in st_chain[c]:
            if abs(x['ch'] - a) <= YARD_M:
                return dict(kind='yard', station=c, chFrom=fmt_exact(a), chTo=fmt_exact(b))
    if codes and (len(set(codes)) == 1 or re.search(r'\bYD\b|YARD', block.upper())):
        return dict(kind='yard', station=codes[0], reason='Km is a yard or local chainage; shown at the station')
    if codes:
        return dict(kind='none', reason='Worked km does not lie between the block section stations on any RDPS route')
    return dict(kind='none', reason='Block section stations not found in the RDPS survey')
