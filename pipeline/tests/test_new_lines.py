"""New lines and doubling (sources/new_lines.py). Invented names and places."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from sources import new_lines, rdps_points, rdps_stations


def row(km, name, lat, lon=75.0, code='', status='Yet to start', place='Checked', dist=0):
    return dict(n=2, km=km, dist=dist, lat=lat, lon=lon, code=code, name=name, status=status, place=place)


def sheet(*tabs, doubling=()):
    return dict(version=1, divisions={}, newLines=dict(lines=[dict(tab='NEW ' + t, div=d, rows=r) for t, d, r in tabs], doubling=list(doubling)))


TRACK = [[15 + i * 0.01, 75.0] for i in range(41)]       # about 44 km
LAYERS = dict(tracksByDiv={'UBL': [dict(sheet='A', pts=TRACK)]}, stations={'AAA': dict(lat=15.0, lon=75.0), 'BBB': dict(lat=15.2, lon=75.0)})


class Lines(unittest.TestCase):
    def test_tab_names(self):
        self.assertTrue(all(map(new_lines.is_new_tab, ('NEW A-B', ' new a-b', 'Copy of NEW A-B'))))
        self.assertFalse(any(map(new_lines.is_new_tab, ('UBL-GTL DN', 'NEWTOWN-B', '', None))))

    def test_statuses(self):
        self.assertEqual([new_lines.status_key(t) for t in ('Commissioned', 'Target 2026-27', 'Work in progress', 'Yet to start', 'Proposed', 'Stage not given', None)], list('CTWBPNN'))

    def test_two_tabs_join_at_the_common_station(self):
        got = new_lines.build(sheet(('B', 'SBC', [row(10, 'Mid', 15.1), row(20, 'End', 15.2)]), ('A', 'UBL', [row(0, 'Start', 15.0), row(10, 'Mid', 15.1)])), LAYERS)
        self.assertEqual([(x['name'], x['divs'], len(x['stations'])) for x in got['lines']], [('Start - End', ['UBL', 'SBC'], 3)])
        self.assertEqual([s['div'] for s in got['lines'][0]['stations']], ['UBL', 'UBL', 'SBC'])

    def test_blank_place_is_worked_out_from_the_km(self):
        s = new_lines.build(sheet(('A', 'UBL', [row(0, 'Start', 15.0), row(5, 'Mid', None, None), row(20, 'End', 15.2)])), LAYERS)['lines'][0]['stations'][1]
        self.assertEqual((s['lat'], s['approx']), (15.05, True))

    def test_blank_place_at_the_end_is_left_blank(self):
        s = new_lines.build(sheet(('A', 'UBL', [row(0, 'Start', 15.0), row(20, 'End', None, None)])), LAYERS)['lines'][0]['stations'][1]
        self.assertIsNone(s['lat'])

    def test_typing_mistake_in_a_place_is_not_drawn(self):
        s = new_lines.build(sheet(('A', 'UBL', [row(0, 'Start', 15.0), row(10, 'Mid', 17.0), row(20, 'End', 15.2)])), LAYERS)['lines'][0]['stations'][1]
        self.assertEqual((s['lat'], s['approx']), (15.1, True))

    def test_commissioned_stretch_follows_the_track(self):
        a, b = new_lines.build(sheet(('A', 'UBL', [row(0, 'Start', 15.0), row(11, 'Mid', 15.1, status='Commissioned'), row(22, 'End', 15.2)])), LAYERS)['lines'][0]['stations'][1:]
        self.assertGreater(len(a['trk']), 5)
        self.assertNotIn('trk', b)

    def test_doubling_follows_the_track_and_a_missing_station_is_reported(self):
        d = [dict(work='W', type='2nd line', div='UBL/MYS', **{'from': 'AAA', 'to': t}, km=22, status='Proposed', note='') for t in ('BBB', 'ZZZ')]
        got = new_lines.build(sheet(doubling=d), LAYERS)
        self.assertEqual((got['doubling'][0]['divs'], got['notDrawn']), (['UBL', 'MYS'], ['AAA-ZZZ']))
        self.assertEqual([len(p['pts']) > 5 for p in got['doubling'][0]['parts']], [True, False])

    def test_no_tabs_gives_nothing(self):
        self.assertIsNone(new_lines.build(dict(divisions={}), LAYERS))
        self.assertIsNone(new_lines.build(None, None))


class KeptApart(unittest.TestCase):
    def test_new_tabs_never_count_as_survey(self):
        rows = [dict(id=i, division='UBL', route=r, km=1, distance_m=0, lat=15.0, lon=75.0, station_code='AAA', station_name='A') for i, r in enumerate(('A-B', 'NEW A-C'))]
        self.assertEqual([p['route'] for p in rdps_points.extract_points(rows)['UBL']], ['A-B'])

    def test_only_commissioned_confirmed_stations_become_ordinary(self):
        old = {'UBL': [dict(id=1, route='A-B', km=0, distanceM=0, lat=15.0, lon=75.0, stationCode='AAA', stationName='A', reviewNotes=None)]}
        p = sheet(('A', 'UBL', [row(0, 'A', 15.9, code='AAA', status='Commissioned'), row(5, 'Open', 15.05, code='OPN', status='Commissioned'),
                                row(9, 'Rough', 15.09, code='RGH', status='Commissioned', place='Approximate'), row(12, 'Later', 15.1, code='LTR')]))
        got, note = rdps_stations.merge(old, p)
        self.assertEqual([(x['stationCode'], x['lat']) for x in got['UBL']], [('AAA', 15.0), ('OPN', 15.05)])
        self.assertEqual(note['opened'], 1)


if __name__ == '__main__':
    unittest.main()
