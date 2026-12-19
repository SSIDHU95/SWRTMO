"""Tests for sources/ioh_poh_planning.py's extract_iohpoh_yearly() -- the
Fleet Health "IOH/POH Done - Year on Year" card (added 19-Dec-2026).

Pure-function test, synthetic data only (invented machine numbers and
dates, no network) -- same style as test_ioh_poh_current_year_progress.py.

What the user asked for: a year-on-year comparison of IOH/POH completed,
like the Progress tab's year-on-year charts, built from the IOH/POH
Planning workbook's own earlier year tabs. Rules agreed with her:
  - a machine counts in the year of the tab it is listed in, once a real
    completion date is on record (same rule as the current-year
    "Completed" status, so the current year always matches that figure);
  - three groups: IOH in SWR, POH in SWR, POH at CPOH/RYP ("Planned At");
  - the current year is compared with the same part of earlier years;
  - no card (None) until at least one earlier year tab is present.

Run from the pipeline directory:
    python3 -m unittest tests.test_ioh_poh_yearly -v
"""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sources import ioh_poh_planning as iohp

AS_OF = datetime.date(2026, 12, 19)


def _row(machine, planned_at, arrival=None, completion=None, days=None, stip=None, div='SBC'):
    return {
        'S. No.': 1, 'Machine No.': machine, 'Parent Division': div,
        'Planned At': planned_at,
        'Date of Arrival of machine to depot': arrival,
        'Actual Date of Completion of IOH/POH': completion,
        'Total days taken for completion': days,
        'Stipulated days as per RDSO': stip,
    }


def _block(poh=(), ioh=(), sheet=None, fy=None):
    b = {'poh': {'rows': list(poh)}, 'ioh': {'rows': list(ioh)}}
    if sheet:
        b['sheetName'] = sheet
    if fy:
        b['fy'] = fy
    return b


def _payload(current, past=None):
    p = {'currentYearProgress': current}
    if past is not None:
        p['pastYears'] = past
    return p


CURRENT = _block(
    poh=[_row('TST-101', 'CPOH/RYP', '01.05.2026', '20.07.2026', 80, 90),
         _row('TST-102', 'STMRD/SBC', '01.06.2026', '15.11.2026', 120, 90),
         _row('TST-103', 'CPOH/RYP', '10.11.2026', 'TDC: 10.01.2027')],
    ioh=[_row('TST-201', 'STMRD/SBC', '01.04.2026', '05.05.2026', 34, 30),
         _row('TST-202', 'ZBD/UBL', None, None)],
    sheet='Progress 2026-2027', fy='2026-27')

PAST = [
    _block(poh=[_row('TST-301', 'CPOH/RYP', '01.04.2025', '30.06.2025', 90, 90)],
           ioh=[_row('TST-401', 'STMRD/SBC', '01.01.2026', '10.02.2026', 40, 30),
                _row('TST-402', 'STMRD/SBC', '01.05.2025', '01.06.2025', 31, 30)],
           sheet='2025-2026', fy='2025-26'),
    _block(ioh=[_row('TST-501', 'ZBD/UBL', '01.06.2024', '01.07.2024', 30, 30)],
           sheet='2024-2025'),  # no fy key: label taken from the tab name
]


class NoEarlierYear(unittest.TestCase):
    """Before the updated sync runs there is no pastYears: the card must
    stay hidden (None), not show a single bar."""

    def test_none_without_past_years(self):
        self.assertIsNone(iohp.extract_iohpoh_yearly(_payload(CURRENT), AS_OF))

    def test_none_with_empty_past_years(self):
        self.assertIsNone(iohp.extract_iohpoh_yearly(_payload(CURRENT, []), AS_OF))

    def test_none_for_empty_payload(self):
        self.assertIsNone(iohp.extract_iohpoh_yearly(None, AS_OF))


class Counting(unittest.TestCase):

    def setUp(self):
        self.y = iohp.extract_iohpoh_yearly(_payload(CURRENT, PAST), AS_OF)
        self.by = {e['fy']: e for e in self.y['years']}

    def test_years_oldest_first(self):
        self.assertEqual([e['fy'] for e in self.y['years']], ['2024-25', '2025-26', '2026-27'])
        self.assertEqual(self.y['currentFy'], '2026-27')
        self.assertEqual([e['current'] for e in self.y['years']], [False, False, True])

    def test_three_groups_by_planned_at(self):
        self.assertEqual(self.by['2026-27']['done'], {'iohSwr': 1, 'pohSwr': 1, 'pohCpoh': 1})
        self.assertEqual(self.by['2025-26']['done'], {'iohSwr': 2, 'pohSwr': 0, 'pohCpoh': 1})
        self.assertEqual(self.by['2024-25']['total'], 1)

    def test_tentative_date_is_not_done(self):
        """'TDC: ...' is an estimate, not a completion -- counted as under
        way for the current year, never as done."""
        cur = self.by['2026-27']
        self.assertEqual(cur['total'], 3)
        self.assertEqual(cur['underWay'], 1)
        under = [m for m in cur['machines'] if m.get('underWay')]
        self.assertEqual([m['machine'] for m in under], ['TST-103'])

    def test_current_total_matches_completed_status(self):
        cyp = iohp.extract_current_year_progress(_payload(CURRENT, PAST), AS_OF)
        completed = sum(1 for r in cyp if r['Status'] == 'Completed')
        self.assertEqual(self.by['2026-27']['total'], completed)

    def test_same_part_of_earlier_year(self):
        """2025-26 to 19.12.2025: TST-301 (Jun) and TST-402 (Jun) yes,
        TST-401 (Feb 2026) no."""
        last = self.by['2025-26']
        self.assertEqual(last['cutoff'], '19.12.2025')
        self.assertEqual(last['samePeriodTotal'], 2)
        self.assertEqual(last['samePeriod'], {'iohSwr': 1, 'pohSwr': 0, 'pohCpoh': 1})
        self.assertEqual(self.by['2026-27']['cutoff'], '19.12.2026')

    def test_machines_sorted_by_completion_with_days(self):
        done = [m for m in self.by['2026-27']['machines'] if not m.get('underWay')]
        self.assertEqual([m['machine'] for m in done], ['TST-201', 'TST-101', 'TST-102'])
        self.assertEqual((done[2]['days'], done[2]['stipulated']), (120, 90))

    def test_earlier_years_have_no_under_way(self):
        self.assertEqual(self.by['2025-26']['underWay'], 0)


class Dates(unittest.TestCase):

    def test_cutoff_before_april(self):
        """In Feb 2027 the same part of 2025-26 ends in Feb 2026."""
        self.assertEqual(iohp._same_day_in_fy(2025, datetime.date(2027, 2, 10)), datetime.date(2026, 2, 10))

    def test_leap_day_falls_back(self):
        self.assertEqual(iohp._same_day_in_fy(2026, datetime.date(2028, 2, 29)), datetime.date(2027, 2, 28))

    def test_fy_labels(self):
        self.assertEqual(iohp._fy_label('Progress 2026-2027'), '2026-27')
        self.assertEqual(iohp._fy_label('2024-25'), '2024-25')
        self.assertIsNone(iohp._fy_label('2024-2026'))
        self.assertIsNone(iohp._fy_label('SUMMARY'))


class Robustness(unittest.TestCase):

    def test_repeat_and_future_tabs_ignored(self):
        past = PAST + [_block(ioh=[_row('TST-901', 'X', '01.01.2026', '02.01.2026')], fy='2025-26'),
                       _block(ioh=[_row('TST-902', 'X', '01.01.2028', '02.01.2028')], fy='2027-28')]
        y = iohp.extract_iohpoh_yearly(_payload(CURRENT, past), AS_OF)
        self.assertEqual([e['fy'] for e in y['years']], ['2024-25', '2025-26', '2026-27'])
        self.assertEqual({e['fy']: e['total'] for e in y['years']}['2025-26'], 3)

    def test_text_days_left_out(self):
        past = [_block(ioh=[_row('TST-601', 'X', '01.05.2025', '01.06.2025', 'NA', '30')], fy='2025-26')]
        y = iohp.extract_iohpoh_yearly(_payload(CURRENT, past), AS_OF)
        m = y['years'][0]['machines'][0]
        self.assertIsNone(m['days'])
        self.assertEqual(m['stipulated'], 30)

    def test_bad_past_years_shape(self):
        self.assertIsNone(iohp.extract_iohpoh_yearly(_payload(CURRENT, {'oops': 1}), AS_OF))


if __name__ == '__main__':
    unittest.main()
