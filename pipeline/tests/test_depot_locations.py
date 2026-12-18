"""Tests for sources/depot_locations.py and how the Network Map uses it.

Added 19-Dec-2026. The office moved the exact depot coordinates and names
into their own "Depots" Google Sheet, kept separate from the UBL
division's RDPS survey sheet so a depot is never read as a survey route
or counted under UBL. Until then the map used hand-researched depot
positions.

Synthetic data only, no network calls: the depot codes are the map's
existing ones, but every coordinate and name here is made up.

Run from the pipeline directory:
    python3 -m unittest tests.test_depot_locations -v
"""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sources"))

from sources import depot_locations, network_map, rdps_points


def sheet_payload():
    """As depot_locations_sync.gs pushes it, in the sheet's row order."""
    return dict(depotCount=3, depots=[
        dict(code='CPOH/RYP', name='Test workshop C', lat=16.61, lon=80.51),
        dict(code='ZBD/YPR', name='Test depot Z', lat=13.11, lon=77.61),
        dict(code='STMRD/UBL', name='Test depot S', lat=15.41, lon=75.21),
    ])


def rdps_rows():
    return [
        dict(division='UBL', route='UBL-MRJ DN', km=0, distance_m=0, lat=15.35, lon=75.149,
             station_code='UBL', station_name='Hubballi Jn', review_notes=None),
        dict(division='SBC', route='SBC-YPR', km=5, distance_m=0, lat=13.023, lon=77.55,
             station_code='YPR', station_name='Yesvantpur Jn', review_notes=None),
    ]


def positions(*stabled):
    return dict(asOfDate='18.12.2026', machineCount=len(stabled), machines=[
        dict(machine=f'BCM {100 + i}', div='UBL', stabledAt=s) for i, s in enumerate(stabled)])


class TestExtractDepots(unittest.TestCase):

    def test_all_three_sheet_rows_read_in_order(self):
        got = depot_locations.extract_depots(sheet_payload())
        self.assertEqual(list(got['depots']), ['CPOH/RYP', 'ZBD/YPR', 'STMRD/UBL'])
        self.assertEqual(got['skipped'], [])
        self.assertAlmostEqual(got['depots']['STMRD/UBL']['lat'], 15.41)
        self.assertEqual(got['depots']['STMRD/UBL']['name'], 'Test depot S')

    def test_code_written_with_spaces_or_lower_case_is_normalised(self):
        got = depot_locations.extract_depots(dict(depots=[
            dict(code=' stmrd / ubl ', name='X', lat=15.3, lon=75.1)]))
        self.assertIn('STMRD/UBL', got['depots'])

    def test_numbers_sent_as_text_are_read(self):
        got = depot_locations.extract_depots(dict(depots=[
            dict(code='ZBD/YPR', name='Z', lat='13.11', lon=' 77.61 ')]))
        self.assertAlmostEqual(got['depots']['ZBD/YPR']['lon'], 77.61)

    def test_unusable_rows_are_skipped_with_a_reason_never_guessed(self):
        got = depot_locations.extract_depots(dict(depots=[
            dict(code='', name='no code', lat=13, lon=77),
            dict(code='AAA', name='no lat', lat=None, lon=77),
            dict(code='BBB', name='swapped', lat=77.5, lon=13.0),
            dict(code='CCC', name='text', lat='n/a', lon=77),
        ]))
        self.assertEqual(got['depots'], {})
        self.assertEqual(len(got['skipped']), 4)
        self.assertTrue(any('swapped' in r for r in got['skipped']))

    def test_duplicate_code_keeps_first_row(self):
        got = depot_locations.extract_depots(dict(depots=[
            dict(code='ZBD/YPR', name='first', lat=13.02, lon=77.55),
            dict(code='ZBD/YPR', name='second', lat=13.5, lon=77.9)]))
        self.assertEqual(got['depots']['ZBD/YPR']['name'], 'first')
        self.assertEqual(len(got['skipped']), 1)

    def test_no_payload_means_no_depots(self):
        for p in (None, {}, dict(depots=None), 'junk'):
            self.assertEqual(depot_locations.extract_depots(p)['depots'], {})

    def test_fetch_payload_on_an_empty_table_returns_none_pair(self):
        with patch.object(depot_locations.supabase_client, 'fetch_latest_payload', return_value=None):
            self.assertEqual(depot_locations.fetch_payload(), (None, None))


class TestMapUsesSheetDepots(unittest.TestCase):

    def build(self, *stabled, depots=True):
        return network_map.build_network_map(
            rdps_rows(), positions(*stabled), None, sheet_payload() if depots else None)

    def test_depot_pins_use_the_sheet_coordinates_and_names(self):
        res = self.build('STMRD/UBL', 'CPOH/RYP', 'ZBD/YPR')
        st = res['stations']['STMRD/UBL']
        self.assertAlmostEqual(st['lat'], 15.41)
        self.assertAlmostEqual(st['lon'], 75.21)
        self.assertEqual(st['depotLabel'], 'Test depot S')
        self.assertEqual(st['confidence'], 'confirmed')
        self.assertAlmostEqual(res['stations']['CPOH/RYP']['lat'], 16.61)
        self.assertEqual(res['stations']['CPOH/RYP']['confidence'], 'confirmed')

    def test_depots_stay_in_their_own_group_not_ubl(self):
        res = self.build('STMRD/UBL', 'CPOH/RYP')
        for code in ('STMRD/UBL', 'CPOH/RYP'):
            self.assertEqual(res['stations'][code]['div'], 'SHARED')
            self.assertEqual(res['stations'][code]['kind'], 'depot')

    def test_machine_source_note_says_where_the_position_came_from(self):
        res = self.build('ZBD/YPR')
        m = res['stations']['ZBD/YPR']['machines'][0]
        self.assertEqual(m['source'], network_map.SHEET_DEPOT_SOURCE)

    def test_without_the_sheet_built_in_positions_are_kept(self):
        res = self.build('STMRD/UBL', depots=False)
        st = res['stations']['STMRD/UBL']
        self.assertAlmostEqual(st['lat'], network_map.DEPOTS['STMRD/UBL']['lat'])
        self.assertEqual(res['divName']['SHARED'], network_map.DIV_NAME['SHARED'])

    def test_depot_group_label_follows_the_sheet(self):
        res = self.build('ZBD/YPR')
        self.assertEqual(res['divName']['SHARED'], 'Depots / Workshops (CPOH, ZBD, STMRD)')

    def test_a_new_depot_added_to_the_sheet_appears_without_code_change(self):
        p = sheet_payload()
        p['depots'].append(dict(code='NEW/DPT', name='New Depot', lat=14.0, lon=76.0))
        res = network_map.build_network_map(rdps_rows(), positions('NEW/DPT'), None, p)
        self.assertIn('NEW/DPT', res['stations'])
        self.assertEqual(res['stations']['NEW/DPT']['div'], 'SHARED')

    def test_a_sheet_depot_missing_falls_back_to_built_in_for_that_one_only(self):
        p = sheet_payload()
        p['depots'] = [d for d in p['depots'] if d['code'] != 'CPOH/RYP']
        res = network_map.build_network_map(rdps_rows(), positions('CPOH/RYP', 'ZBD/YPR'), None, p)
        self.assertAlmostEqual(res['stations']['CPOH/RYP']['lat'], network_map.DEPOTS['CPOH/RYP']['lat'])
        self.assertAlmostEqual(res['stations']['ZBD/YPR']['lat'], 13.11)


class TestTolerantDepotMatching(unittest.TestCase):
    """Daily Progress and Exception sheets write depots as "ZBD/YPR",
    "At ZBD/YPR", and could write "STMRD / UBL", "CPOH-RYP" or "STMRD".
    The old rule split "STMRD / UBL" on '/' and placed the machine at
    Hubballi Jn ("UBL") instead of the depot."""

    def setUp(self):
        geo = network_map.build_stations_from_rdps(rdps_points.extract_points(rdps_rows()))
        self.stations = network_map.merge_supplement_stations(
            geo, depot_locations.extract_depots(sheet_payload())['depots'])

    def match(self, text):
        return network_map.match_machine_to_station(text, self.stations)[0]

    def test_variants_land_on_the_depot(self):
        for text, want in [('STMRD/UBL', 'STMRD/UBL'), ('At STMRD/UBL', 'STMRD/UBL'),
                           ('STMRD / UBL', 'STMRD/UBL'), ('stmrd/ubl', 'STMRD/UBL'),
                           ('STMRD-UBL', 'STMRD/UBL'), ('STMRD', 'STMRD/UBL'),
                           ('At CPOH/RYP', 'CPOH/RYP'), ('CPOH-RYP', 'CPOH/RYP'),
                           ('ZBD YPR', 'ZBD/YPR'), ('ZBD', 'ZBD/YPR')]:
            self.assertEqual(self.match(text), want, text)

    def test_station_half_of_a_depot_code_alone_is_still_the_station(self):
        self.assertEqual(self.match('UBL'), 'UBL')
        self.assertEqual(self.match('YPR'), 'YPR')
        self.assertEqual(self.match('At YPR'), 'YPR')

    def test_unknown_text_still_unmatched(self):
        self.assertIsNone(self.match('QQQ'))
        self.assertIsNone(self.match('At QQQ'))


class TestDepotTabNeverReadAsSurvey(unittest.TestCase):
    """If a "Depots" tab was ever synced into rdps_points with the survey
    routes, its rows must not become track points or stations."""

    def test_depots_route_rows_are_left_out(self):
        rows = rdps_rows() + [
            dict(division='UBL', route='Depots', km=16.58, distance_m=80.55, lat=None, lon=None,
                 station_code=None, station_name=None, review_notes=None),
            dict(division='UBL', route=' depot ', km=None, distance_m=None, lat=13.11, lon=77.61,
                 station_code='ZBD/YPR', station_name='Test depot Z', review_notes=None),
        ]
        by_div = rdps_points.extract_points(rows)
        self.assertEqual([p['route'] for p in by_div['UBL']], ['UBL-MRJ DN'])


if __name__ == '__main__':
    unittest.main()
