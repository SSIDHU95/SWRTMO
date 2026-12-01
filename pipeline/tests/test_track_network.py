"""Tests for sources/track_network.py, added 1-Dec-2026 (Task #117).

The user reported criss-crossing track lines on both maps, UP and DN
lines not shown properly, a cluttered set of lines near Hubballi, and
double-line sections (e.g. Arsikere - Sampige Road) shown as single.
Synthetic fixtures only; no network.
"""
import json
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sources"))

from sources import track_network as tn

NO_RULES = {}
NO_FILLS = []


def pt(i, lat, lon, km=None, route='R1'):
    return dict(id=i, route=route, km=km if km is not None else i // 10, distanceM=(i % 10) * 100,
                lat=lat, lon=lon, stationCode=None, stationName=None, reviewNotes=None)


def straight(route, n, lat0=15.0, lon0=75.0, step=0.001, id0=0, dlon=0.0, km0=0.0):
    """n rows ~110 m apart heading north (offset east by dlon degrees)."""
    return [dict(id=id0 + i, route=route, km=int(km0 + i * 0.11), distanceM=0,
                 lat=lat0 + i * step, lon=lon0 + dlon, stationCode=None, stationName=None, reviewNotes=None)
            for i in range(n)]


def length_m(pts):
    return sum(tn._dist(a, b) for a, b in zip(pts, pts[1:]))


class TestSheetOrder(unittest.TestCase):
    """Rows are drawn in the survey sheet's order (id), not sorted by km:
    sorting by km zig-zagged routes whose km restarts (e.g. YNK-LOGH DN
    drawn 92 km for 8 km of track)."""

    def test_km_restart_does_not_zigzag(self):
        rows = straight('R1', 40)
        for r in rows[20:]:
            r['km'] -= 50          # km restarts half way, as on some real routes
        out = tn.build_tracks({'UBL': rows}, NO_RULES, NO_FILLS)
        line = out['UBL'][0]['pts']
        self.assertLess(length_m(line), 40 * 115)   # ~4.3 km, not doubled back

    def test_id_order_wins_over_list_order(self):
        rows = straight('R1', 30)
        rows.reverse()             # list arrives in a different order
        out = tn.build_tracks({'UBL': rows}, NO_RULES, NO_FILLS)
        line = out['UBL'][0]['pts']
        self.assertLess(line[0][0], line[-1][0])    # starts at id 0 (south end)


class TestWrongRows(unittest.TestCase):

    def test_single_wrong_row_removed(self):
        rows = straight('R1', 30)
        rows[15]['lon'] += 0.01    # ~1 km off the line and straight back
        out = tn.build_tracks({'UBL': rows}, NO_RULES, NO_FILLS)
        line = out['UBL'][0]['pts']
        self.assertTrue(all(abs(p[1] - 75.0) < 0.0005 for p in line))

    def test_gap_over_2km_is_not_bridged(self):
        rows = straight('R1', 20) + straight('R1', 20, lat0=15.06, id0=100)
        out = tn.build_tracks({'UBL': rows}, NO_RULES, NO_FILLS)
        self.assertEqual(len(out['UBL']), 2)

    def test_rows_without_coordinates_ignored(self):
        rows = straight('R1', 20)
        rows[5]['lat'] = None
        out = tn.build_tracks({'UBL': rows}, NO_RULES, NO_FILLS)
        self.assertEqual(len(out['UBL']), 1)


class TestDrawnOnce(unittest.TestCase):
    """UP and DN surveys (~6 m apart) and routes covering the same track
    are drawn once, not stacked (the Hubballi clutter)."""

    def test_up_and_dn_drawn_once(self):
        up = straight('X UP', 40)
        dn = straight('X DN', 40, id0=1000, dlon=0.00006)   # ~6 m east
        out = tn.build_tracks({'UBL': up + dn}, NO_RULES, NO_FILLS)
        self.assertEqual([s['sheet'] for s in out['UBL']], ['X UP'])

    def test_only_the_new_part_of_an_overlapping_route_is_kept(self):
        main = straight('MAIN', 60)          # longer survey, so drawn first
        branch = straight('BRANCH', 40, id0=1000)[:20] + \
            [dict(r, lat=15.019, lon=75.0 + (i + 1) * 0.001, id=2000 + i) for i, r in enumerate(straight('BRANCH', 20))]
        out = tn.build_tracks({'UBL': main + branch}, NO_RULES, NO_FILLS)
        b = [s for s in out['UBL'] if s['sheet'] == 'BRANCH']
        self.assertEqual(len(b), 1)
        self.assertTrue(all(p[1] >= 75.0 - 1e-9 for p in b[0]['pts']))
        self.assertLess(length_m(b[0]['pts']), 2400)   # only the ~2.1 km branch part


class TestDoubleSingle(unittest.TestCase):

    def test_route_marked_double(self):
        rules = {'double': {'R1': 'all'}}
        out = tn.build_tracks({'UBL': straight('R1', 30)}, rules, NO_FILLS)
        self.assertTrue(out['UBL'][0]['dbl'])

    def test_unlisted_route_single(self):
        out = tn.build_tracks({'UBL': straight('R1', 30)}, {'double': {}}, NO_FILLS)
        self.assertFalse(out['UBL'][0]['dbl'])

    def test_km_range_splits_line(self):
        rows = [dict(r, km=i * 0.11) for i, r in enumerate(straight('R1', 60))]   # km 0 .. 6.5
        rules = {'double': {'R1': [[None, 3.0]]}}
        out = tn.build_tracks({'UBL': rows}, rules, NO_FILLS)
        flags = [s['dbl'] for s in out['UBL']]
        self.assertEqual(flags, [True, False])

    def test_is_double_ranges(self):
        rules = {'double': {'A': [[None, 21.1], [59.07, 82.75]]}}
        self.assertTrue(tn.is_double('A', 10, rules))
        self.assertFalse(tn.is_double('A', 30, rules))
        self.assertTrue(tn.is_double('A', 60, rules))
        self.assertFalse(tn.is_double('B', 60, rules))


class TestRulesAndFills(unittest.TestCase):

    def test_excluded_route_not_drawn(self):
        out = tn.build_tracks({'UBL': straight('R1', 30)}, {'exclude': ['R1']}, NO_FILLS)
        self.assertEqual(out['UBL'], [])

    def test_keep_km_range(self):
        rows = [dict(r, km=i * 0.11) for i, r in enumerate(straight('R1', 60))]
        out = tn.build_tracks({'UBL': rows}, {'keepKmRange': {'R1': [None, 3.0]}}, NO_FILLS)
        self.assertLess(length_m(out['UBL'][0]['pts']), 3200)

    def test_fill_added_with_its_own_flag_and_division(self):
        fill = dict(id='F1', div='MYS', double=True, pts=[[14.0, 76.0], [14.02, 76.0]])
        out = tn.build_tracks({'UBL': straight('R1', 30)}, NO_RULES, [fill])
        self.assertEqual(out['MYS'], [dict(sheet='F1', pts=[[14.0, 76.0], [14.02, 76.0]], dbl=True)])

    def test_loose_end_joined_when_close(self):
        a = straight('A', 30)                                        # 15.000 .. 15.029
        b = straight('B', 30, lat0=15.0, lon0=75.004, id0=500)       # ~430 m east, parallel
        b = [dict(r, lon=75.0043 + i * 0.001) for i, r in enumerate(b)]   # heads away east
        out = tn.build_tracks({'UBL': a + b}, NO_RULES, NO_FILLS)
        al = [s for s in out['UBL'] if s['sheet'] == 'A'][0]['pts']
        bl = [s for s in out['UBL'] if s['sheet'] == 'B'][0]['pts']
        gap = min(tn._dist(p, q) for p in (al[0], al[-1]) for q in (bl[0], bl[-1]))
        self.assertLess(gap, 1)       # the ~460 m gap between the two lines is closed

    def test_polyline_decode(self):
        # "_p~iF~ps|U_ulLnnqC" is the standard Google example
        self.assertEqual([[round(a, 3), round(b, 3)] for a, b in tn._decode('_p~iF~ps|U_ulLnnqC')],
                         [[38.5, -120.2], [40.7, -120.95]])


class TestDataFiles(unittest.TestCase):
    """The two data files shipped with the pipeline."""

    def test_sections_file_valid(self):
        s = tn.load_sections()
        self.assertEqual(s.get('asOn'), '01-04-2026')
        for route, rule in s['double'].items():
            self.assertTrue(rule == 'all' or (isinstance(rule, list) and all(len(r) == 2 for r in rule)), route)
        self.assertIn('TK-ASK SL', s['double'])        # Tumakuru - Arsikere is double
        self.assertNotIn('MYS-ASK', s['double'])        # Mysuru - Hassan - Arsikere is single

    def test_fills_file_valid_and_credited(self):
        with open(tn.FILLS_FILE, encoding='utf-8') as f:
            raw = json.load(f)
        self.assertIn('OpenStreetMap contributors', raw['_source'])
        fills = tn.load_fills()
        self.assertEqual(len(fills), len(raw['pieces']))
        for f in fills:
            self.assertIn(f['div'], ('UBL', 'SBC', 'MYS'))
            self.assertTrue(all(11 < p[0] < 18.5 and 73 < p[1] < 79 for p in f['pts']))


if __name__ == '__main__':
    unittest.main()
