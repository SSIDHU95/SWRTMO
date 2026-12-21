"""Saved map layers (added 19-Dec-2026).

When the rdps_points download fails, both maps are drawn from the copy of
the survey stations and track lines saved by the last successful refresh,
with that day's machine positions. These tests check: the saved copy gives
exactly the same maps as the survey rows it was built from; a failed
download is not repeated in the same run; the copy is only written on a
day the download worked; and saving it never stops the push step. No
network calls."""
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import aggregate
import push_to_supabase as pts
import supabase_client as sc
from sources import map_layers_cache, network_map, rdps_points

from test_rdps_points import _make_rows

POSITIONS = {'asOfDate': '18.12.2026', 'machines': [
    {'machine': 'DUO 8001', 'div': 'MYS', 'stabledAt': 'JUN'},
    {'machine': 'BCM 900', 'div': 'SBC', 'stabledAt': 'MID'},
    {'machine': 'UTV 01', 'div': 'SBC', 'stabledAt': 'NOWHERE'},
]}


def _layers_roundtrip(layers):
    rec = map_layers_cache.make_record(layers, 123, built_at='2026-12-18T05:00:00+00:00')
    return map_layers_cache.layers_from_record(json.loads(json.dumps(rec))), rec


def _without_work(nm):
    """21-Dec-2026: a map built from the saved copy has no per-machine 'work'
    (the chainage index is only built from a fresh download, never saved), so
    the two are compared without it; everything else must still match."""
    nm = json.loads(json.dumps(nm))
    for st in nm.get('stations', {}).values():
        for m in st.get('machines', []):
            m.pop('work', None)
    return nm


class TestRecord(unittest.TestCase):
    def setUp(self):
        self.rows = sorted(_make_rows(), key=lambda r: r['id'])
        self.layers = network_map.build_survey_layers(self.rows)

    def test_saved_copy_gives_the_same_network_map_as_the_rows(self):
        saved, rec = _layers_roundtrip(self.layers)
        a = network_map.build_network_map(self.rows, POSITIONS)
        b = network_map.build_network_map(None, POSITIONS, layers=saved)
        self.assertEqual(json.dumps(_without_work(a), sort_keys=True), json.dumps(_without_work(b), sort_keys=True))
        self.assertTrue(all('work' not in m for st in b['stations'].values() for m in st['machines']))
        self.assertEqual(rec['rowCount'], 123)
        self.assertEqual(rec['stationCount'], len(self.layers['stations']))

    def test_saved_stations_are_not_changed_by_building_a_map(self):
        saved, _ = _layers_roundtrip(self.layers)
        before = json.dumps(saved, sort_keys=True)
        network_map.build_network_map(None, POSITIONS, layers=saved,
                                      depots_payload={'depots': [{'code': 'ZBD/YPR', 'name': 'Z', 'lat': 13.0, 'lon': 77.5}]})
        self.assertEqual(json.dumps(saved, sort_keys=True), before)

    def test_bad_records_are_refused(self):
        self.assertIsNone(map_layers_cache.layers_from_record(None))
        self.assertIsNone(map_layers_cache.layers_from_record({'version': 99, 'stations': {'A': {}}, 'tracksByDiv': {'MYS': [1]}}))
        self.assertIsNone(map_layers_cache.layers_from_record({'version': 1, 'stations': {}, 'tracksByDiv': {'MYS': [1]}}))
        self.assertIsNone(map_layers_cache.layers_from_record({'version': 1, 'stations': {'A': {}}, 'tracksByDiv': {'MYS': []}}))

    def test_missing_table_means_no_saved_copy(self):
        with patch.object(sc, 'fetch_latest_payload', side_effect=sc.SupabaseFetchError('HTTP 404')):
            self.assertEqual(map_layers_cache.fetch_saved(), (None, None))
        with patch.object(sc, 'fetch_latest_payload', return_value=None):
            self.assertEqual(map_layers_cache.fetch_saved(), (None, None))


class TestInfraMapFromLayers(unittest.TestCase):
    """The Infrastructure map now always gets `layers`; with them (from
    today's rows or the saved copy) it must equal the map built directly
    from the survey rows."""

    def test_infra_map_with_saved_layers_equals_infra_map_from_rows(self):
        from tests.test_infra_map import synthetic_payload, synthetic_rdps_by_div, synthetic_supplement
        from sources import infra_map
        by_div = synthetic_rdps_by_div()
        layers = dict(stations=network_map.build_stations_from_rdps(by_div),
                      tracksByDiv=network_map.build_tracks_from_rdps(by_div))
        saved, _ = _layers_roundtrip(layers)
        a = infra_map.build_infra_map(synthetic_payload(), by_div, synthetic_supplement())
        b = infra_map.build_infra_map(synthetic_payload(), None, synthetic_supplement(), layers=saved)
        c = infra_map.build_infra_map(synthetic_payload(), by_div, synthetic_supplement(), layers=layers)
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(c, sort_keys=True))


class TestAggregateFallback(unittest.TestCase):
    def setUp(self):
        aggregate._RDPS_ROWS_CACHE = None
        aggregate._RDPS_FETCH_ERROR = None
        aggregate._SURVEY = None
        self.addCleanup(self._reset)
        self.rows = sorted(_make_rows(), key=lambda r: r['id'])
        self.layers = network_map.build_survey_layers(self.rows)
        self.saved, self.rec = _layers_roundtrip(self.layers)
        p = patch.object(aggregate, '_cached_payload', side_effect=lambda mod: POSITIONS if mod.__name__.endswith('daily_positions') else None)
        p.start(); self.addCleanup(p.stop)
        p2 = patch.object(aggregate, '_fetch_depots_payload', return_value=None)
        p2.start(); self.addCleanup(p2.stop)

    def _reset(self):
        aggregate._RDPS_ROWS_CACHE = None
        aggregate._RDPS_FETCH_ERROR = None
        aggregate._SURVEY = None

    def test_failed_download_uses_the_saved_copy_once(self):
        calls = []
        def failing():
            calls.append(1)
            raise sc.SupabaseFetchError("stopped at row 360000: the 240 s time limit")
        with patch.object(rdps_points, 'fetch_rows', side_effect=failing), \
             patch.object(map_layers_cache, 'fetch_saved', return_value=(self.saved, self.rec)):
            nm = aggregate.extract_network_map()
            aggregate.extract_infra_map()
        self.assertEqual(len(calls), 1)                      # not downloaded twice
        self.assertEqual(nm['surveyLayers'], {'source': 'saved copy', 'builtAt': '2026-12-18T05:00:00+00:00'})
        expected = network_map.build_network_map(self.rows, POSITIONS)
        got = {k: v for k, v in nm.items() if k != 'surveyLayers'}
        self.assertEqual(json.dumps(_without_work(got), sort_keys=True), json.dumps(_without_work(expected), sort_keys=True))
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(aggregate._write_map_layers_cache(d))   # nothing new to save

    def test_no_download_and_no_saved_copy_leaves_the_map_out(self):
        with patch.object(rdps_points, 'fetch_rows', side_effect=sc.SupabaseFetchError('x')), \
             patch.object(map_layers_cache, 'fetch_saved', return_value=(None, None)):
            self.assertIsNone(aggregate.extract_network_map())
            self.assertIsNone(aggregate.extract_infra_map())

    def test_good_download_builds_from_today_and_saves_a_copy(self):
        with patch.object(rdps_points, 'fetch_rows', return_value=self.rows), \
             patch.object(map_layers_cache, 'fetch_saved', side_effect=AssertionError('not needed')):
            nm = aggregate.extract_network_map()
            with tempfile.TemporaryDirectory() as d:
                path = aggregate._write_map_layers_cache(d)
                rec = json.load(open(path))
        self.assertNotIn('surveyLayers', nm)
        expected = network_map.build_network_map(self.rows, POSITIONS)
        self.assertEqual(json.dumps(nm, sort_keys=True), json.dumps(expected, sort_keys=True))
        self.assertEqual(rec['rowCount'], len(self.rows))
        # the chainage index is not saved (rebuilt from each fresh download)
        saved_part = {k: v for k, v in self.layers.items() if k != 'chainIndex'}
        self.assertEqual(map_layers_cache.layers_from_record(rec), json.loads(json.dumps(saved_part)))


def _resp(status, body_obj):
    m = MagicMock()
    m.__enter__.return_value = m
    m.__exit__.return_value = False
    m.status = status
    m.read.return_value = json.dumps(body_obj).encode() if body_obj is not None else b""
    return m


class TestPushMapLayers(unittest.TestCase):
    def setUp(self):
        p = patch.dict(os.environ, {"SUPABASE_URL": "https://x.supabase.co", "SUPABASE_SERVICE_ROLE_KEY": "k"})
        p.start(); self.addCleanup(p.stop)
        self.dir = tempfile.mkdtemp()
        self.payload = os.path.join(self.dir, 'dashboard_payload.json')
        open(self.payload, 'w').write('{}')

    def _write_cache(self):
        json.dump({'version': 1, 'stationCount': 2, 'rowCount': 10, 'stations': {}, 'tracksByDiv': {}},
                  open(os.path.join(self.dir, 'map_layers_cache.json'), 'w'))

    def test_no_file_no_request(self):
        with patch('urllib.request.urlopen', side_effect=AssertionError('no request expected')):
            self.assertIsNone(pts.push_map_layers_cache(self.payload))

    def test_insert_then_keep_one_row(self):
        self._write_cache()
        seen = []
        def fake(req, timeout=30):
            seen.append((req.get_method(), req.full_url))
            return _resp(201, [{'id': 7, 'updated_at': 't'}]) if req.get_method() == 'POST' else _resp(204, None)
        with patch('urllib.request.urlopen', side_effect=fake):
            self.assertEqual(pts.push_map_layers_cache(self.payload), 7)
        self.assertEqual(seen[0][0], 'POST'); self.assertIn('/rest/v1/map_layers_cache', seen[0][1])
        self.assertEqual(seen[1], ('DELETE', 'https://x.supabase.co/rest/v1/map_layers_cache?id=neq.7'))

    def test_missing_table_never_fails_the_push_step(self):
        self._write_cache()
        err = urllib.error.HTTPError('u', 404, 'nf', {}, io.BytesIO(b'{"code":"PGRST205"}'))
        with patch('urllib.request.urlopen', side_effect=err):
            self.assertIsNone(pts.push_map_layers_cache(self.payload))


if __name__ == '__main__':
    unittest.main()
