"""Tests for source_cleanup.py (added 20-Dec-2026): removing source-table
copies older than 7 days, always keeping each table's newest copy.

Background: every Apps Script sync adds one full copy of its sheet per run
and never deletes old ones; the pipeline reads only the newest copy (the
Exception Sheet only recent days), so the database grew ~6 MB a day toward
the free plan's 500 MB limit. Agreed with the user: keep 7 days (the Google Sheets keep the
full history), newest always kept, dry run first, never fail the refresh.

No network: urllib.request.urlopen is replaced by a small in-memory stand-in
for the REST interface that understands exactly the filters this module
sends (select / updated_at=lt / id=neq / id=in / order / limit, count=exact,
DELETE), so the real request-building and delete loop are exercised.
Invented tables and timestamps only.

Run from the pipeline directory:
    python3 -m unittest tests.test_source_cleanup -v
"""
import datetime
import io
import json
import os
import sys
import unittest
import urllib.error
import urllib.parse
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import source_cleanup as sc

NOW = datetime.datetime(2026, 12, 20, 12, 0, tzinfo=datetime.timezone.utc)


def _ts(days_ago, hour=0):
    return (NOW - datetime.timedelta(days=days_ago, hours=hour)).strftime('%Y-%m-%dT%H:%M:%S+00:00')


class FakeRest:
    """In-memory tables {name: [{'id':, 'updated_at':}, ...]}."""

    def __init__(self, tables, fail=None):
        self.tables = {k: [dict(r) for r in v] for k, v in tables.items()}
        self.fail = fail or {}      # {(method, table): HTTP code}
        self.calls = []

    def _match(self, row, q):
        for k, v in q.items():
            if k in ('select', 'order', 'limit'):
                continue
            op, _, val = v.partition('.')
            if k == 'updated_at' and op == 'lt':
                if row['updated_at'] is None or row['updated_at'][:19] >= val.rstrip('Z')[:19]:
                    return False
            elif k == 'id' and op == 'neq':
                if row['id'] == int(val):
                    return False
            elif k == 'id' and op == 'in':
                if row['id'] not in {int(x) for x in val.strip('()').split(',')}:
                    return False
            else:
                raise AssertionError('unexpected filter ' + k + '=' + v)
        return True

    def urlopen(self, req, timeout=None):
        u = urllib.parse.urlparse(req.full_url)
        table = u.path.rsplit('/', 1)[-1]
        q = dict(urllib.parse.parse_qsl(u.query))
        assert len(q) == len(urllib.parse.parse_qsl(u.query)), 'repeated filter key'
        method = req.get_method()
        self.calls.append((method, table, q))
        if (method, table) in self.fail:
            raise urllib.error.HTTPError(req.full_url, self.fail[(method, table)], 'err', {},
                                         io.BytesIO(b'{"message":"permission denied"}'))
        rows = self.tables.get(table, [])
        hit = [r for r in rows if self._match(r, q)]
        resp = MagicMock()
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = False
        resp.status = 200
        if method == 'DELETE':
            self.tables[table] = [r for r in rows if r not in hit]
            resp.read.return_value = b''
            resp.headers = {}
            return resp
        order = q.get('order', '')
        if order.startswith('updated_at.desc'):
            hit.sort(key=lambda r: (r['updated_at'] or '', r['id']), reverse=True)
        elif order.startswith('id.asc'):
            hit.sort(key=lambda r: r['id'])
        total = len(hit)
        hit = hit[:int(q.get('limit', 10 ** 9))]
        resp.read.return_value = json.dumps([{'id': r['id'], 'updated_at': r['updated_at']} for r in hit]).encode()
        resp.headers = {'Content-Range': f"0-{max(len(hit) - 1, 0)}/{total}"}
        return resp


def _table(ages):
    return [{'id': i + 1, 'updated_at': _ts(a) if a is not None else None} for i, a in enumerate(ages)]


class _Base(unittest.TestCase):
    def setUp(self):
        p = patch.dict(os.environ, {'SUPABASE_URL': 'https://x.supabase.co',
                                    'SUPABASE_SERVICE_ROLE_KEY': 'test-key'})
        p.start()
        self.addCleanup(p.stop)

    def run_with(self, fake, **kw):
        with patch('urllib.request.urlopen', fake.urlopen), patch.object(sc, 'log'):
            return sc.run(now=NOW, **kw)


class DryRun(_Base):
    """First release: counts only, nothing deleted."""

    def test_counts_and_deletes_nothing(self):
        fake = FakeRest({'t1': _table([60, 45, 31, 6, 2, 0])})
        out = self.run_with(fake, dry_run=True, tables=['t1'])
        self.assertEqual(out['t1']['old'], 3)
        self.assertEqual(len(fake.tables['t1']), 6)
        self.assertFalse(any(m == 'DELETE' for m, _, _ in fake.calls))

    def test_module_default_is_removal_on(self):
        """Removal was switched on (DRY_RUN = False) on 20-Dec-2026 after the dry run was
        reviewed; this test had still expected the first release's report-only setting."""
        self.assertFalse(sc.DRY_RUN)
        self.assertEqual(sc.KEEP_DAYS, 7)


class Removal(_Base):

    def test_keeps_last_week_and_newest(self):
        fake = FakeRest({'t1': _table([60, 45, 8, 6, 3, 0])})
        out = self.run_with(fake, dry_run=False, tables=['t1'])
        self.assertEqual(out['t1']['removed'], 3)
        self.assertEqual([r['id'] for r in fake.tables['t1']], [4, 5, 6])

    def test_newest_kept_even_if_older_than_a_week(self):
        """A sheet whose sync stopped (e.g. HQ summary) keeps its newest copy."""
        fake = FakeRest({'t1': _table([30, 20, 9])})
        self.run_with(fake, dry_run=False, tables=['t1'])
        self.assertEqual([r['id'] for r in fake.tables['t1']], [3])

    def test_newest_by_updated_at_not_by_id(self):
        """The pipeline reads the newest by updated_at; that row is protected."""
        rows = [{'id': 1, 'updated_at': _ts(10)}, {'id': 2, 'updated_at': _ts(20)}]
        fake = FakeRest({'t1': rows})
        self.run_with(fake, dry_run=False, tables=['t1'])
        self.assertEqual([r['id'] for r in fake.tables['t1']], [1])

    def test_small_batches(self):
        fake = FakeRest({'t1': _table([100 - i for i in range(50)] + [0])})
        out = self.run_with(fake, dry_run=False, tables=['t1'])
        self.assertEqual(out['t1']['removed'], 50)
        deletes = [q for m, _, q in fake.calls if m == 'DELETE']
        self.assertEqual(len(deletes), 3)
        for q in deletes:
            self.assertLessEqual(len(q['id'].strip('in.()').split(',')), sc.BATCH)
            self.assertIn('updated_at', q)     # age filter repeated on the delete itself
            self.assertNotIn(str(51), q['id'])

    def test_rows_without_time_never_removed(self):
        fake = FakeRest({'t1': _table([None, 60, 0])})
        self.run_with(fake, dry_run=False, tables=['t1'])
        self.assertEqual([r['id'] for r in fake.tables['t1']], [1, 3])

    def test_empty_table_skipped(self):
        fake = FakeRest({'t1': []})
        out = self.run_with(fake, dry_run=False, tables=['t1'])
        self.assertEqual(out['t1']['note'], 'empty, skipped')

    def test_time_limit_stops_and_resumes_next_run(self):
        ticks = iter([0, 0, 0, 1000, 1000, 1000, 1000])
        fake = FakeRest({'t1': _table([100 - i for i in range(50)] + [0])})
        with patch('urllib.request.urlopen', fake.urlopen), patch.object(sc, 'log'):
            out = sc.run(dry_run=False, now=NOW, tables=['t1'], clock=lambda: next(ticks, 1000))
        self.assertLess(out['t1']['removed'], 50)
        self.assertIn('time limit', out['t1']['note'])
        self.assertEqual(len(fake.tables['t1']), 51 - out['t1']['removed'])


class NeverFails(_Base):

    def test_refused_delete_is_a_warning_and_other_tables_continue(self):
        fake = FakeRest({'t1': _table([60, 0]), 't2': _table([60, 0])}, fail={('DELETE', 't1'): 403})
        out = self.run_with(fake, dry_run=False, tables=['t1', 't2'])
        self.assertIn('HTTP 403', out['t1']['note'])
        self.assertEqual(len(fake.tables['t1']), 2)
        self.assertEqual(out['t2']['removed'], 1)

    def test_unreadable_table_skipped(self):
        fake = FakeRest({'t1': _table([60, 0])}, fail={('GET', 't1'): 500})
        out = self.run_with(fake, dry_run=False, tables=['t1'])
        self.assertTrue(out['t1']['note'].startswith('skipped'))
        self.assertEqual(len(fake.tables['t1']), 2)

    def test_no_credentials_does_nothing(self):
        with patch.dict(os.environ, {'SUPABASE_URL': '', 'SUPABASE_SERVICE_ROLE_KEY': ''}), \
                patch.object(sc, 'log'):
            self.assertEqual(sc.run(dry_run=False, now=NOW), {})

    def test_run_safely_swallows_errors(self):
        with patch.object(sc, 'run', side_effect=RuntimeError('boom')), patch.object(sc, 'log'):
            self.assertEqual(sc.run_safely(), {})


class TableList(unittest.TestCase):
    """Only the agreed source tables; never the survey points or the tables
    push_to_supabase.py already keeps at one copy."""

    def test_list(self):
        self.assertEqual(len(sc.TABLES), 17)
        self.assertEqual(len(set(sc.TABLES)), 17)
        for t in ('rdps_points', 'dashboard_payload', 'dashboard_parts', 'map_layers_cache',
                  'admin_users', 'user_permissions', 'login_log'):
            self.assertNotIn(t, sc.TABLES)
        self.assertIn('exception_reports', sc.TABLES)

    def test_every_listed_table_is_a_source_the_pipeline_reads(self):
        import glob, re
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        names = set()
        for f in glob.glob(os.path.join(here, 'sources', '*.py')):
            m = re.search(r'^TABLE = "([a-z0-9_]+)"', open(f, encoding='utf-8').read(), re.M)
            if m:
                names.add(m.group(1))
        self.assertTrue(set(sc.TABLES) <= names, set(sc.TABLES) - names)


class Cutoff(unittest.TestCase):
    def test_cutoff(self):
        self.assertEqual(sc.cutoff_iso(NOW), '2026-12-13T12:00:00Z')


if __name__ == '__main__':
    unittest.main()


class ExceptionSheetReadsLastMonth(unittest.TestCase):
    """exception_reports.fetch_all now asks only for the last 7 days' copies
    (the website uses only the latest day), falling back to the newest copy
    if none is that recent."""

    def test_since_passed(self):
        from sources import exception_reports as er
        with patch.object(er.supabase_client, 'fetch_all_payloads', return_value=[({'a': 1}, 't')]) as f:
            self.assertEqual(er.fetch_all(), [({'a': 1}, 't')])
        self.assertTrue(f.call_args.kwargs['since'].endswith('Z'))

    def test_fallback_to_newest(self):
        from sources import exception_reports as er
        with patch.object(er.supabase_client, 'fetch_all_payloads', return_value=[]), \
                patch.object(er.supabase_client, 'fetch_latest_payload', return_value=({'b': 2}, 'u')):
            self.assertEqual(er.fetch_all(), [({'b': 2}, 'u')])
        with patch.object(er.supabase_client, 'fetch_all_payloads', return_value=[]), \
                patch.object(er.supabase_client, 'fetch_latest_payload', return_value=None):
            self.assertEqual(er.fetch_all(), [])

    def test_client_adds_filter(self):
        import supabase_client
        seen = {}
        def fake(req, timeout=None):
            seen['url'] = req.full_url
            r = MagicMock(); r.__enter__.return_value = r; r.__exit__.return_value = False
            r.read.return_value = b'[]'; r.headers = {}
            return r
        with patch.dict(os.environ, {'SUPABASE_URL': 'https://x.supabase.co', 'SUPABASE_SERVICE_ROLE_KEY': 'k'}), \
                patch('urllib.request.urlopen', fake):
            supabase_client.fetch_all_payloads('exception_reports', since='2026-11-20T12:00:00Z')
        self.assertIn('updated_at=gte.2026-11-20T12:00:00Z', seen['url'])
