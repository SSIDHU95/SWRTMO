"""New lines and doubling works for the Infrastructure map.

Input: `newLines` in the payload of table `rdps_stations`, written by rdps_stations_sync.gs:
{lines: [{tab, div, rows: [{n, km, dist, lat, lon, code, name, status, place}]}],
 doubling: [{work, type, div, from, to, km, status, note}]}
The tabs have the columns of the RDPS sheets and a "Status up to this station". Their names
start with NEW. They are kept apart from the surveyed routes everywhere (is_new_tab()), so a
station of a line that is not open never appears as an ordinary station.

Two tabs join into one line where the last station and km of one are the first of the
other (a line that crosses two divisions). A commissioned stretch follows the surveyed track
where there is one. Doubling needs no position: it follows the track between two stations.
A place that is marked Approximate in the sheet, or is blank and worked out from the km,
carries `approx`.
"""
import heapq
import math
import re

MATCH_KM = 1.4        # a station this close to the track is taken to stand on it


def is_new_tab(route):
    return bool(re.match(r'^\s*(copy of\s+)?new\b', str(route or ''), re.I))


def _km(a, b):
    r = math.radians
    h = math.sin(r(b[0] - a[0]) / 2) ** 2 + math.cos(r(a[0])) * math.cos(r(b[0])) * math.sin(r(b[1] - a[1]) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def _length(pts):
    return sum(_km(a, b) for a, b in zip(pts, pts[1:]))


def status_key(text):
    t = str(text or '').lower()
    for word, key in (('commission', 'C'), ('target', 'T'), ('progress', 'W'), ('start', 'B'), ('balance', 'B'), ('propos', 'P')):
        if word in t:
            return key
    return 'N'


def _number(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _stations(tab):
    """Stations of one tab in km order. Rows without a km or a name are left out."""
    out = []
    for r in tab.get('rows') or []:
        km, name = _number(r.get('km')), (r.get('name') or r.get('code') or '').strip()
        if km is None or not name:
            continue
        lat, lon = _number(r.get('lat')), _number(r.get('lon'))
        placed = lat is not None and lon is not None and 11 <= lat <= 19 and 73 <= lon <= 80
        out.append(dict(name=name, code=(r.get('code') or '').strip().upper(), km=round(km + (_number(r.get('dist')) or 0) / 1000, 3),
                        st=status_key(r.get('status')), lat=lat if placed else None, lon=lon if placed else None,
                        approx=placed and 'approx' in str(r.get('place') or '').lower()))
    return sorted(out, key=lambda s: s['km'])


def _fill(stations):
    """A blank place between two known ones is worked out from the km and marked approximate.
    Stations beyond the last known place cannot be drawn and are left without one."""
    def far(s, o):
        return _km((s['lat'], s['lon']), (o['lat'], o['lon'])) > 1.5 * abs(s['km'] - o['km']) + 3

    known = [i for i, s in enumerate(stations) if s['lat'] is not None]
    # A place that is much too far from the stations on both sides is a typing mistake.
    wrong = [i for h, i, j in zip(known, known[1:], known[2:]) if far(stations[i], stations[h]) and far(stations[i], stations[j]) and not far(stations[h], stations[j])]
    for i in wrong:
        stations[i].update(lat=None, lon=None, approx=False)
    known = [i for i in known if i not in wrong]
    for a, b in zip(known, known[1:]):
        p, q = stations[a], stations[b]
        for s in stations[a + 1:b]:
            t = (s['km'] - p['km']) / ((q['km'] - p['km']) or 1)
            s.update(lat=round(p['lat'] + t * (q['lat'] - p['lat']), 5), lon=round(p['lon'] + t * (q['lon'] - p['lon']), 5), approx=True)
    return stations


def _joined(tabs):
    lines = [dict(divs=[t.get('div')], stations=[dict(s, div=t.get('div')) for s in _stations(t)]) for t in tabs]
    lines = [x for x in lines if len(x['stations']) > 1]
    same = lambda a, b: a['name'].lower() == b['name'].lower() and abs(a['km'] - b['km']) < 0.05
    again = True
    while again:
        again = False
        for a in lines:
            b = next((x for x in lines if x is not a and same(a['stations'][-1], x['stations'][0])), None)
            if b:
                if a['stations'][-1]['lat'] is None:
                    a['stations'][-1].update({k: b['stations'][0][k] for k in ('lat', 'lon', 'approx')})
                a['stations'] += b['stations'][1:]
                a['divs'] += [d for d in b['divs'] if d not in a['divs']]
                lines.remove(b)
                again = True
                break
    return lines


def _dense(pts):
    """The line with a point at least every 500 m, so a station between two points is found."""
    out = [tuple(pts[0][:2])] if pts else []
    for a, b in zip(pts, pts[1:]):
        n = max(1, math.ceil(_km(a, b) / 0.5))
        out += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(1, n + 1)]
    return out


class _Track:
    """Shortest way along the drawn track lines between two places."""

    def __init__(self, tracks_by_div):
        self.pts, self.next, self.grid = [], [], {}
        for segs in (tracks_by_div or {}).values():
            for seg in segs or []:
                pts, first = _dense(seg.get('pts') or []), len(self.pts)
                for i, p in enumerate(pts):
                    self.pts.append((p[0], p[1]))
                    self.next.append([])
                    if i:
                        d = _km(pts[i - 1], p)
                        self.next[first + i].append((first + i - 1, d))
                        self.next[first + i - 1].append((first + i, d))
        for i, p in enumerate(self.pts):
            self.grid.setdefault(self._cell(p), []).append(i)
        for i, p in enumerate(self.pts):      # lines that meet or run side by side
            for d, j in self._near(p, 0.35):
                if j != i:
                    self.next[i].append((j, d * 3 + 0.02))

    def _cell(self, p):
        return int(p[0] * 100), int(p[1] * 100)

    def _near(self, p, reach):
        x, y = self._cell(p)
        n = int(reach / 1.05) + 1
        near = ((_km(p, self.pts[j]), j) for a in range(-n, n + 1) for b in range(-n, n + 1) for j in self.grid.get((x + a, y + b), ()))
        return [(d, j) for d, j in near if d <= reach]

    def way(self, a, b, longest):
        """-> points from a to b, or None if there is no way shorter than `longest` km."""
        start, end = self._near(a, MATCH_KM), self._near(b, MATCH_KM)
        if not start or not end:
            return None
        s, e = min(start)[1], min(end)[1]
        best, back, heap = {s: 0.0}, {}, [(0.0, s)]
        while heap:
            d, i = heapq.heappop(heap)
            if i == e:
                break
            if d > best[i]:
                continue
            for j, w in self.next[i]:
                if d + w <= longest and d + w < best.get(j, 1e9):
                    best[j], back[j] = d + w, i
                    heapq.heappush(heap, (d + w, j))
        if e not in best:
            return None
        ids = [e]
        while ids[-1] != s:
            ids.append(back[ids[-1]])
        pts = [self.pts[i] for i in reversed(ids)]
        out = [pts[0]]
        for p in pts[1:]:
            if _km(out[-1], p) > 0.25:
                out.append(p)
        if out[-1] != pts[-1]:
            out.append(pts[-1])
        return [[round(x, 5), round(y, 5)] for x, y in out]


def opened_stations(payload):
    """{div: [station rows in the shape of rdps_points.extract_points()]} for commissioned
    stations with a code and a confirmed place. They count as ordinary stations."""
    out = {}
    for tab in ((payload or {}).get('newLines') or {}).get('lines') or []:
        for s in _stations(tab):
            if s['st'] == 'C' and s['code'] and s['lat'] is not None and not s['approx']:
                whole = int(s['km'])
                out.setdefault(tab.get('div'), []).append(dict(id=None, route=tab.get('tab'), km=whole, distanceM=round((s['km'] - whole) * 1000, 2), lat=s['lat'], lon=s['lon'],
                                                               stationCode=s['code'], stationName=s['name'], reviewNotes=None))
    return out


def places(built):
    """{code: {...}} of every station of the new lines that has a place. A station without a
    code is found by its name in capitals, the only way it can be written in another sheet."""
    out = {}
    for line in (built or {}).get('lines') or []:
        for s in line['stations']:
            if s['lat'] is not None:
                key = s['code'] or re.sub(r'\s*\(H\)$', '', s['name']).upper()
                out.setdefault(key, dict(lat=s['lat'], lon=s['lon'], code=key, name=s['name'], div=s.get('div') or line['divs'][0], approx=s['approx'], line=line['name']))
    return out


def chain_routes(built):
    """(chain index, station chainages) of the new lines, in the shape work_stretch.py uses for
    the survey, so that the km worked in a construction stretch can be placed as well."""
    index, stations = {}, {}
    for line in (built or {}).get('lines') or []:
        route, pts = 'New line ' + line['name'], []
        for a, b in zip(line['stations'], line['stations'][1:]):
            if a['lat'] is None or b['lat'] is None:
                continue
            way = _dense(b.get('trk') or [[a['lat'], a['lon']], [b['lat'], b['lon']]])
            total, done = _length(way) or 1, 0.0
            n = max(1, math.ceil((b['km'] - a['km']) / 0.2))
            at = 0
            for i in range(0 if not pts else 1, n + 1):       # a point every 200 m of chainage
                want = total * i / n
                while at < len(way) - 2 and done + _km(way[at], way[at + 1]) < want:
                    done += _km(way[at], way[at + 1])
                    at += 1
                t = min(1.0, max(0.0, (want - done) / (_km(way[at], way[at + 1]) or 1)))
                pts.append([round(way[at][0] + t * (way[at + 1][0] - way[at][0]), 6), round(way[at][1] + t * (way[at + 1][1] - way[at][1]), 6), round((a['km'] + (b['km'] - a['km']) * i / n) * 1000, 1)])
        if len(pts) > 1:
            index[route] = dict(div=line['divs'][0], pts=pts)
            for s in line['stations']:
                if s['code'] and s['lat'] is not None:
                    stations.setdefault(s['code'], []).append(dict(route=route, ch=s['km'] * 1000))
    return index, stations


def light(built, thin):
    """The same lines with fewer points, for the logins that have no other map."""
    if not built:
        return None
    return dict(lines=[dict(x, stations=[dict(s, trk=thin(s['trk'])) if s.get('trk') else s for s in x['stations']]) for x in built['lines']],
                doubling=[dict(w, parts=[dict(p, pts=thin(p['pts'])) for p in w['parts']]) for w in built['doubling']])


def build(payload, layers):
    """-> {lines, doubling, notDrawn} or None if the sheets have no new-line tabs."""
    given = (payload or {}).get('newLines') or {}
    lines = _joined(given.get('lines') or [])
    if not lines and not given.get('doubling'):
        return None
    track, stations, missed = _Track((layers or {}).get('tracksByDiv')), dict((layers or {}).get('stations') or {}), []
    for line in lines:
        _fill(line['stations'])
        line['name'] = f"{line['stations'][0]['name']} - {line['stations'][-1]['name']}"
        for a, b in zip(line['stations'], line['stations'][1:]):
            if b['st'] != 'C' or a['lat'] is None or b['lat'] is None:
                continue
            length = b['km'] - a['km']
            spare = max(2.7, 0.2 * length)
            pts = track.way((a['lat'], a['lon']), (b['lat'], b['lon']), length + spare)
            if pts and abs(_length(pts) - length) <= spare:
                b['trk'] = pts
    for code, p in places(dict(lines=lines)).items():
        stations.setdefault(code, p)
    works = {}
    for d in given.get('doubling') or []:
        name, a, b = (d.get('work') or '').strip(), str(d.get('from') or '').strip().upper(), str(d.get('to') or '').strip().upper()
        if not name or not a or not b:
            continue
        w = works.setdefault(name, dict(name=name, kind=(d.get('type') or '').strip(), divs=[], parts=[]))
        w['divs'] += [x for x in re.findall(r'UBL|SBC|MYS', str(d.get('div') or '').upper()) if x not in w['divs']]
        p, q, length = stations.get(a), stations.get(b), _number(d.get('km'))
        pts = track.way((p['lat'], p['lon']), (q['lat'], q['lon']), 1.5 * length + 5 if length else 400) if p and q else None
        if not pts:
            missed.append(f'{a}-{b}')
        w['parts'].append(dict(a=a, b=b, st=status_key(d.get('status')), km=length if length is not None else (round(_length(pts), 1) if pts else None), note=(d.get('note') or '').strip(), pts=pts or []))
    return dict(lines=lines, doubling=list(works.values()), notDrawn=missed)
