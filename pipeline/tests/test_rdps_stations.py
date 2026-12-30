"""Stations sent from the RDPS sheets. Codes, places and routes are invented."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from sources import network_map, rdps_stations


def old(route, km, code, lat, lon=75.0, name='Old', i=1):
    return dict(id=i, route=route, km=km, distanceM=0.0, lat=lat, lon=lon, stationCode=code, stationName=name if code else None, reviewNotes=None)


def row(route, km, code, lat, lon=75.0, name='New', n=2, **k):
    return dict(dict(route=route, km=km, dist=0.0, lat=lat, lon=lon, code=code, name=name, n=n), **k)


SURVEY = {'UBL': [old('B-A', 1, 'AAA', 15.0), old('B-A', 2, None, 15.01), old('B-A', 9, 'BBB', 15.1), old('A-C', 1, 'AAA', 15.2)], 'SBC': [old('X-Y', 1, 'XXX', 13.0)]}


def sent(ubl, sbc=None):
    return {'divisions': {'UBL': ubl, 'SBC': sbc or [row('X-Y', 1, 'XXX', 13.0, name='Old')]}}


SAME = [row('A-C', 1, 'AAA', 15.2, name='Old'), row('B-A', 9, 'BBB', 15.1, name='Old', n=9), row('B-A', 1, 'AAA', 15.0, name='Old')]


class Merge(unittest.TestCase):
    def test_unchanged_sheet_gives_the_same_stations(self):
        got, note = rdps_stations.merge(SURVEY, sent(SAME))
        self.assertEqual(network_map.build_stations_from_rdps(got), network_map.build_stations_from_rdps(SURVEY))
        self.assertEqual((note['new'], note['gone'], note['mistakes'], note['kept']), (0, 0, 0, []))

    def test_changes_reach_the_map(self):
        got, note = rdps_stations.merge(SURVEY, sent([row('B-A', 1, 'AAA', 15.005, name='Corrected'), row('B-A', 8, 'CCC', 15.09)]))
        st = network_map.build_stations_from_rdps(got)
        self.assertEqual((st['AAA']['lat'], st['AAA']['name'], 'BBB' in st, st['CCC']['lat']), (15.005, 'Corrected', False, 15.09))
        self.assertEqual((note['new'], note['gone']), (1, 1))

    def test_one_correction_is_enough_for_a_station_on_two_routes(self):
        for fixed in (row('A-C', 1, 'AAA', 15.21, name='Old'), row('A-C', 1, 'AAA', 15.2, name='Right name')):
            got, note = rdps_stations.merge(SURVEY, sent([fixed, SAME[1], SAME[2]]))
            st = network_map.build_stations_from_rdps(got)['AAA']
            self.assertEqual((st['lat'], st['name'], note['corrected']), (fixed['lat'], fixed['name'], 1))

    def test_typing_mistake_keeps_the_earlier_place(self):
        for bad in (row('B-A', 9, 'BBB', 16.1, far=True), row('B-A', 9, 'BBB', 51.0, doubt=True), row('B-A', 9, 'BBB', None, doubt=True)):
            got, note = rdps_stations.merge(SURVEY, sent([SAME[0], bad, SAME[2]]))
            self.assertEqual((network_map.build_stations_from_rdps(got)['BBB']['lat'], note['mistakes']), (15.1, 1))

    def test_new_station_beyond_the_surveyed_track_is_shown(self):
        got, note = rdps_stations.merge(SURVEY, sent(SAME + [row('B-A', 40, 'FAR', 15.6, far=True)]))
        self.assertEqual((network_map.build_stations_from_rdps(got)['FAR']['lat'], note['mistakes']), (15.6, 0))

    def test_small_or_missing_division_keeps_the_survey(self):
        got, note = rdps_stations.merge(SURVEY, {'divisions': {'UBL': [SAME[0]]}})
        self.assertEqual((note['kept'], note['used']), (['UBL', 'SBC'], []))
        self.assertEqual(len(got['UBL']), 3)
        self.assertEqual(rdps_stations.merge(SURVEY, None)[1]['used'], [])


if __name__ == '__main__':
    unittest.main()
