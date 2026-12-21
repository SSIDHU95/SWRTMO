"""Tests for sources/work_stretch.py (21-Dec-2026): station chainage and placing a
machine's worked km on the RDPS survey line. Synthetic survey, no network calls."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from sources import work_stretch as W


def survey():
    """Two parallel routes AAA-BBB (UP and DN), km 100 to 102, a point every 10 m going north,
    with station AAA at km 100/000 and BBB at km 101/800."""
    out = []
    for route, dlon in (('AAA-BBB UP', 0.0), ('AAA-BBB DN', 0.00005)):
        for i in range(0, 201):
            ch = 100000 + i * 10
            out.append(dict(id=len(out), route=route, km=ch // 1000, distanceM=ch % 1000,
                            lat=15 + i * 0.00009, lon=75 + dlon,
                            stationCode='AAA' if i == 0 else 'BBB' if i == 180 else None))
    return {'UBL': out}


class Formatting(unittest.TestCase):
    def test_nearest_100_m_and_km_rollover(self):
        self.assertEqual(W.fmt_chainage(24224.5), '24/200')
        self.assertEqual(W.fmt_chainage(24960), '25/000')
        self.assertEqual(W.fmt_exact(198775), '198/775')


class StationChainage(unittest.TestCase):
    def test_one_entry_per_route(self):
        sc = W.station_chainages(survey())
        self.assertEqual(sorted(x['route'] for x in sc['BBB']), ['AAA-BBB DN', 'AAA-BBB UP'])
        self.assertEqual(sc['BBB'][0]['ch'], 101800)


class LocateWork(unittest.TestCase):
    def setUp(self):
        s = survey()
        self.ci, self.sc = W.build_chain_index(s), W.station_chainages(s)

    def test_section_on_stated_line_follows_survey(self):
        w = W.locate_work(dict(blockSection='AAA-BBB D/L', locationFrom=100.4, locationTo=100.9), self.ci, self.sc)
        self.assertEqual((w['kind'], w['route'], w['line']), ('section', 'AAA-BBB DN', 'DN'))
        self.assertEqual((w['chFrom'], w['chTo']), ('100/400', '100/900'))
        self.assertGreater(len(w['pts'][0]), 2)          # along the survey, not a straight 2-point line

    def test_reversed_km_and_line_not_stated(self):
        w = W.locate_work(dict(blockSection='AAA-BBB', locationFrom=100.9, locationTo=100.4), self.ci, self.sc)
        self.assertEqual((w['kind'], w['chFrom'], w['line']), ('section', '100/400', 'line not stated'))

    def test_km_outside_section_is_not_drawn(self):
        w = W.locate_work(dict(blockSection='AAA-BBB', locationFrom=150, locationTo=150.5), self.ci, self.sc)
        self.assertEqual(w['kind'], 'none')

    def test_yard_work_is_station_level(self):
        w = W.locate_work(dict(blockSection='BBB Yd Rd 6', locationFrom=0.25, locationTo=0.3), self.ci, self.sc)
        self.assertEqual((w['kind'], w['station']), ('yard', 'BBB'))

    def test_no_km_no_stretch(self):
        self.assertEqual(W.locate_work(dict(blockSection='AAA-BBB'), self.ci, self.sc)['kind'], 'none')


if __name__ == '__main__':
    unittest.main()
