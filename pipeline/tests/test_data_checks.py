"""Tests for data_checks.py (19-Dec-2026): the data checks that moved from
the dashboard to the admin portal's Data checks page, and the Sheet sync
status. Each check must give exactly what the website's own rules gave
(index.html sfrawBuildEntities / sfrawSideChecks / sfrawMatchProgress /
SFRAW.recon / dqMachineNotes), so nothing that used to be flagged is lost
when the dashboard stops showing the flags. Synthetic data only; no network."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import data_checks as dc


def srow(name, group, div, **cols):
    r = {'rowType': 'machine', 'Machine Type & No.': name, 'group': group, 'Div': div,
         'Total days': 100, 'M/c made available': 90}
    r.update(cols)
    return r


def payload(rows=None, machines=None, placements=None, period='Period: 01/04/2026 to 13/12/2026'):
    machines = machines if machines is not None else [
        {'machine': 'CSM-901', 'type': 'CSM', 'tamping': 'Tamping', 'unit': 'Km'},
        {'machine': 'BCM-777', 'type': 'BCM', 'tamping': 'Non-Tamping', 'unit': 'Km'},
        {'machine': 'BCM-501', 'type': 'BCM', 'tamping': 'Non-Tamping', 'unit': 'Km'},
        {'machine': 'T-28 (11&12)', 'type': 'T', 'tamping': 'Non-Tamping', 'unit': 'T/O'},
        {'machine': 'T-28 (21A&B)', 'type': 'T', 'tamping': 'Non-Tamping', 'unit': 'T/O'},
        {'machine': 'RBMV-415', 'type': 'RBMV', 'tamping': 'Non-Tamping', 'unit': 'R/S'},
        {'machine': 'UNI-8001', 'type': 'UNI', 'tamping': 'Tamping', 'unit': 'T/O'},
        {'machine': 'SRGM-07', 'type': 'SRGM', 'tamping': 'Non-Tamping', 'unit': 'T/O'},
    ]
    placements = placements if placements is not None else {
        'CSM-901': {'kind': 'Sr.DEN', 'key': 'UBL Sr.DEN/C', 'div': 'UBL'},
        'BCM-777': {'kind': 'Sr.DEN', 'key': 'UBL Sr.DEN/E', 'div': 'UBL'},
        'BCM-501': {'kind': 'Deputed', 'key': 'OUTSIDE', 'div': None},
        'T-28 (11&12)': {'kind': 'Sr.DEN', 'key': 'MYS Sr.DEN/W', 'div': 'MYS'},
        'UNI-8001': {'kind': 'Other agency', 'key': 'AGENCY-X', 'div': 'SBC'},
    }
    return {
        'progress': {'machines': machines, 'metrics': {
            'version': 1, 'jurisdictionKeys': ['UBL Sr.DEN/C', 'UBL Sr.DEN/E', 'MYS Sr.DEN/W', 'AGENCY-X'],
            'machines': {k: {'placement': v} for k, v in placements.items()}}},
        'rawSources': {'shortfallReasonsRaw': {
            'divisionAvailability': {'period': period},
            'machineWiseShortfall': {'tamping': {'rows': rows if rows is not None else []}, 'nonTamping': None}}},
        'networkMap': {'asOfDate': '17.12.2026', 'unmatched': []},
        'infraMap': {'asOf': '18.12.2026', 'unmappedStations': [], 'sheetIssues': []},
    }


class TestShortfallRows(unittest.TestCase):
    """A machine's division rows are added up before its reasons are checked
    against its own totals (a machine that worked in three divisions, whose
    division-side reasons add up to more than its 'Div down days')."""

    def test_rows_added_up_then_checked(self):
        rows = [srow('BCM 777', 'BCM', 'MYS', **{'Block not given': 30, 'Div down days': 30, 'Total down Days': 0}),
                {'rowType': 'machine', 'group': 'BCM', 'Div': 'SBC', 'Block not given': 18, 'Div down days': 18},
                {'rowType': 'machine', 'group': 'BCM', 'Div': 'UBL', 'Bad weather': 20, 'Div down days': 11},
                {'rowType': 'total', 'group': 'BCM'}]
        e = dc.shortfall_entities(rows)
        self.assertEqual(len(e), 1)
        self.assertEqual(e[0]['divisions'], ['MYS', 'SBC', 'UBL'])
        self.assertEqual((e[0]['divSum'], e[0]['divDownDays']), (68, 59))
        self.assertTrue(e[0]['checkSheet'])
        self.assertEqual([c['side'] for c in dc.side_checks(e[0])], ['div'])

    def test_machine_side_and_blank_total(self):
        rows = [srow('CSM 901', 'CSM', 'UBL', **{'Under Repair': 5, 'Total down Days': 9, 'Bad weather': 3, 'Div down days': None})]
        e = dc.shortfall_entities(rows)[0]
        sides = {c['side']: c for c in dc.side_checks(e)}
        self.assertEqual((sides['tmo']['sum'], sides['tmo']['total']), (5, 9))
        self.assertEqual((sides['div']['sum'], sides['div']['blank']), (3, True))
        # a blank 'Div down days' with no division-side reasons is not a mismatch (as on the website)
        e2 = dc.shortfall_entities([srow('CSM 901', 'CSM', 'UBL', **{'Div down days': None})])[0]
        self.assertTrue(e2['divOk'] and e2['divBlank'])

    def test_no_machine_side_total_is_not_a_mismatch(self):
        rows = [srow('CSM 901', 'CSM', 'UBL', **{'Under Repair': 5, 'Div down days': 0})]
        e = dc.shortfall_entities(rows)[0]
        self.assertTrue(e['tmoOk'])
        self.assertFalse(e['checkSheet'])

    def test_half_day_rounds_like_the_website(self):
        rows = [srow('CSM 901', 'CSM', 'UBL', **{'Under Repair': 4.5, 'Total down Days': 5, 'Div down days': 0})]
        self.assertTrue(dc.shortfall_entities(rows)[0]['tmoOk'])      # Math.round(4.5) == 5

    def test_untyped_row_is_listed_not_flagged(self):
        rows = [srow('April', None, None)]
        e = dc.shortfall_entities(rows)[0]
        self.assertTrue(e['noType'])
        self.assertFalse(e['checkSheet'])
        self.assertEqual(dc.side_checks(e), [])


class TestNameMatching(unittest.TestCase):
    """Same tiers as the website; ambiguous names stay unmatched."""

    def setUp(self):
        self.m = dc._Matcher(payload()['progress']['machines'])

    def name(self, s):
        hit = self.m.match(s)
        return hit['machine'] if hit else None

    def test_tiers(self):
        self.assertEqual(self.name('CSM 901'), 'CSM-901')
        self.assertEqual(self.name('UNIMAT 8001'), 'UNI-8001')          # alias
        self.assertEqual(self.name('U8001'), 'UNI-8001')                # U<digits>
        self.assertEqual(self.name('SRGM'), 'SRGM-07')                  # bare name, one machine with that prefix
        self.assertEqual(self.name('T28 11 & 12'), 'T-28 (11&12)')      # last digit run, unique

    def test_ambiguous_or_coincidental_left_unmatched(self):
        self.assertIsNone(self.name('T-28'))                            # two T-28s
        self.assertIsNone(self.name('RBMV 015'))                        # not RBMV-415 just because both end in 15
        self.assertIsNone(self.name('XTR'))


class TestBuild(unittest.TestCase):

    def rows(self):
        return [srow('CSM 901', 'CSM', 'UBL', **{'Under Repair': 5, 'Total down Days': 5, 'Div down days': 0}),
                srow('BCM 777', 'BCM', 'UBL', **{'Bad weather': 68, 'Div down days': 59, 'Total down Days': 0}),
                srow('BCM 501', 'BCM', 'MYS', **{'Div down days': 0, 'Total down Days': 0}),
                srow('XTR', 'XTR', 'SBC', **{'Div down days': 0, 'Total down Days': 0}),
                srow('RBMV 015', 'RBMV', 'SBC', **{'Div down days': 0, 'Total down Days': 0}),
                srow('May', None, None)]

    def test_shortfall_and_recon(self):
        g = dc.build(payload(self.rows()))['groups']
        s, r = g['shortfall'], g['recon']
        self.assertEqual(s['state'], 'ok')
        self.assertEqual([(x['machine'], x['side'], x['sum'], x['total'], x['jurisdiction']) for x in s['machines']],
                         [('BCM-777', 'div', 68, 59, 'UBL Sr.DEN/E')])
        self.assertEqual([x['name'] for x in s['noType']], ['May'])
        self.assertEqual(s['monthRows'], ['May'])
        self.assertEqual((r['rows'], r['machines'], r['matched']), (6, 6, 3))
        self.assertEqual(r['unmatched'], ['XTR', 'RBMV 015', 'May'])
        self.assertEqual(r['inMessages'], 2)
        self.assertEqual(r['byJur'], [['UBL Sr.DEN/C', 1], ['UBL Sr.DEN/E', 1]])
        self.assertEqual(r['notInMessages'], [['BCM-501', 'deputed — OUTSIDE']])

    def test_coverage_note(self):
        rows = [srow('CSM 901', 'CSM', 'UBL', **{'Div down days': 0})]
        self.assertTrue(dc.build(payload(rows))['groups']['shortfall']['coverage'].startswith('Covers tamping machines only'))
        rows = [srow('BCM 777', 'BCM', 'UBL', **{'Div down days': 0})]
        self.assertTrue(dc.build(payload(rows))['groups']['shortfall']['coverage'].startswith('Covers non-tamping machines only'))

    def test_invalid_period_date(self):
        g = dc.build(payload(self.rows(), period='Period: 01/04/2026 to 31/11/2026'))['groups']
        self.assertEqual(g['shortfall']['invalidDates'], ['31/11/2026'])
        self.assertEqual(dc.invalid_dates('29.02.2028 and 29.02.2027'), ['29.02.2027'])

    def test_three_states(self):
        """'not_built' and 'error' are never shown as "nothing to check"."""
        p = payload(self.rows())
        del p['networkMap']
        p['infraMap'] = None
        p['rawSources'] = {}
        out = dc.build(p)
        self.assertEqual(out['groups']['map']['state'], 'not_built')
        self.assertEqual(out['groups']['infra']['state'], 'not_built')
        self.assertEqual(out['groups']['shortfall']['state'], 'not_built')
        self.assertIsNone(out['counts']['map'])
        p2 = payload(self.rows())
        p2['networkMap'] = {'unmatched': [None]}         # a broken entry fails only its own group
        out2 = dc.build(p2)
        self.assertEqual(out2['groups']['map']['state'], 'error')
        self.assertEqual(out2['groups']['shortfall']['state'], 'ok')
        self.assertIsNone(out2['counts']['map'])

    def test_map_and_infra_lists(self):
        p = payload(self.rows())
        p['networkMap']['unmatched'] = [{'machine': 'DUO 8001', 'type': 'DUO', 'div': 'UBL', 'stabledAt': 'XYZ', 'reason': 'station_not_found'}]
        p['infraMap']['unmappedStations'] = [{'station': 'ABCD', 'division': 'UBL', 'srdenRaw': 'Sr.DEN/East', 'hasSiding': True, 'sidingStatus': 'available'}]
        p['infraMap']['sheetIssues'] = [{'division': 'SBC', 'srden': 'S', 'section': 'X', 'text': 'see remarks'}]
        g = dc.build(p)['groups']
        self.assertEqual(g['map']['unplaced'][0]['machine'], 'DUO 8001')
        self.assertIn('RDPS survey', g['map']['unplaced'][0]['reasonText'])
        self.assertEqual(g['infra']['unmapped'][0]['station'], 'ABCD')
        self.assertEqual(g['infra']['sheetIssues'][0]['text'], 'see remarks')

    def test_sheet_lines_kept_with_their_groups(self):
        out = dc.build(payload(self.rows()), ['progress line'], ['shortfall line'])
        self.assertEqual(out['groups']['progress']['sheetLines'], ['progress line'])
        self.assertEqual(out['groups']['shortfall']['sheetLines'], ['shortfall line'])


class TestProgressNotes(unittest.TestCase):
    """dqMachineNotes: the % cell against Actual / Target, and the month
    entries against the cumulative Actual, within the rounding of the figures."""

    def m(self, **kw):
        base = {'machine': 'CSM-901', 'type': 'CSM', 'unit': 'Km', 'actualToDate': 50.0, 'targetToDate': 100.0,
                'pct': 0.5, 'apr': 20.0, 'may': 30.0}
        base.update(kw)
        return base

    def test_agreeing_row_has_no_notes(self):
        self.assertEqual(dc.machine_notes(self.m()), [])
        self.assertEqual(dc.machine_notes(self.m(apr=20.04, may=29.98)), [])      # rounding of the cells

    def test_pct_and_sum_notes(self):
        notes = dc.machine_notes(self.m(pct=0.55, may=33.5))
        self.assertEqual([n['kind'] for n in notes], ['pct', 'sum'])
        self.assertEqual(notes[1]['monthSum'], 53.5)

    def test_secondary_line(self):
        notes = dc.machine_notes(self.m(secondary={'unit': 'T/O', 'actualToDate': 0, 'targetToDate': 9.5, 'pct': 0.1,
                                                   'apr': 20, 'may': 0}))
        self.assertEqual([(n['kind'], n['line']) for n in notes], [('pct', 'secondary'), ('sum', 'secondary')])

    def test_whole_number_cells_allow_half_a_unit_each(self):
        notes = dc.machine_notes(self.m(actualToDate=0, targetToDate=0, pct=None, apr=1, may=0))
        self.assertEqual(notes, [])            # 1 against 0 is within 2 x 0.5 + 0.5
        notes = dc.machine_notes(self.m(actualToDate=0, targetToDate=0, pct=None, apr=2, may=0))
        self.assertEqual([n['kind'] for n in notes], ['sum'])

    def test_group_lists_jurisdiction(self):
        p = payload([], machines=[self.m(pct=0.9)], placements={'CSM-901': {'kind': 'Sr.DEN', 'key': 'UBL Sr.DEN/C'}})
        g = dc.build(p)['groups']['progress']
        self.assertEqual([(x['machine'], x['kind'], x['jurisdiction']) for x in g['machines']],
                         [('CSM-901', 'pct', 'UBL Sr.DEN/C')])
        self.assertIn('does not agree', g['machines'][0]['text'])

    def test_decimal_places_as_the_website_counts_them(self):
        self.assertEqual(dc._decs(8.0), 0)
        self.assertEqual(dc._decs(0.25), 2)
        self.assertEqual(dc._decs(0.00001), 5)      # Python writes 1e-05, JavaScript 0.00001
        self.assertEqual(dc._decs(1e-7), 6)


class TestFormatting(unittest.TestCase):
    def test_indian_grouping(self):
        self.assertEqual(dc.fmt_num(1234567.5), '12,34,567.5')
        self.assertEqual(dc.fmt_num(5678), '5,678')
        self.assertEqual(dc.fmt_num(None), '—')


class TestSourceStatus(unittest.TestCase):
    """Sheet sync page: only the update times this refresh already read; a
    table not read is marked as such, never fetched separately."""

    def test_rows(self):
        out = dc.source_status({'daily_positions': '2026-12-19T04:00:00+00:00'},
                               {'source': 'saved', 'rowCount': 12345, 'builtAt': '2026-12-18T04:50:00+00:00'},
                               '2026-12-19T04:45:00+00:00')
        rows = {r['table']: r for r in out['tables']}
        self.assertTrue(rows['daily_positions']['read'])
        self.assertEqual(rows['daily_positions']['everyDays'], 1)
        self.assertFalse(rows['hq_summary']['read'])
        # every script pushes daily (19-Dec log), except the RDPS stations, sent only after a change
        self.assertEqual({r['table'] for r in out['tables'] if r['everyDays'] != 1}, {'rdps_stations'})
        self.assertIsNone(rows['rdps_stations']['everyDays'])
        self.assertEqual(out['survey'], {'source': 'saved', 'rowCount': 12345, 'savedAt': '2026-12-18T04:50:00+00:00'})
        self.assertEqual(out['builtAt'], '2026-12-19T04:45:00+00:00')

    def test_no_survey(self):
        self.assertIsNone(dc.source_status({}, None, 'x')['survey'])

    def test_failed_and_not_used_are_not_shown_as_fine(self):
        out = dc.source_status({'daily_positions': 't1'}, None, 'x', {'exception_reports': 'SupabaseFetchError', 'depot_locations': 'no rows'})
        st = {r['table']: (r['state'], r['why']) for r in out['tables']}
        self.assertEqual(st['daily_positions'], ('read', None))
        self.assertEqual(st['exception_reports'], ('failed', 'SupabaseFetchError'))
        self.assertEqual(st['depot_locations'], ('failed', 'no rows'))
        self.assertEqual(st['hq_summary'], ('not_used', None))
        self.assertEqual(st['unit_cost'], ('not_read', None))


if __name__ == '__main__':
    unittest.main()


class TestAggregateHooks(unittest.TestCase):
    """aggregate.py records each table's update time from the fetches it
    already makes, and attaches the checks without ever stopping the refresh."""

    def setUp(self):
        import aggregate
        self.ag = aggregate
        aggregate.reset_payload_cache()

    def tearDown(self):
        self.ag.reset_payload_cache()

    def test_cached_payload_records_time_once(self):
        calls = []

        class Mod:
            TABLE = 'cumulative_progress'

            @staticmethod
            def fetch_payload():
                calls.append(1)
                return {'x': 1}, '2026-12-19T03:00:00+00:00'
        self.ag._cached_payload(Mod)
        self.ag._cached_payload(Mod)
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.ag._SOURCE_TIMES, {'cumulative_progress': '2026-12-19T03:00:00+00:00'})
        self.ag.reset_payload_cache()
        self.assertEqual(self.ag._SOURCE_TIMES, {})

    def test_failed_fetch_recorded(self):
        class Mod:
            TABLE = 'shortfall_reasons'

            @staticmethod
            def fetch_payload():
                raise TimeoutError('read timed out')
        with self.assertRaises(TimeoutError):
            self.ag._cached_payload(Mod)
        self.assertEqual(self.ag._SOURCE_FAILED, {'shortfall_reasons': 'TimeoutError'})

    def test_exceptions_latest_time(self):
        from unittest.mock import patch
        rows = [({'a': 1}, '2026-12-17T03:00:00+00:00'), ({'a': 2}, '2026-12-19T03:00:00+00:00'), ({'a': 3}, None)]
        with patch.object(self.ag.exception_reports, 'fetch_all', return_value=rows), \
                patch.object(self.ag.exception_reports, 'extract_exceptions', return_value={'ok': 1}):
            self.assertEqual(self.ag.extract_exceptions(), {'ok': 1})
        self.assertEqual(self.ag._SOURCE_TIMES['exception_reports'], '2026-12-19T03:00:00+00:00')

    def test_attach(self):
        self.ag._note_source_time('daily_positions', '2026-12-19T04:00:00+00:00')
        p = payload([srow('BCM 777', 'BCM', 'UBL', **{'Bad weather': 68, 'Div down days': 59})])
        p['sheetChecks'] = {'asOf': '19-Dec-2026', 'progress': [], 'shortfall': []}
        sc = self.ag._attach_data_checks(p, [], [])
        self.assertEqual(sc['version'], 2)
        self.assertEqual(sc['groups']['shortfall']['machines'][0]['machine'], 'BCM-777')
        self.assertIn('builtAt', sc['sources'])
        self.assertTrue(any(r['table'] == 'daily_positions' and r['read'] for r in sc['sources']['tables']))
        self.assertNotIn('buildError', sc)

    def test_attach_failure_is_recorded(self):
        from unittest.mock import patch
        p = {'sheetChecks': {'asOf': 'x', 'progress': [], 'shortfall': []}}
        with patch.object(self.ag.data_checks, 'build', side_effect=RuntimeError('boom')):
            sc = self.ag._attach_data_checks(p, [], [])
        self.assertEqual(sc['buildError'], 'RuntimeError: boom')
        self.assertNotIn('groups', sc)
        self.assertIn('sources', sc)
