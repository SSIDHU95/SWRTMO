"""Tests for progress_metrics.py (Package B, 13-Dec-2026).

Synthetic fixtures only, no network. Each class names the decision or the
real sheet situation that motivated it (decisions 1-9 taken by the user on
12-Dec-2026; sheet situations seen in her 12-Dec Cumulative Progress and
Daily Progress workbooks)."""
import datetime
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import progress_metrics as pm  # noqa: E402

MON = ['Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov']


def mrow(name, unit, months, target, actual, pct, annual=None, div='UBL'):
    r = {'Machine': name, 'DIV': div, 'Unit': unit, 'Target': target, 'Actual prog.': actual, '% of Prog.': pct, 'RowType': 'machine'}
    r.update(dict(zip(MON, months)))
    if annual is not None:
        r['Annual Target'] = annual
    return r


def total(label, a, t, p):
    return {'Sl. No': label, 'Actual prog.': a, 'Target': t, '% of Prog.': p, 'RowType': 'total'}


def machine(name, typ, tamping, unit, months, t, a, pct, status='Active', home='UBL', secondary=None):
    m = dict(machine=name, type=typ, tamping=tamping, unit=unit, targetToDate=t, actualToDate=a, pct=pct, status=status,
             homeDiv=home, div=home, workingAt=home, secondary=secondary)
    for k, v in zip([x.lower() for x in MON], months):
        m[k] = v
    return m


def fixture(cur_title='Track Machines Performance during 2026-27 up to November-2026'):
    cur = [
        mrow('DUO-1', 'Km', [10] * 8, 80, 80, 1.0),
        mrow('DUO-2', 'Km', ['New M/c', 10, 10, 10, 10, 10, 10, 10], 80, 70, 0),      # sheet % cell wrong (0)
        total('Total (Km)', 150, 160, 0.9375),
        mrow('UNI-1', 'T/O', [5] * 8, 80, 40, 0.5),
        mrow('PCT-027', 'T/O', [5] * 8, 80, 40, 0.5),
        mrow('UNI-9', 'T/O', [5] * 8, '#VALUE!', 40, '#VALUE!'),      # as UNI-8269 on 12-Dec ('Point 11' typed in Target / Month)
        total('Total (T/O)', 120, 240, 0.5),
        total('GT- Cumulative Plain Track', 150, 160, 0.9375),
        mrow('BCM-1', 'Km', [1] * 8, 8, 8, 1.0),
        {'Unit': 'T/O', 'Target': 4, 'Actual prog.': 1, '% of Prog.': 0.25, 'RowType': 'secondary', 'SecondaryOf': 'BCM-1'},
        total('Total (Km)', 8, 8, 1.0),
        total('Total (T/O)', 1, 4, 0.25),
        mrow('T-28 (908A&B)', 'T/O', [1] * 8, 8, 8, 1.0),
        mrow('T-28 (03&04)', 'T/O', [1] * 8, 8, 4, 0.5),
    ]
    prior = [
        mrow('DUO-1', 'Km', [8] * 12, 96, 96, 1.0),
        mrow('UNI-1', 'T/O', [4] * 12, 48, 48, 1.0),
        mrow('PCTM-027', 'T/O', [4] * 12, 48, 48, 1.0),
        mrow('BCM-1', 'Km', [2] * 12, 24, 24, 1.0),
        mrow('T-28 (908A&B)', 'T/O', [2] * 12, 24, 24, 1.0),
        mrow('T-28 (03&04)', 'T/O', [3] * 12, 36, 36, 1.0),
    ]
    cum = {'years': {'2025-2026': {'title': 'up to Mar-2026', 'rows': prior}, '2026-2027': {'title': cur_title, 'rows': cur}}}
    machines = [
        machine('DUO-1', 'DUO', 'Tamping', 'Km', [10] * 8, 80, 80, 1.0),
        machine('DUO-2', 'DUO', 'Tamping', 'Km', [None] + [10] * 7, 80, 70, 0),
        machine('UNI-1', 'UNI', 'Tamping', 'T/O', [5] * 8, 80, 40, 0.5),
        machine('PCT-027', 'UNI', 'Tamping', 'T/O', [5] * 8, 80, 40, 0.5, home='SBC'),
        machine('BCM-1', 'BCM', 'Non-Tamping', 'Km', [1] * 8, 8, 8, 1.0, status='Deputed-KRCL',
                secondary=dict(unit='T/O', targetToDate=4, actualToDate=1, pct=0.25, **{k: 0 for k in ['apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov']})),
        machine('UNI-9', 'UNI', 'Tamping', 'T/O', [5] * 8, None, 40, None, home='MYS'),
        machine('T-28 (908A&B)', 'PCCM', 'Non-Tamping', 'T/O', [1] * 8, 8, 8, 1.0, home='SBC'),
        machine('T-28 (03&04)', 'PCCM', 'Non-Tamping', 'T/O', [1] * 8, 8, 4, 0.5, home='MYS'),
    ]
    dps = {'asOfDate': '11.12.2026', 'machines': [
        {'machine': 'DUO 1', 'srDen': 'OL Sr.DEN. W.', 'division': 'UBL'},
        {'machine': 'DUO 2', 'srDen': 'OL Sr.DEN. W.', 'division': 'UBL'},
        {'machine': 'UNI 1', 'srDen': 'DYCE/CN/III/BNC', 'division': 'UBL'},
        {'machine': 'PCT 027', 'srDen': 'RVNL', 'division': 'UBL'},
        {'machine': 'UNI 9', 'srDen': 'OL Sr. DEN N', 'division': 'MYS'},
        {'machine': 'T-28 (908 A&B)', 'srDen': 'OL Sr. DEN W.', 'division': 'SBC'},
        {'machine': 'T-28 (403&404)', 'srDen': 'OL Sr. DEN C', 'division': 'MYS'},   # the Daily Progress sheet's name for T-28 (03&04)
    ]}
    return machines, cum, dps


def build(**kw):
    machines, cum, dps = fixture(**kw)
    return pm.build_metrics(machines, cum, dps, datetime.date(2026, 12, 1), 2026, '12-Dec-2026')


class TestPeriodFromSheetTitle(unittest.TestCase):
    """Decision 8 (period wording as in the sheet title) and decision 4
    (YoY on completed months only)."""

    def test_full_month_title(self):
        p = pm.period_info('Track Machines Performance during 2026-27 up to November-2026', None, 2026)
        self.assertEqual(p['label'], 'Apr–Nov 2026')
        self.assertEqual(p['completed'], MON)

    def test_part_month_title_keeps_yoy_to_completed_months(self):
        p = pm.period_info('Track Machines Performance during 2026-27 up to 8th December-2026', None, 2026)
        self.assertEqual(p['label'], 'Apr – 8 Dec 2026')
        self.assertEqual(p['completed'], MON)

    def test_no_date_in_title_falls_back_to_target_date(self):
        p = pm.period_info('Track Machines Performance', datetime.date(2026, 12, 1), 2026)
        self.assertEqual(p['label'], 'Apr–Nov 2026')
        self.assertEqual(p['completed'], MON)

    def test_title_cannot_widen_window_past_the_target(self):
        p = pm.period_info('Track Machines Performance during 2026-27 up to December-2026', datetime.date(2026, 12, 1), 2026)
        self.assertEqual(p['completed'], MON)          # target runs to 30 Nov: December is not compared yet

    def test_window_label_into_next_calendar_year(self):
        self.assertEqual(pm.window_label(MON + ['Dec', 'Jan'], 2026), 'Apr 2026–Jan 2027')


class TestTampingKmAndTurnouts(unittest.TestCase):
    """Decision 1: UNI in turnouts (T/O) is never added to Km; decision 2:
    the fleet uses the sheet's own total rows when they reconcile."""

    def setUp(self):
        self.m = build()

    def test_km_only_km_types(self):
        km = self.m['scopes']['fleet']['tamping']['km']
        self.assertEqual(km['types'], ['DUO'])
        self.assertTrue(km['fromSheet'])
        self.assertEqual(km['pText'], '93.8%')            # the sheet's GT row, 150 / 160

    def test_uni_separate_in_turnouts_from_its_own_total_row(self):
        sep = self.m['scopes']['fleet']['tamping']['separate']
        self.assertEqual([(d['type'], d['unit']) for d in sep], [('UNI', 'T/O')])
        # Sheet's UNI 'Total (T/O)' (120 / 240) -- not the BCM block's 'Total (T/O)' (1 / 4)
        self.assertEqual(sep[0]['pText'], '50.0%')
        self.assertTrue(sep[0]['fromSheet'])

    def test_bcm_second_measure_uses_its_own_block_total(self):
        nt = {(d['type'], d['unit']): d for d in self.m['scopes']['fleet']['nonTamping']['types']}
        self.assertEqual(nt[('BCM', 'T/O')]['pText'], '25.0%')

    def test_sheet_total_that_does_not_reconcile_goes_to_checks(self):
        machines, cum, dps = fixture()
        cum['years']['2026-2027']['rows'][7]['Actual prog.'] = 999
        m = pm.build_metrics(machines, cum, dps, datetime.date(2026, 12, 1), 2026, 'x')
        self.assertFalse(m['scopes']['fleet']['tamping']['km']['fromSheet'])
        self.assertTrue(any('GT- Cumulative Plain Track' in c for c in m['checks']))


class TestSheetPercentSupersedes(unittest.TestCase):
    """Decision 2: the sheet's '% of Prog.' cell is shown, even when it
    disagrees with Actual / Target (then it goes to the admin check list)."""

    def setUp(self):
        self.m = build()

    def test_shown_percent_is_the_sheet_cell(self):
        meas = self.m['machines']['DUO-2']['measures'][0]
        self.assertEqual(meas['p'], 0)
        self.assertEqual(meas['pText'], '0.0%')
        self.assertTrue(any('DUO-2' in c and "'% of Prog.' shows 0.0%" in c for c in self.m['checks']))

    def test_error_cell_is_not_assessed_never_filled(self):
        meas = self.m['machines']['UNI-9']['measures'][0]
        self.assertIsNone(meas['p'])
        self.assertEqual(meas['state'], 'sheet shows #VALUE! in target')
        self.assertTrue(any('UNI-9' in c for c in self.m['checks']))

    def test_half_up_rounding_of_sheet_value(self):
        self.assertEqual(pm.pct_text(0.5045), '50.5%')
        self.assertEqual(pm.pct_text(0.99951), '99.9%')


class TestPlacement(unittest.TestCase):
    """Decisions 5-7: jurisdiction from the Daily Progress sheet, Dy.CE/CN and
    agencies as their own jurisdictions, deputed machines on their own row;
    the two T-28s kept apart by exact name."""

    def setUp(self):
        self.m = build()

    def test_construction_and_agency(self):
        self.assertEqual(self.m['machines']['UNI-1']['placement'], dict(kind='Construction', key='Dy.CE/CN/III/BNC', div='UBL'))
        self.assertEqual(self.m['machines']['PCT-027']['placement']['kind'], 'Other agency')
        self.assertIn('Dy.CE/CN/III/BNC', self.m['messages'])
        self.assertIn('RVNL', self.m['messages'])

    def test_deputed_counts_in_fleet_and_home_not_in_working_division(self):
        s = self.m['scopes']
        self.assertIn('BCM-1', s['fleet']['machines'])
        self.assertIn('BCM-1', s['W:Deputed — KRCL']['machines'])
        self.assertNotIn('BCM-1', s['W:UBL']['machines'])
        self.assertIn('BCM-1', s['H:UBL']['machines'])

    def test_t28s_kept_apart(self):
        self.assertEqual(self.m['machines']['T-28 (908A&B)']['placement']['key'], 'SBC Sr.DEN/W')
        self.assertEqual(self.m['machines']['T-28 (03&04)']['placement']['key'], 'MYS Sr.DEN/C')


class TestYearOnYear(unittest.TestCase):
    """Decision 4: same completed months both sides; statuses instead of 0."""

    def setUp(self):
        self.m = build()

    def test_equal_months(self):
        y = self.m['machines']['DUO-1']['yoy']
        self.assertEqual((y['prior'], y['cur'], y['status']), (64, 80, 'comparable'))   # 8 x 8 vs 8 x 10, Dec excluded

    def test_new_machine_note(self):
        self.assertEqual(self.m['machines']['DUO-2']['yoy']['status'], 'new this year per sheet note')

    def test_pctm_prior_name_matches_pct(self):
        y = self.m['machines']['PCT-027']['yoy']
        self.assertEqual((y['status'], y['prior']), ('comparable', 32))

    def test_t28_prior_rows_not_collapsed(self):
        self.assertEqual(self.m['machines']['T-28 (908A&B)']['yoy']['prior'], 16)
        self.assertEqual(self.m['machines']['T-28 (03&04)']['yoy']['prior'], 24)

    def test_uni_turnout_line_in_message(self):
        self.assertIn('UNI turnouts: 32 → 40 T/O (+25.0%)', self.m['messages']['RVNL'])


class TestMessageFormat(unittest.TestCase):
    """Decision 9: approved format (SAMARTH_PackageB_Message_Formats.pdf)."""

    def test_construction_message_exact(self):
        msg = build()['messages']['Dy.CE/CN/III/BNC']
        self.assertEqual(msg, '\n'.join([
            '*Progress vs Target — Dy.CE/CN/III/BNC*',
            'Cumulative Apr–Nov 2026, against pro-rata target | data as on 12-Dec-2026',
            'Machines: 1 (all working)',
            '',
            '*Tamping*',
            'UNI (turnouts): 40 of 80 T/O = 50.0% (short by 40 T/O)',
            'On target: 0 of 1 type | 0 of 1 machine',
            '',
            '*Below pro-rata target* (lowest first)',
            '1. UNI-1 — 50.0% (40 of 80 T/O)',
            '',
            '*Year-on-Year* (machines now here; Apr–Nov last year vs this year)',
            'UNI turnouts: 32 → 40 T/O (+25.0%)',
            '',
            '*Request:* please review progress with the machines listed above to close the gap against pro-rata target.',
            '',
            '— Dy.CE/TM, SWR']))

    def test_json_serialisable(self):
        json.dumps(build())


if __name__ == '__main__':
    unittest.main()


class TestShortfallSheetChecks(unittest.TestCase):
    """Option 9A(a): rows of the Shortfall Reasons sheet that disagree with
    themselves are listed for admins (seen in her 07.12.2026 sheet: MPT 56591
    IOH/POH 185 vs Total down Days 66; BCM 392's UBL division row with more
    days available than total days; 'Total down Days' vs 'Total Down Days'
    headers that differ only in capitals)."""

    def row(self, name, div, **kw):
        r = {'rowType': 'machine', 'Machine Type & No.': name, 'Div': div, 'M/c made available': 200, 'IOH/ POH': 0, 'Under Repair': 0,
             'Sch. Maintenance': 0, 'M/c Staff account': 0, 'Shift change': 0, 'Total down Days': 0, '%ge machine availability': 200 / 251,
             'Block Granted': 180, 'Block not given': 20, 'Block Not Planned': 0, 'Bad weather': 0, 'M/c Shifting': 0, 'Depot work': 0,
             'TXR Examination': 0, 'Others': 0, 'Div down days': 20, 'Total Down Days': 20, '%ge machine utilisation': 0.9, 'Total days': 251}
        r.update(kw)
        return r

    def test_checks(self):
        raw = {'machineWiseShortfall': {'tamping': {'rows': [
            self.row('CSM 1', 'UBL'),
            self.row('MPT 56591', 'SBC', **{'IOH/ POH': 185, 'Total down Days': 66}),
            self.row('BCM 392', 'MYS'),
            self.row(None, 'UBL', **{'M/c made available': 120, 'Total days': 68, '%ge machine availability': 120 / 68,
                                     'Block Granted': 108}),
            {'rowType': 'total', 'group': 'UNIMAT', '%ge machine availability': 5.3386},
        ]}, 'nonTamping': None}}
        c = pm.shortfall_checks(raw)
        self.assertIn("Shortfall — MPT 56591: machine-side reasons add up to 185 d; 'Total down Days' shows 66", c)
        self.assertIn("Shortfall — BCM 392 (UBL row): 'M/c made available' 120 is more than 'Total days' 68", c)
        self.assertIn("Shortfall — 'UNIMAT Total' row: '% machine availability' shows 533.9%", c)
        self.assertFalse(any('CSM 1' in x for x in c))
