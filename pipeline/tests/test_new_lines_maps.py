"""Stations and km of lines under construction on the machine and coach maps. Invented data."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from sources import camping_coaches, network_map, new_lines, work_stretch
from tests.test_new_lines import LAYERS, row, sheet

LINES = new_lines.build(sheet(('A', 'UBL', [row(0, 'Start', 15.0, code='AAA'), row(10, 'Mid', 15.1, code='MIDX', place='Approximate'), row(20, 'Farpoint (H)', 15.2)])), LAYERS)
SURVEY = dict(LAYERS, stations={'AAA': dict(lat=15.0, lon=75.0, code='AAA', div='UBL', confidence='surveyed', kind='rdps_station', source='x')})


def day(at, block='MIDX - AAA', a=4.0, b=6.0):
    return dict(asOfDate='01.12.2026', machines=[dict(div='UBL', machine='DUO 1', stabledAt=at, blockSection=block, locationFrom=a, locationTo=b)])


class Machines(unittest.TestCase):
    def place(self, at, lines=LINES):
        return network_map.build_network_map(None, day(at), layers=SURVEY, lines=lines)

    def test_station_of_a_new_line_gets_its_machine(self):
        st = self.place('MIDX')['stations']['MIDX']
        self.assertEqual((st['lat'], st['name'], st['div'], st['confidence']), (15.1, 'Mid', 'UBL', 'approximate'))

    def test_station_without_a_code_is_found_by_name(self):
        self.assertIn('FARPOINT', self.place('At Farpoint')['stations'])

    def test_surveyed_station_is_never_replaced(self):
        self.assertEqual(self.place('AAA')['stations']['AAA']['confidence'], 'surveyed')

    def test_without_new_lines_as_before(self):
        self.assertEqual(self.place('MIDX', None)['unmatched'][0]['reason'], 'station_not_found')


class Work(unittest.TestCase):
    def test_km_worked_lies_on_the_new_line(self):
        w = work_stretch.locate_work(day('MIDX')['machines'][0], {}, {}, new_lines.chain_routes(LINES))
        self.assertEqual((w['kind'], w['chFrom'], w['chTo']), ('section', '4/000', '6/000'))
        self.assertAlmostEqual(w['pts'][0][0][0], 15.04, places=3)

    def test_survey_comes_first(self):
        chain = {'A-B': dict(div='UBL', pts=[[16 + i * 0.001, 75.0, i * 100.0] for i in range(101)])}
        st = {'AAA': [dict(route='A-B', ch=0)], 'MIDX': [dict(route='A-B', ch=10000)]}
        self.assertEqual(work_stretch.locate_work(day('MIDX')['machines'][0], chain, st, new_lines.chain_routes(LINES))['route'], 'A-B')


class Coaches(unittest.TestCase):
    def test_coach_at_a_new_line_station(self):
        nm = network_map.build_network_map(None, day('AAA'), layers=SURVEY, lines=LINES)
        codes, _ = camping_coaches._stations(nm)
        self.assertEqual([camping_coaches._place(t, codes)[1]['lat'] for t in ('MIDX', 'Farpoint')], [15.1, 15.2])

    def test_light_copy_keeps_the_ends(self):
        s = new_lines.light(LINES, camping_coaches.simplify)['lines'][0]['stations']
        self.assertEqual(len(s), 3)


if __name__ == '__main__':
    unittest.main()
