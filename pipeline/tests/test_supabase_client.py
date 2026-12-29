"""
Tests for supabase_client.py's gzip handling, added 27-Nov-2026 while
diagnosing why Supabase egress (outgoing data) had gone well over the
free plan's 5 GB/month limit.

Root cause confirmed directly against the live project: none of this
module's three fetch functions ever asked for a compressed response
(`Accept-Encoding: gzip`), and Python's urllib -- unlike a browser or
`curl --compressed` -- never does this on its own. The same rdps_points
page came back as 172,511 bytes plain vs. 10,189 bytes gzip-compressed
(about 17x), and that table alone was being re-fetched in full up to
twice a day.

These tests mock urllib.request.urlopen entirely (no real network calls)
and check that (a) every outgoing request now asks for gzip, and (b) a
gzip-compressed response is transparently decompressed back into the
same rows a plain response would have produced -- the two code paths
must be indistinguishable to every calling source adapter.
"""
import gzip
import json
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import supabase_client as sc


def _resp(body_bytes, gzipped=False):
    """A fake context-manager response, like what urlopen(...) as resp
    gives. `headers.get(...)` mimics http.client.HTTPMessage's API."""
    m = MagicMock()
    m.__enter__.return_value = m
    m.__exit__.return_value = False
    sent = gzip.compress(body_bytes) if gzipped else body_bytes
    m.read.return_value = sent
    m.headers = MagicMock()
    m.headers.get.side_effect = lambda k, default="": (
        "gzip" if gzipped and k == "Content-Encoding" else default
    )
    return m


class _EnvBase(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(os.environ, {
            "SUPABASE_URL": "https://x.supabase.co",
            "SUPABASE_ANON_KEY": "test-anon-key",
        })
        patcher.start()
        self.addCleanup(patcher.stop)


class TestFetchLatestPayloadGzip(_EnvBase):
    def test_request_asks_for_gzip(self):
        captured = {}

        def fake_urlopen(req, timeout=30):
            captured["headers"] = dict(req.headers)
            body = json.dumps([{"payload": {"a": 1}, "updated_at": "t"}]).encode()
            return _resp(body, gzipped=False)

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            payload, updated_at = sc.fetch_latest_payload("some_table")
        # urllib title-cases header keys it's given (Accept-encoding), so
        # compare case-insensitively rather than assuming exact casing.
        headers_lower = {k.lower(): v for k, v in captured["headers"].items()}
        self.assertEqual(headers_lower.get("accept-encoding"), "gzip")
        self.assertEqual(payload, {"a": 1})

    def test_gzip_compressed_response_decodes_to_same_result_as_plain(self):
        rows = [{"payload": {"x": [1, 2, 3]}, "updated_at": "2026-11-27T00:00:00Z"}]
        body = json.dumps(rows).encode()

        with patch("urllib.request.urlopen", return_value=_resp(body, gzipped=False)):
            plain_result = sc.fetch_latest_payload("some_table")
        with patch("urllib.request.urlopen", return_value=_resp(body, gzipped=True)):
            gzip_result = sc.fetch_latest_payload("some_table")

        self.assertEqual(plain_result, gzip_result)
        self.assertEqual(gzip_result, ({"x": [1, 2, 3]}, "2026-11-27T00:00:00Z"))


class TestFetchAllPayloadsGzip(_EnvBase):
    def test_gzip_compressed_response_decodes_correctly(self):
        rows = [
            {"payload": {"n": 1}, "updated_at": "2026-11-25T00:00:00Z"},
            {"payload": {"n": 2}, "updated_at": "2026-11-26T00:00:00Z"},
        ]
        body = json.dumps(rows).encode()
        with patch("urllib.request.urlopen", return_value=_resp(body, gzipped=True)):
            result = sc.fetch_all_payloads("some_table")
        self.assertEqual(result, [
            ({"n": 1}, "2026-11-25T00:00:00Z"),
            ({"n": 2}, "2026-11-26T00:00:00Z"),
        ])


class TestFetchRowsGzip(_EnvBase):
    def test_paginated_gzip_responses_concatenate_correctly(self):
        """fetch_rows() pages through a table; this confirms gzip
        decoding works correctly across multiple pages, not just a
        single-page response, and that pagination still stops at the
        real end of the table (a short final page) exactly as before."""
        page1 = [{"id": i} for i in range(1000)]
        page2 = [{"id": i} for i in range(1000, 1500)]

        responses = [
            _resp(json.dumps(page1).encode(), gzipped=True),
            _resp(json.dumps(page2).encode(), gzipped=True),
        ]

        def fake_urlopen(req, timeout=30):
            return responses.pop(0)

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            rows = sc.fetch_rows("rdps_points", select="id", page_size=1000)

        self.assertEqual(len(rows), 1500)
        self.assertEqual(rows[0]["id"], 0)
        self.assertEqual(rows[-1]["id"], 1499)

    def test_every_page_request_asks_for_gzip(self):
        captured_headers = []

        def fake_urlopen(req, timeout=30):
            captured_headers.append({k.lower(): v for k, v in dict(req.headers).items()})
            return _resp(json.dumps([]).encode(), gzipped=False)

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            sc.fetch_rows("rdps_points", select="id")

        self.assertTrue(captured_headers)
        for h in captured_headers:
            self.assertEqual(h.get("accept-encoding"), "gzip")


class TestMaybeGunzipHelper(_EnvBase):
    def test_plain_body_passed_through_unchanged(self):
        resp = _resp(b'{"a":1}', gzipped=False)
        self.assertEqual(sc._maybe_gunzip(resp, b'{"a":1}'), b'{"a":1}')

    def test_gzip_body_is_decompressed(self):
        raw = b'{"a":1}'
        resp = _resp(raw, gzipped=True)
        compressed = gzip.compress(raw)
        self.assertEqual(sc._maybe_gunzip(resp, compressed), raw)


class TestReadKeyF03(unittest.TestCase):
    """Audit finding F03 (5-Dec-2026): the anon key is public (it sits in
    index.html), so the raw source tables are being closed to it. The
    pipeline must therefore read with the service_role key when it is
    available, and only fall back to the anon key before the revoke."""

    def test_service_key_preferred(self):
        with patch.dict(os.environ, {"SUPABASE_SERVICE_ROLE_KEY": "svc", "SUPABASE_ANON_KEY": "anon"}):
            self.assertEqual(sc._read_key(), "svc")

    def test_anon_fallback(self):
        with patch.dict(os.environ, {"SUPABASE_ANON_KEY": "anon"}, clear=True):
            self.assertEqual(sc._read_key(), "anon")

    def test_neither_set_raises(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(sc.SupabaseFetchError):
                sc._read_key()

    def test_request_sends_service_key(self):
        captured = {}
        def fake_urlopen(req, timeout=None):
            captured["apikey"] = req.get_header("Apikey")
            captured["auth"] = req.get_header("Authorization")
            return _resp(json.dumps([{"payload": {"a": 1}, "updated_at": "t"}]).encode())
        with patch.dict(os.environ, {"SUPABASE_URL": "https://x.supabase.co",
                                     "SUPABASE_SERVICE_ROLE_KEY": "svc", "SUPABASE_ANON_KEY": "anon"}):
            with patch.object(sc.urllib.request, "urlopen", side_effect=fake_urlopen):
                sc.fetch_latest_payload("some_table")
        self.assertEqual(captured["apikey"], "svc")
        self.assertEqual(captured["auth"], "Bearer svc")


class BothKindsOfKey(unittest.TestCase):
    """Supabase is replacing service_role / anon keys. A new key sent as a Bearer
    token is refused, so it must go in the apikey header only."""

    def test_old_key_is_sent_as_before(self):
        self.assertEqual(sc.auth_headers("eyJ.old.key"), {"apikey": "eyJ.old.key", "Authorization": "Bearer eyJ.old.key"})

    def test_new_key_goes_in_one_header_everywhere(self):
        import push_to_supabase
        import source_cleanup
        for h in (sc.auth_headers("sb_secret_x"), push_to_supabase._headers("sb_secret_x", {"Prefer": "a"}), source_cleanup._headers("sb_secret_x")):
            self.assertEqual(h["apikey"], "sb_secret_x")
            self.assertNotIn("Authorization", h)


if __name__ == "__main__":
    unittest.main()


class TestFetchRowsPageRetry(_EnvBase):
    """Added 19-Dec-2026. On the 18-Dec-2026 daily run one rdps_points page
    took longer than the old 30-second limit ("The read operation timed
    out"), so the whole fetch failed and the Network Map was dropped from
    the payload. A temporary failure on one page is now retried after a
    short wait; a permanent error still fails at once."""

    def setUp(self):
        super().setUp()
        self.waits = []
        patcher = patch.object(sc, "_sleep", side_effect=lambda s: self.waits.append(s))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _pages(self, *items):
        seq = list(items)

        def fake_urlopen(req, timeout=30):
            self.timeouts.append(timeout)
            item = seq.pop(0)
            if isinstance(item, BaseException):
                raise item
            return _resp(json.dumps(item).encode(), gzipped=True)
        self.timeouts = []
        return fake_urlopen

    def test_read_timeout_on_one_page_is_retried_and_all_rows_returned(self):
        page1 = [{"id": i} for i in range(1000)]
        page2 = [{"id": i} for i in range(1000, 1200)]
        fake = self._pages(page1, TimeoutError("The read operation timed out"), page2)
        with patch("urllib.request.urlopen", side_effect=fake):
            rows = sc.fetch_rows("rdps_points", select="id", limit=500000)
        self.assertEqual(len(rows), 1200)
        self.assertEqual(rows[-1]["id"], 1199)
        self.assertEqual(self.waits, [sc.RETRY_WAITS_SECONDS[0]])

    def test_each_page_gets_the_longer_timeout(self):
        fake = self._pages([{"id": 1}])
        with patch("urllib.request.urlopen", side_effect=fake):
            sc.fetch_rows("rdps_points", select="id")
        self.assertEqual(self.timeouts, [sc.PAGE_TIMEOUT_SECONDS])
        self.assertGreaterEqual(sc.PAGE_TIMEOUT_SECONDS, 60)

    def test_server_busy_503_is_retried(self):
        err = sc.urllib.error.HTTPError("u", 503, "busy", {}, None)
        err.read = lambda: b"busy"
        fake = self._pages(err, [{"id": 1}])
        with patch("urllib.request.urlopen", side_effect=fake):
            rows = sc.fetch_rows("rdps_points", select="id")
        self.assertEqual(rows, [{"id": 1}])

    def test_gives_up_after_the_last_attempt_with_a_clear_error(self):
        fake = self._pages(*[TimeoutError("The read operation timed out")] * sc.PAGE_ATTEMPTS)
        with patch("urllib.request.urlopen", side_effect=fake):
            with self.assertRaises(sc.SupabaseFetchError) as cm:
                sc.fetch_rows("rdps_points", select="id")
        self.assertIn("after 3 attempts", str(cm.exception))
        self.assertEqual(len(self.waits), sc.PAGE_ATTEMPTS - 1)

    def test_permanent_error_is_not_retried(self):
        err = sc.urllib.error.HTTPError("u", 401, "no", {}, None)
        err.read = lambda: b"bad key"
        fake = self._pages(err)
        with patch("urllib.request.urlopen", side_effect=fake):
            with self.assertRaises(sc.SupabaseFetchError):
                sc.fetch_rows("rdps_points", select="id")
        self.assertEqual(self.waits, [])

    def test_416_is_still_a_clean_end_of_table(self):
        page1 = [{"id": i} for i in range(1000)]
        err = sc.urllib.error.HTTPError("u", 416, "range", {}, None)
        err.read = lambda: b""
        fake = self._pages(page1, err)
        with patch("urllib.request.urlopen", side_effect=fake):
            rows = sc.fetch_rows("rdps_points", select="id", limit=500000)
        self.assertEqual(len(rows), 1000)
        self.assertEqual(self.waits, [])


class TestFetchRowsTimeBudget(_EnvBase):
    """Added 19-Dec-2026, with the page retry. Retries must never stretch
    one fetch past the caller's time budget: the daily workflow stops at
    15 minutes, and a run stopped there pushes nothing at all, which is
    worse than leaving one section out for the day."""

    def setUp(self):
        super().setUp()
        self.now = [0.0]
        p1 = patch.object(sc, "_monotonic", side_effect=lambda: self.now[0])
        p2 = patch.object(sc, "_sleep", side_effect=lambda s: self.now.__setitem__(0, self.now[0] + s))
        p1.start(); p2.start()
        self.addCleanup(p1.stop); self.addCleanup(p2.stop)

    def test_stops_before_the_next_page_once_the_budget_is_used(self):
        calls = []

        def slow_full_page(req, timeout=30):
            calls.append(1)
            self.now[0] += 50  # each page takes 50 s on this bad day
            return _resp(json.dumps([{"id": 1}] * 1000).encode())
        with patch("urllib.request.urlopen", side_effect=slow_full_page):
            with self.assertRaises(sc.SupabaseFetchError) as cm:
                sc.fetch_rows("rdps_points", select="id", limit=500000, time_budget_seconds=240)
        self.assertIn("time limit", str(cm.exception))
        self.assertEqual(len(calls), 5)          # 0,50,..,200 s started; 250 s > 240 s stops
        self.assertLessEqual(self.now[0], 240 + sc.PAGE_TIMEOUT_SECONDS)

    def test_no_retry_is_started_past_the_budget(self):
        def times_out(req, timeout=30):
            self.now[0] += timeout
            raise TimeoutError("The read operation timed out")
        with patch("urllib.request.urlopen", side_effect=times_out):
            with self.assertRaises(sc.SupabaseFetchError) as cm:
                sc.fetch_rows("rdps_points", select="id", time_budget_seconds=100)
        # attempt 1 ends at 60 s; the 5 s wait still fits (65 s), so attempt
        # 2 runs and ends at 125 s; the next wait would end past 100 s, so
        # no third attempt is started.
        self.assertIn("time limit", str(cm.exception))
        self.assertEqual(self.now[0], 125)

    def test_without_a_budget_behaviour_is_unchanged(self):
        pages = [[{"id": i} for i in range(1000)], [{"id": 1000}]]

        def fake(req, timeout=30):
            self.now[0] += 500
            return _resp(json.dumps(pages.pop(0)).encode())
        with patch("urllib.request.urlopen", side_effect=fake):
            rows = sc.fetch_rows("rdps_points", select="id", limit=500000)
        self.assertEqual(len(rows), 1001)

    def test_rdps_fetch_uses_a_budget_that_keeps_the_workflow_inside_15_minutes(self):
        from sources import rdps_points
        # Two full fetches (map, then infra map) each at most budget + one page.
        worst = 2 * (rdps_points.RDPS_FETCH_BUDGET_SECONDS + sc.PAGE_TIMEOUT_SECONDS)
        self.assertLessEqual(worst, 11 * 60)
        seen = {}
        # 19-Dec-2026: the rows come from fetch_rows_by_id(), the station rows
        # (for the database's own order) from fetch_rows(); both get the budget.
        one = [{"id": 1, "division": "MYS", "route": "R", "km": 0, "station_code": "ABC"}]
        with patch.object(sc, "fetch_rows_by_id", side_effect=lambda *a, **k: seen.update(by_id=k) or one), \
             patch.object(sc, "fetch_rows", side_effect=lambda *a, **k: seen.update(sorted=k) or
                          [{"id": 1, "division": "MYS", "route": "R"}]):
            rdps_points.fetch_rows()
        self.assertEqual(seen["by_id"].get("time_budget_seconds"), rdps_points.RDPS_FETCH_BUDGET_SECONDS)
        self.assertEqual(seen["sorted"].get("time_budget_seconds"), rdps_points.RDPS_FETCH_BUDGET_SECONDS)



class _FakeRest:
    """A tiny stand-in for PostgREST over an in-memory table, for the
    query shapes fetch_rows_by_id() sends: select, id=gt./id=lte. filters,
    order=id.asc|desc, limit, and `Prefer: count=exact` (Content-Range).
    `cap` is the server's own row cap (Supabase: 1000)."""

    def __init__(self, rows, cap=1000, fail_once_after=None, count_override=None):
        import threading
        self.rows = sorted(rows, key=lambda r: r["id"])
        self.cap = cap
        self.requests = []
        self.fail_once_after = fail_once_after
        self.count_override = count_override
        self.lock = threading.Lock()

    def __call__(self, req, timeout=30):
        from urllib.parse import urlsplit, parse_qsl
        url = req.full_url
        q = parse_qsl(urlsplit(url).query)
        with self.lock:
            self.requests.append(url)
            if self.fail_once_after is not None and ("id", f"gt.{self.fail_once_after}") in q:
                self.fail_once_after = None
                raise TimeoutError("The read operation timed out")
        rows = self.rows
        for k, v in q:
            if k == "id" and v.startswith("gt."):
                rows = [r for r in rows if r["id"] > int(v[3:])]
            elif k == "id" and v.startswith("lte."):
                rows = [r for r in rows if r["id"] <= int(v[4:])]
        order = dict(q).get("order", "id.asc")
        if order == "id.desc":
            rows = list(reversed(rows))
        limit = min(int(dict(q).get("limit", self.cap)), self.cap)
        out = rows[:limit]
        resp = _resp(json.dumps(out).encode(), gzipped=True)
        total = self.count_override if self.count_override is not None else len(self.rows)
        prefer = req.get_header("Prefer") or ""

        def hget(k, default=""):
            if k == "Content-Encoding":
                return "gzip"
            if k == "Content-Range" and "count=exact" in prefer:
                return f"0-{max(len(out) - 1, 0)}/{total}"
            return default
        resp.headers.get.side_effect = hget
        return resp


class TestFetchRowsById(_EnvBase):
    """Added 19-Dec-2026. The daily refresh of 19-Dec-2026 left the map out:
    the rdps_points download "stopped at row 360000" at its 4-minute limit,
    because fetch_rows() makes the database sort the whole table again for
    every 1000-row page. fetch_rows_by_id() asks for the next rows after
    the last id instead (primary-key index, no sort), in parallel parts,
    and checks the total against the server's own row count."""

    def setUp(self):
        super().setUp()
        p = patch.object(sc, "_sleep", side_effect=lambda s: None)
        p.start(); self.addCleanup(p.stop)

    def _rows(self, ids):
        return [{"id": i, "v": i * 2} for i in ids]

    def test_all_rows_in_id_order_with_parallel_parts(self):
        fake = _FakeRest(self._rows(range(1, 4501)))
        with patch("urllib.request.urlopen", side_effect=fake):
            rows = sc.fetch_rows_by_id("rdps_points", select="id,v", workers=4)
        self.assertEqual([r["id"] for r in rows], list(range(1, 4501)))
        pages = [u for u in fake.requests if "id=gt." in u]
        self.assertTrue(all("order=id.asc" in u and "limit=1000" in u for u in pages))
        self.assertTrue(all("Range" not in u for u in pages))

    def test_sparse_ids_and_gaps(self):
        ids = list(range(1, 300)) + list(range(50000, 50700)) + [99999]
        fake = _FakeRest(self._rows(ids))
        with patch("urllib.request.urlopen", side_effect=fake):
            rows = sc.fetch_rows_by_id("rdps_points", select="id,v")
        self.assertEqual([r["id"] for r in rows], ids)

    def test_server_cap_below_page_size_never_cuts_a_part_short(self):
        fake = _FakeRest(self._rows(range(1, 2001)), cap=300)
        with patch("urllib.request.urlopen", side_effect=fake):
            rows = sc.fetch_rows_by_id("rdps_points", select="id,v", workers=2)
        self.assertEqual(len(rows), 2000)

    def test_count_mismatch_raises_instead_of_returning_a_short_table(self):
        fake = _FakeRest(self._rows(range(1, 1001)), count_override=1200)
        with patch("urllib.request.urlopen", side_effect=fake):
            with self.assertRaises(sc.SupabaseFetchError) as cm:
                sc.fetch_rows_by_id("rdps_points", select="id,v")
        self.assertIn("1200", str(cm.exception))

    def test_empty_table(self):
        fake = _FakeRest([])
        with patch("urllib.request.urlopen", side_effect=fake):
            self.assertEqual(sc.fetch_rows_by_id("rdps_points", select="id,v"), [])

    def test_a_timed_out_page_is_retried(self):
        fake = _FakeRest(self._rows(range(1, 2501)), fail_once_after=1000)
        with patch("urllib.request.urlopen", side_effect=fake):
            rows = sc.fetch_rows_by_id("rdps_points", select="id,v", workers=1)
        self.assertEqual(len(rows), 2500)

    def test_filters_are_passed_on(self):
        fake = _FakeRest(self._rows(range(1, 11)))
        with patch("urllib.request.urlopen", side_effect=fake):
            sc.fetch_rows_by_id("rdps_points", select="id,v", params="&division=eq.MYS")
        self.assertTrue(all("division=eq.MYS" in u for u in fake.requests))

    def test_select_must_include_id(self):
        with self.assertRaises(ValueError):
            sc.fetch_rows_by_id("rdps_points", select="v")

    def test_time_budget_stops_the_fetch(self):
        now = [0.0]

        class Slow(_FakeRest):
            def __call__(self, req, timeout=30):
                now[0] += 50
                return super().__call__(req, timeout)
        with patch.object(sc, "_monotonic", side_effect=lambda: now[0]):
            with patch("urllib.request.urlopen", side_effect=Slow(self._rows(range(1, 20001)))):
                with self.assertRaises(sc.SupabaseFetchError) as cm:
                    sc.fetch_rows_by_id("rdps_points", select="id,v", workers=1, time_budget_seconds=240)
        self.assertIn("time limit", str(cm.exception))
