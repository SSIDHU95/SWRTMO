"""Builds the track lines drawn on the website's two maps (Overview
network map and Infrastructure map). Added 1-Dec-2026 (Task #117).

Replaces the old method (sort each route's survey rows by km, keep 400
evenly spaced points, draw one line per route), which produced
criss-crossing lines wherever a route's km restarts or interleaves, drew
UP and DN lines (only ~6 m apart) on top of each other, and drew routes
that cover the same track (e.g. "JRU-UBL", "JRU-UBL UP", "JRU-UBL DN")
several times over.

What this module does, per run, from the live `rdps_points` rows:

1. Takes each route's rows in the survey sheet's own order (the `id`
   column), not sorted by km.
2. Drops rows whose coordinates jump away and straight back (a single
   wrong row, or a small block of rows pasted in the wrong place).
3. Breaks a route where consecutive rows are more than 2 km apart
   (nothing is drawn across a gap in the survey).
4. Simplifies each line to within 5 m of the survey and removes any
   remaining sharp back-and-forth spikes.
5. Draws every stretch of track ONCE: lines are taken in priority order
   (double-line routes first, UP before DN, longer first) and any part of
   a later line lying within 30 m of an already-drawn line is dropped.
6. Marks each stretch double or single from data/track_sections.json
   (taken from the SWR System Map's "Group-wise track details" table).
7. Adds the short pieces missing from the survey from
   data/track_osm_fills.json (© OpenStreetMap contributors, ODbL).
8. Joins a loose line end to the nearest other line when it is within
   700 m (station yards where two surveys stop short of each other).

Output keeps the existing `tracksByDiv` shape
({div: [{"sheet", "pts"}, ...]}) and adds "dbl": true on double-line
stretches; the website draws those as two parallel lines.

Standard library only (this pipeline runs without pip installs).
"""
import json
import math
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
SECTIONS_FILE = os.path.join(_HERE, '..', 'data', 'track_sections.json')
FILLS_FILE = os.path.join(_HERE, '..', 'data', 'track_osm_fills.json')

SPIKE_M = 150          # a jump longer than this that comes straight back is a wrong row
SPIKE_MAX_ROWS = 5
BLOCK_MAX_ROWS = 400   # stray pasted block, up to this many rows
GAP_M = 2000           # break the line across survey gaps longer than this
SIMPLIFY_M = 5         # drawn line stays within this distance of the survey
SAME_TRACK_M = 30      # parts of a line this close to an already-drawn line are not drawn again
JOIN_M = 700           # loose ends this close to another line are joined to it
MIN_PIECE_M = 150      # leftover pieces shorter than this are dropped


# ---------------------------------------------------------------------
# small geometry helpers (metres)
# ---------------------------------------------------------------------
def _dist(a, b):
    r = 6371000.0
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _seg_dist(p, a, b):
    """Distance from point p to segment a-b, metres (local flat approximation)."""
    k = 111320 * math.cos(math.radians(p[0]))
    ax, ay = (a[1] - p[1]) * k, (a[0] - p[0]) * 110540
    bx, by = (b[1] - p[1]) * k, (b[0] - p[0]) * 110540
    dx, dy = bx - ax, by - ay
    ll = dx * dx + dy * dy or 1e-9
    t = max(0.0, min(1.0, -(ax * dx + ay * dy) / ll))
    return math.hypot(ax + t * dx, ay + t * dy), t


def _simplify(pts, eps):
    """Douglas-Peucker on [lat, lon, ...] points, eps in metres."""
    if len(pts) < 3:
        return list(pts)
    k = 111320 * math.cos(math.radians(pts[0][0]))
    xy = [(p[1] * k, p[0] * 110540) for p in pts]
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        s, e = stack.pop()
        (x1, y1), (x2, y2) = xy[s], xy[e]
        dx, dy = x2 - x1, y2 - y1
        ll = math.hypot(dx, dy) or 1e-9
        best, bi = 0.0, None
        for i in range(s + 1, e):
            x, y = xy[i]
            d = abs(dy * x - dx * y + x2 * y1 - y2 * x1) / ll
            if d > best:
                best, bi = d, i
        if bi is not None and best > eps:
            keep[bi] = True
            stack += [(s, bi), (bi, e)]
    return [p for p, kp in zip(pts, keep) if kp]


def _remove_tips(pts):
    """Removes sharp back-and-forth spikes (a vertex where the line turns
    back on itself by more than ~110 degrees), worst first."""
    p = list(pts)
    while len(p) > 2:
        worst, wi = 1.0, None
        for i in range(1, len(p) - 1):
            a, b, c = p[i - 1], p[i], p[i + 1]
            k = 111320 * math.cos(math.radians(b[0]))
            v1 = ((b[1] - a[1]) * k, (b[0] - a[0]) * 110540)
            v2 = ((c[1] - b[1]) * k, (c[0] - b[0]) * 110540)
            n1, n2 = math.hypot(*v1), math.hypot(*v2)
            if n1 < 15 or n2 < 15:
                continue
            cs = (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)
            if cs < worst:
                worst, wi = cs, i
        if wi is None or worst >= -0.3:
            break
        del p[wi]
    return p


def _decode(s):
    """Google encoded-polyline (precision 5) -> [[lat, lon], ...]."""
    i, lat, lon, out = 0, 0, 0, []
    while i < len(s):
        vals = []
        for _ in range(2):
            shift = res = 0
            while True:
                b = ord(s[i]) - 63
                i += 1
                res |= (b & 0x1f) << shift
                shift += 5
                if b < 0x20:
                    break
            vals.append(~(res >> 1) if res & 1 else res >> 1)
        lat += vals[0]
        lon += vals[1]
        out.append([lat / 1e5, lon / 1e5])
    return out


# ---------------------------------------------------------------------
# rules (System Map) and fills (OpenStreetMap)
# ---------------------------------------------------------------------
def load_sections(path=SECTIONS_FILE):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def load_fills(path=FILLS_FILE):
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    out = []
    for p in data.get('pieces') or []:
        try:
            pts = _decode(p['line'])
        except (KeyError, IndexError, TypeError):
            continue
        if len(pts) >= 2:
            out.append(dict(id=p.get('id'), div=p.get('div'), double=bool(p.get('double')), pts=pts))
    return out


def _in_ranges(km, ranges):
    for lo, hi in ranges:
        if (lo is None or km >= lo) and (hi is None or km < hi):
            return True
    return False


def is_double(route, km, sections):
    rule = (sections.get('double') or {}).get(route)
    if rule is None:
        return False
    if rule == 'all':
        return True
    return _in_ranges(km, rule)


# ---------------------------------------------------------------------
# step 1-4: one route's survey rows -> clean lines
# ---------------------------------------------------------------------
def _km(r):
    return (r.get('km') or 0) + (r.get('distanceM') or 0) / 1000.0


def _remove_spikes(rows):
    out = list(rows)
    changed = True
    while changed:
        changed = False
        res, i = [], 0
        while i < len(out):
            res.append(out[i])
            if i + 1 < len(out):
                d1 = _dist(out[i]['ll'], out[i + 1]['ll'])
                if d1 > SPIKE_M:
                    back_within = max(SPIKE_M, 1.5 * min(d1, SPIKE_M * 3))
                    for k in range(1, SPIKE_MAX_ROWS + 1):
                        j = i + k + 1
                        if j >= len(out):
                            break
                        if _dist(out[i]['ll'], out[j]['ll']) < back_within and \
                                all(_dist(out[i]['ll'], out[m]['ll']) > SPIKE_M for m in range(i + 1, j)):
                            i = j - 1
                            changed = True
                            break
            i += 1
        out = res
    return out


def _remove_blocks(rows):
    """A block of rows whose km doesn't belong here (pasted in the wrong
    place) and after which the line carries on from where it left off."""
    res, i = [], 0
    while i < len(rows):
        res.append(rows[i])
        if i + 1 < len(rows) and _dist(rows[i]['ll'], rows[i + 1]['ll']) > 300:
            here = rows[i]['ch']
            for j in range(i + 2, min(len(rows), i + BLOCK_MAX_ROWS + 2)):
                if _dist(rows[i]['ll'], rows[j]['ll']) < SPIKE_M * 3 and abs(rows[j]['ch'] - here) < 3000:
                    if all(abs(q['ch'] - here) > 1500 for q in rows[i + 1:j]):
                        i = j - 1
                    break
        i += 1
    return res


def _split(rows):
    if not rows:
        return []
    segs = [[rows[0]]]
    for a, b in zip(rows, rows[1:]):
        if _dist(a['ll'], b['ll']) > GAP_M:
            segs.append([])
        segs[-1].append(b)
    return segs


def clean_route(rows):
    """-> list of lines, each [[lat, lon, km], ...], for one route's rows."""
    pts = []
    for n, r in enumerate(rows):
        if r.get('lat') is None or r.get('lon') is None:
            continue
        pts.append(dict(ll=(float(r['lat']), float(r['lon'])), ch=_km(r) * 1000,
                        order=(r.get('id') if r.get('id') is not None else n, n)))
    pts.sort(key=lambda q: q['order'])
    lines = []
    for seg in _split(_remove_blocks(_remove_spikes(pts))):
        if len(seg) < 2:
            continue
        line = [[q['ll'][0], q['ll'][1], q['ch'] / 1000.0] for q in seg]
        line = _remove_tips(_simplify(line, SIMPLIFY_M))
        if len(line) >= 2:
            lines.append(line)
    return lines


# ---------------------------------------------------------------------
# step 5: draw every stretch once
# ---------------------------------------------------------------------
class _Index:
    CELL = 0.002

    def __init__(self):
        self.grid = {}

    def add(self, line):
        for a, b in zip(line, line[1:]):
            n = max(1, int(_dist(a, b) / 150))
            cells = set()
            for i in range(n + 1):
                la = a[0] + (b[0] - a[0]) * i / n
                lo = a[1] + (b[1] - a[1]) * i / n
                cells.add((int(la / self.CELL), int(lo / self.CELL)))
            for c in cells:
                self.grid.setdefault(c, []).append((a, b))

    def near(self, p, tol):
        ci, cj = int(p[0] / self.CELL), int(p[1] / self.CELL)
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for a, b in self.grid.get((ci + di, cj + dj), ()):
                    if _seg_dist(p, a, b)[0] < tol:
                        return True
        return False


def _densify(line, step=40):
    out = [line[0]]
    for a, b in zip(line, line[1:]):
        n = max(1, int(_dist(a, b) / step))
        for i in range(1, n + 1):
            out.append([a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n,
                        a[2] + (b[2] - a[2]) * i / n])
    return out


def _length(line):
    return sum(_dist(a, b) for a, b in zip(line, line[1:]))


def _new_parts(line, index):
    d = _densify(line)
    parts, cur = [], []
    for i, q in enumerate(d):
        if not index.near(q, SAME_TRACK_M):
            if not cur and i > 0:
                cur.append(d[i - 1])      # start where the line leaves the existing one
            cur.append(q)
        elif cur:
            cur.append(q)                 # end where it meets the existing one
            parts.append(cur)
            cur = []
    if cur:
        parts.append(cur)
    return parts


def _split_by_status(part, route, sections):
    out, cur = [], [part[0]]
    st = is_double(route, part[0][2], sections)
    for q in part[1:]:
        s2 = is_double(route, q[2], sections)
        cur.append(q)
        if s2 != st:
            out.append((st, cur))
            cur, st = [q], s2
    out.append((st, cur))
    return out


# ---------------------------------------------------------------------
# step 8: join loose ends
# ---------------------------------------------------------------------
def _join_loose_ends(pieces):
    joins = 0
    for i, x in enumerate(pieces):
        for end in (0, -1):
            p = x['pts'][end]
            best_d, best_q = None, None
            for j, y in enumerate(pieces):
                if j == i:
                    continue
                q = y['pts']
                for a, b in zip(q, q[1:]):
                    if abs(a[0] - p[0]) > 0.02 or abs(a[1] - p[1]) > 0.02:
                        continue
                    d, t = _seg_dist(p, a, b)
                    if best_d is None or d < best_d:
                        best_d = d
                        best_q = [round(a[0] + t * (b[0] - a[0]), 5), round(a[1] + t * (b[1] - a[1]), 5)]
            if best_d is not None and 40 < best_d <= JOIN_M:
                if end == 0:
                    x['pts'].insert(0, best_q)
                else:
                    x['pts'].append(best_q)
                joins += 1
    return joins


# ---------------------------------------------------------------------
# public entry point
# ---------------------------------------------------------------------
_CACHE = {}


def _signature(rdps_by_div):
    sig = []
    for div in sorted(rdps_by_div or {}):
        pts = rdps_by_div[div] or []
        sig.append((div, len(pts), sum((p.get('id') or 0) for p in pts),
                    round(sum((p.get('lat') or 0) for p in pts), 4)))
    return tuple(sig)


def build_tracks(rdps_by_div, sections=None, fills=None):
    """-> {div: [{"sheet": name, "pts": [[lat, lon], ...], "dbl": bool}, ...]}"""
    use_cache = sections is None and fills is None
    if use_cache:
        sig = _signature(rdps_by_div)
        if sig in _CACHE:
            return _CACHE[sig]
    sections = load_sections() if sections is None else sections
    fills = load_fills() if fills is None else fills
    exclude = set(sections.get('exclude') or [])
    keep = sections.get('keepKmRange') or {}
    drop = sections.get('dropKmRange') or {}
    doubles = sections.get('double') or {}

    by_route = {}
    for div, pts in (rdps_by_div or {}).items():
        for p in pts or []:
            route = p.get('route')
            if route and route not in exclude:
                by_route.setdefault(route, (div, []))[1].append(p)

    def priority(route):
        up = route.upper()
        p = 0.0 if route in doubles else 1.0
        if ' DN' in up or '(DN)' in up:
            p += 0.5
        return (p, -len(by_route[route][1]), route)

    candidates = []   # (route, div, line, fill_double or None)
    for route in sorted(by_route, key=priority):
        div, rows = by_route[route]
        if route in keep:
            lo, hi = keep[route]
            rows = [r for r in rows if (lo is None or _km(r) >= lo) and (hi is None or _km(r) <= hi)]
        if route in drop:
            lo, hi = drop[route]
            rows = [r for r in rows if not (lo < _km(r) < hi)]
        for line in clean_route(rows):
            candidates.append((route, div, line, None))
    for f in fills:
        candidates.append((f['id'], f['div'], [[a, b, 0.0] for a, b in f['pts']], f['double']))

    index = _Index()
    pieces = []
    for route, div, line, fill_double in candidates:
        parts = [p for p in _new_parts(line, index) if _length(p) > MIN_PIECE_M]
        for part in parts:
            index.add(part)
            if fill_double is None:
                split = _split_by_status(part, route, sections)
            else:
                split = [(fill_double, part)]
            for dbl, sub in split:
                if len(sub) < 2:
                    continue
                pts = _remove_tips([[round(q[0], 5), round(q[1], 5)]
                                    for q in _simplify(sub, SIMPLIFY_M)])
                if len(pts) >= 2:
                    pieces.append(dict(div=div, sheet=route, dbl=bool(dbl), pts=pts))

    _join_loose_ends(pieces)

    out = {div: [] for div in (rdps_by_div or {})}
    for x in pieces:
        out.setdefault(x['div'], []).append(dict(sheet=x['sheet'], pts=x['pts'], dbl=x['dbl']))
    if use_cache:
        _CACHE.clear()
        _CACHE[sig] = out
    return out
