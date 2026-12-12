"""Tests for sources/assistant_pack.py (SAMARTH Assistant answer pack,
Phase 1, added 3-Dec-2026), plus aggregate.daily_log_unit (the Monthly
Progress sheet records MPT in metres, which the website showed as
"1,150 Km"). Synthetic data only; no network."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sources"))

from sources import assistant_pack as ap


def payload():
    return dict(
        meta=dict(asOf='27-Nov-2026', periodCovered='Apr - 20 Nov 2026', fleetSize=4,
                  statusCounts={'Active': 3, 'POH': 1}),
        progress=dict(
            machines=[
                dict(machine='DUO-3324', type='DUO', tamping='Tamping', div='MYS', srden='MYS Sr.DEN/N', status='Active',
                     unit='Km', annualTarget=558, targetToDate=357, actualToDate=423, pct=1.18),
                dict(machine='MDU-57219', type='MDU', tamping='Non-Tamping', div='MYS', srden='MYS Sr.DEN/C', status='Active',
                     unit='Km', annualTarget=25, targetToDate=15, actualToDate=2.9, pct=0.19),
                dict(machine='DUO-57434', type='DUO', tamping='Tamping', div='UBL', srden='UBL Sr.DEN/C', status='Active',
                     unit='Km', annualTarget=558, targetToDate=309, actualToDate=341, pct=0),   # sheet % column wrong
                dict(machine='BCM-351', type='BCM', tamping='Non-Tamping', div='UBL', srden='UBL Sr.DEN/W', status='POH',
                     unit='Km', annualTarget=0, targetToDate=0, actualToDate=0, pct=None),
            ],
            divRollup=[dict(div='MYS', pct=1.1, count=2), dict(div='UBL', pct=0.9, count=2)],
            typeFullNames={'DUO': 'Duomatic Tamping Machine'},
        ),
        networkMap=dict(asOfDate='26.11.2026', stations={
            'RGI': dict(div='MYS', machines=[
                dict(machine='DUO 3324', type='DUO', cat='tamping', div='MYS', srDen='N', block='SHV-AJP D/L'),
                dict(machine='MDU 57219', type='MDU', cat='nontamping', div='MYS')])},
            unmatched=[dict(machine='BCM 351', type='BCM', cat='nontamping', div='UBL', stabledAt='CPOH')]),
        exceptions=dict(latestDayLabel='26-Nov-2026', latestCatCounts={'Under IOH/POH': 1, 'Under Movement / Transit': 1},
                        latest=[
                            dict(Machine='BCM 351', Division='UBL', CategoryLabel='Under IOH/POH', Category='Under IOH/POH',
                                 Type='iohpoh', UnderSince='29.09.2026', DaysUnder=59, Location='At CPOH/RYP'),
                            dict(Machine='DUO 57434', Division='UBL', CategoryLabel='Under Movement / Transit',
                                 Category='M/C Failure in blk section', Type='transit', UnderSince='26.11.2026', DaysUnder=0,
                                 Remarks='Hose punctured, replaced.')]),
        fleet=dict(
            iohPohSchedule=dict(currentYear=dict(events=[
                dict(machine='DUO-3324', type='IOH', status='Overdue for Release', division='MYS', srden='MYS Sr.DEN/N',
                     month='Jun-26', overdueMonths=5, remarks='Waiting for release'),
                dict(machine='MDU-57219', type='IOH', status='Upcoming', division='MYS', month='Dec-26')])),
            iohPohOverdue=[dict(machine='DUO 3324', division='MYS', overdueIOHMonths=-3.1, overduePOHMonths=None,
                                lastIOHDate='03.07.2023')]),
    )


class TestMachineAnswers(unittest.TestCase):
    def setUp(self):
        self.pk = ap.build_assistant_pack(payload())

    def test_same_machine_from_every_sheet_joins_on_one_key(self):
        m = self.pk['machines'][ap.key('duo 3324')]
        self.assertEqual(set(m['parts']), {'prog', 'loc', 'fleet'})
        self.assertIn('At RGI (Mysuru Division), Sr.DEN/N, as on 26.11.2026', m['parts']['loc']['text'])
        self.assertIn('423 of 357 Km', m['parts']['prog']['text'])
        self.assertIn('Overdue for Release', m['parts']['fleet']['text'])
        self.assertIn('IOH overdue by 3.1 months', m['parts']['fleet']['text'])

    def test_number_only_lookup(self):
        self.assertEqual(self.pk['byNumber']['3324'], ['DUO3324'])

    def test_each_part_names_its_tab(self):
        m = self.pk['machines'][ap.key('BCM 351')]
        self.assertEqual(m['parts']['exc']['tab'], 'exceptions')
        self.assertEqual(m['parts']['loc']['tab'], 'overview')
        self.assertIn('not on the map', m['parts']['loc']['text'])

    def test_place_answer(self):
        self.assertIn('2 machine(s) (1 tamping, 1 non-tamping)', self.pk['stations']['RGI']['text'])


class TestListAnswers(unittest.TestCase):
    def setUp(self):
        self.pk = ap.build_assistant_pack(payload())

    def test_behind_target_uses_actual_over_target(self):
        t = self.pk['lists']['behind']['text']
        self.assertTrue(t.startswith('1 of 3 active machines'))
        self.assertIn('MDU-57219', t)
        self.assertNotIn('DUO-57434', t)           # 341 of 309 Km is ahead, whatever the % column says

    def test_overdue_release_and_due(self):
        self.assertIn('DUO-3324', self.pk['lists']['overdueRelease']['text'])
        self.assertIn('Nov-26 and Dec-26', self.pk['lists']['iohDue']['text'])
        self.assertIn('MDU-57219', self.pk['lists']['iohDue']['text'])

    def test_under_ioh_location_tidied(self):
        t = self.pk['lists']['underIoh']['text']
        self.assertIn('at CPOH/RYP', t)
        self.assertNotIn('At CPOH', t)

    def test_not_working_rows_for_any_day_limit(self):
        rows = self.pk['notWorking']['rows']
        self.assertEqual(rows[0]['days'], 59)

    def test_breakdowns(self):
        self.assertIn('DUO 57434', self.pk['lists']['breakdowns']['text'])

    def test_counts_and_types(self):
        self.assertIn('3 machines (1 tamping, 2 non-tamping)', self.pk['counts']['ALL']['text'])
        self.assertIn('Duomatic Tamping Machine', self.pk['types']['DUO']['text'])

    def test_brief_mentions_key_numbers(self):
        b = self.pk['brief']['text']
        self.assertIn('27-Nov-2026', b)
        self.assertIn('1 overdue for release', b)

    def test_payload_left_unchanged(self):
        p = payload()
        ap.build_assistant_pack(p)
        self.assertFalse(any('_pct' in m for m in p['progress']['machines']))

    def test_empty_payload_does_not_fail(self):
        pk = ap.build_assistant_pack({})
        self.assertEqual(pk['machines'], {})


class TestDailyLogUnit(unittest.TestCase):
    def test_metres_detected_for_km_machine(self):
        import aggregate
        log = [dict(value=1150), dict(value=1500), dict(value='Under shifting'), dict(value=900)]
        self.assertEqual(aggregate.daily_log_unit('Km', log), 'm')

    def test_km_kept(self):
        import aggregate
        self.assertEqual(aggregate.daily_log_unit('Km', [dict(value=1.3), dict(value=2.1)]), 'Km')
        self.assertEqual(aggregate.daily_log_unit('R/S', [dict(value=60)]), 'R/S')


if __name__ == '__main__':
    unittest.main()


class TestLossReasonsPassThrough(unittest.TestCase):
    """3-Dec-2026: the new Daily Progress sync sends the 10 time-loss
    columns as lossReasons; they must reach the map's machine panel."""

    def test_loss_reasons_kept(self):
        from sources import daily_positions
        payload = dict(asOfDate='01.12.2026', machines=[dict(
            machine='MPT 56943', div='MYS', stabledAt='SHYP', blockSection='SHYP -KNVH',
            lossReasons=[dict(label='Setting up time', minutes=5)])])
        pos = daily_positions.extract_positions(payload)['positions']
        self.assertEqual(pos['MPT 56943']['lossReasons'], [dict(label='Setting up time', minutes=5)])


class TestUsesProgressMetrics(unittest.TestCase):
    """Package B (13-Dec-2026): when progress.metrics is present the Assistant
    quotes the same figures as the website -- the sheet's own % (the user's
    decision 2), Tamping in Km with UNI turnouts apart (decision 1), and
    jurisdictions from the Daily Progress sheet incl. Dy.CE/CN (decision 6)."""

    def setUp(self):
        import datetime
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import test_progress_metrics as tpm
        import progress_metrics as pmod
        machines, cum, dps = tpm.fixture()
        metrics = pmod.build_metrics(machines, cum, dps, datetime.date(2026, 12, 1), 2026, '12-Dec-2026')
        self.pk = ap.build_assistant_pack(dict(meta=dict(asOf='12-Dec-2026', periodCovered=metrics['periodLabel']),
                                               progress=dict(machines=machines, metrics=metrics)))

    def test_tamping_lines(self):
        t = self.pk['lists']['tampingProgress']['text']
        self.assertIn('Tamping in Km (DUO): 93.8%', t)
        self.assertIn('UNI (T/O, kept separate from Km): 50.0%', t)

    def test_machine_shows_sheet_percent(self):
        self.assertIn('(0.0%)', self.pk['machines'][ap.key('DUO-2')]['parts']['prog']['text'])
        self.assertIn('not assessed: sheet shows #VALUE! in target', self.pk['machines'][ap.key('UNI-9')]['parts']['prog']['text'])

    def test_construction_jurisdiction_listed(self):
        self.assertIn('Dy.CE/CN/III/BNC', self.pk['srden'])
