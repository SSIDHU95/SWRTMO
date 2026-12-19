"""rdps_points: row order after the 19-Dec-2026 download change.

The rows now arrive in `id` order (supabase_client.fetch_rows_by_id) and
are put back into division, route, km, id order by order_like_database(),
taking the order of divisions and routes from the station rows, which are
fetched with the database's own sort. The station list keeps the FIRST row
of each station code (network_map.build_stations_from_rdps), so these tests
use a stand-in "database" sort that orders route names differently from
Python (upper/lower case and punctuation ignored) and check that the
stations and the track lines come out exactly as with the database's own
order. Synthetic rows only; no network."""
import os
import random
import re
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import supabase_client as sc
from sources import rdps_points, network_map


def _db_text(v):
    # Like a linguistic collation: case and punctuation ignored first, then text.
    return (re.sub(r'[^a-z0-9]', '', v.lower()), v)


def _db_sort(rows):
    """Stand-in for ORDER BY division, route, km, id (NULLs last)."""
    def key(r):
        km = r.get('km')
        return (_db_text(r['division']), _db_text(r['route']), (km is None, km or 0), r['id'])
    return sorted(rows, key=key)


def _make_rows():
    # Route names chosen so Python's plain text order differs from the
    # stand-in database order: 'b-line' < 'B LINE 2' in one, not the other.
    routes = {'MYS': ['b-line', 'B LINE 2', 'a_route', 'Zeta-1'], 'SBC': ['k(dn)', 'K UP', 'k-up']}
    rows, rid = [], 0
    rng = random.Random(7)
    for div, rs in routes.items():
        for rt in rs:
            lat0, lon0 = 12 + rng.random(), 76 + rng.random()
            for i in range(40):
                rid += 1
                code = None
                if i in (0, 20, 39):
                    code = ['JUN', 'MID', f'{rt[:1].upper()}{i}'][(0, 20, 39).index(i)]
                rows.append(dict(id=rid, division=div, route=rt, km=float(i // 2), distance_m=float(i * 10),
                                 lat=lat0 + i * 0.001, lon=lon0 + i * 0.001, station_code=code,
                                 station_name=code, review_notes=None))
    rows.append(dict(id=rid + 1, division='SBC', route='K UP', km=None, distance_m=None, lat=13.0, lon=77.0,
                     station_code='NOKM', station_name='NOKM', review_notes=None))
    return rows


class TestOrderLikeDatabase(unittest.TestCase):
    def setUp(self):
        self.rows = _make_rows()
        self.db_rows = _db_sort(self.rows)
        self.station_rows = [dict(id=r['id'], division=r['division'], route=r['route'])
                             for r in self.db_rows if r['station_code']]

    def test_python_text_order_really_differs_here(self):
        py = sorted(self.rows, key=lambda r: (r['division'], r['route'], r['km'] is None, r['km'] or 0, r['id']))
        self.assertNotEqual([r['id'] for r in py], [r['id'] for r in self.db_rows])

    def test_station_rows_come_out_in_the_database_order(self):
        shuffled = self.rows[:]
        random.Random(3).shuffle(shuffled)
        got = rdps_points.order_like_database(shuffled, self.station_rows)
        self.assertEqual([r['id'] for r in got if r['station_code']],
                         [r['id'] for r in self.db_rows if r['station_code']])

    def test_stations_and_track_lines_identical_to_database_order(self):
        by_id = sorted(self.rows, key=lambda r: r['id'])
        got = rdps_points.order_like_database(by_id, self.station_rows)
        a = rdps_points.extract_points(got)
        b = rdps_points.extract_points(self.db_rows)
        self.assertEqual(network_map.build_stations_from_rdps(a), network_map.build_stations_from_rdps(b))
        self.assertEqual(network_map.build_tracks_from_rdps(a), network_map.build_tracks_from_rdps(b))
        self.assertEqual(list(a), list(b))   # same division order

    def test_missing_km_sorts_last_within_its_route(self):
        got = rdps_points.order_like_database(self.rows, self.station_rows)
        kup = [r for r in got if r['division'] == 'SBC' and r['route'] == 'K UP']
        self.assertIsNone(kup[-1]['km'])

    def _fake_db(self, calls, rows_by_id):
        def fake_by_id(table, **k):
            calls.setdefault('by_id', []).append((table, k))
            return rows_by_id

        def fake_sorted(table, **k):
            calls.setdefault('sorted', []).append((table, k))
            ids = {int(x) for x in k['params'].split('id=in.(')[1].rstrip(')').split(',')}
            picked = [dict(id=r['id'], division=r['division'], route=r['route'])
                      for r in self.rows if r['id'] in ids]
            return sorted(picked, key=lambda r: (_db_text(r['division']), _db_text(r['route'])))
        return fake_by_id, fake_sorted

    def test_fetch_rows_uses_the_id_download_and_one_small_database_sort(self):
        calls = {}
        by_id = sorted(self.rows, key=lambda r: r['id'])
        fb, fs = self._fake_db(calls, by_id)
        with patch.object(sc, 'fetch_rows_by_id', side_effect=fb), patch.object(sc, 'fetch_rows', side_effect=fs):
            got = rdps_points.fetch_rows()
        self.assertEqual(len(calls['sorted']), 1)
        k = calls['sorted'][0][1]
        self.assertEqual(k['order'], 'division,route')
        self.assertIn('id=in.(', k['params'])
        self.assertEqual(len(k['params'].split(',')), 7)        # one row per route with a station code
        self.assertEqual([r['id'] for r in got if r['station_code']],
                         [r['id'] for r in self.db_rows if r['station_code']])
        a, b = rdps_points.extract_points(got), rdps_points.extract_points(self.db_rows)
        self.assertEqual(network_map.build_stations_from_rdps(a), network_map.build_stations_from_rdps(b))

    def test_blank_station_codes_do_not_count(self):
        rows = [dict(id=1, division='MYS', route='R1', km=0.0, station_code=''),
                dict(id=2, division='MYS', route='R2', km=0.0, station_code='   '),
                dict(id=3, division='MYS', route='R3', km=0.0, station_code=None)]
        with patch.object(sc, 'fetch_rows', side_effect=AssertionError('no request expected')):
            self.assertEqual(rdps_points._route_order_rows(rows), [])

    def test_unexpected_failure_falls_back_to_the_old_sorted_download(self):
        old = self.db_rows
        with patch.object(sc, 'fetch_rows_by_id', side_effect=sc.SupabaseFetchError('HTTP 400 -- bad filter')), \
             patch.object(sc, 'fetch_rows', return_value=old) as fr:
            got = rdps_points.fetch_rows()
        self.assertIs(got, old)
        self.assertEqual(fr.call_args.kwargs['order'], 'division,route,km,id')

    def test_time_limit_is_not_retried_the_old_way(self):
        with patch.object(sc, 'fetch_rows_by_id', side_effect=sc.SupabaseFetchError('the 240 s time limit for this fetch is used up')), \
             patch.object(sc, 'fetch_rows', side_effect=AssertionError('old download must not start')):
            with self.assertRaises(sc.SupabaseFetchError):
                rdps_points.fetch_rows()

if __name__ == '__main__':
    unittest.main()
