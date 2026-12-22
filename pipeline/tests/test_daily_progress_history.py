"""Tests for sources/daily_progress_history.py (21-Dec-2026): the map drawer's
last 15 working Daily Progress records per machine. Synthetic rows only."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from sources import daily_progress_history as H
from sources import work_stretch as W
from tests.test_work_stretch import survey


def day(iso, dd, machines):
    return {'tab_date': iso, 'payload': {'asOfDate': dd, 'machines': machines}}


class History(unittest.TestCase):
    def test_newest_first_and_only_days_the_machine_appears(self):
        rows = [day('2026-12-18', '18.12.2026', [dict(div='UBL', machine='BCM 001', stabledAt='AAA', actualTotal=0.5)]),
                day('2026-12-20', '20.12.2026', [dict(div='UBL', machine='BCM 001', stabledAt='BBB', actualTotal=0.7)]),
                day('2026-12-19', '19.12.2026', [dict(div='UBL', machine='MPT 002', stabledAt='AAA')])]
        h = H.build_history(rows)
        self.assertEqual(h['days'], ['20.12.2026', '19.12.2026', '18.12.2026'])
        recs = h['machines']['BCM 001']
        self.assertEqual([r['date'] for r in recs], ['20.12.2026', '18.12.2026'])   # 19th: no record, not zero
        self.assertEqual(recs[0]['actualTotal'], 0.7)
        self.assertNotIn('actualTotal', h['machines']['MPT 002'][0])                # missing stays missing

    def test_every_block_of_a_day_is_kept(self):
        b = [dict(blockSection='AAA-BBB', durationMinutes=85), dict(blockSection='BBB', durationMinutes=75)]
        rows = [day('2026-12-20', '20.12.2026', [dict(div='UBL', machine='BCM 001', durationMinutes=160, blocks=b)])]
        self.assertEqual(H.build_history(rows)['machines']['BCM 001'][0]['blocks'], b)

    def test_at_most_15_records(self):
        rows = [day(f'2026-11-{d:02d}', f'{d:02d}.11.2026', [dict(div='UBL', machine='BCM 001')]) for d in range(1, 21)]
        self.assertEqual(len(H.build_history(rows)['machines']['BCM 001']), H.MAX_RECORDS)

    def test_work_located_for_each_day(self):
        s = survey(); ci, sc = W.build_chain_index(s), W.station_chainages(s)
        rows = [day('2026-12-20', '20.12.2026', [dict(div='UBL', machine='BCM 001', blockSection='AAA-BBB D/L',
                                                      locationFrom=100.4, locationTo=100.9)])]
        w = H.build_history(rows, ci, sc)['machines']['BCM 001'][0]['work']
        self.assertEqual((w['kind'], w['chFrom'], w['chTo']), ('section', '100/400', '100/900'))


if __name__ == '__main__':
    unittest.main()
