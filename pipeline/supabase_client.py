"""Thin read-only Supabase REST client for the live-sync tables.

Every one of the 16 Apps Script syncs POSTs one new row per run into its own
table, shaped {id, payload (jsonb), updated_at}. We only ever need the
LATEST row per table (no history needed for the merge), so this is the one
function every source adapter calls.

Auth (changed 5-Dec-2026, audit finding F03): reads now use the
service_role key (SUPABASE_SERVICE_ROLE_KEY, already a GitHub Actions
secret for the push step) so that the anon key -- which is public, being
inside index.html -- no longer needs any read access to the raw source
tables. If SUPABASE_SERVICE_ROLE_KEY is not set, reads fall back to
SUPABASE_ANON_KEY, so this file works both before and after the anon
grants are revoked (the upload order then doesn't matter). This module
still only ever READS (GET); the only write, to dashboard_payload, stays
in push_to_supabase.py.

Env vars:
  SUPABASE_URL
  SUPABASE_SERVICE_ROLE_KEY   (preferred)
  SUPABASE_ANON_KEY           (fallback only)
"""
import gzip
import http.client
import os
import socket
import sys
import time
import urllib.request
import urllib.error
import json


def _maybe_gunzip(resp, body):
    """Supabase/PostgREST will gzip a response body when the client asks
    for it via Accept-Encoding -- but Python's urllib, unlike a browser or
    `curl --compressed`, never asks for this automatically and never
    decompresses it either, so every GET in this module was silently
    pulling the full, uncompressed JSON over the wire on every call.

    Found 27-Nov-2026 while diagnosing why Supabase egress (outgoing
    data) had gone well over the free plan's 5 GB/month limit: confirmed
    directly against the live project that the exact same rdps_points
    page (~430,000-row table, fetched up to twice a day by fetch_rows())
    came back as 172,511 bytes plain vs. 10,189 bytes gzip-compressed --
    about a 17x difference. Every fetch function below now sends
    `Accept-Encoding: gzip` and this helper transparently decompresses
    the response if the server actually honoured it (PostgREST always
    does for a JSON body of any real size, but this stays a no-op rather
    than an error if a tiny response ever comes back uncompressed)."""
    if resp.headers.get("Content-Encoding", "").lower() == "gzip":
        return gzip.decompress(body)
    return body


class SupabaseFetchError(RuntimeError):
    pass


def _base_url():
    url = os.environ.get("SUPABASE_URL")
    if not url:
        raise SupabaseFetchError("SUPABASE_URL is not set")
    return url.rstrip("/")


def _read_key():
    """Key used for every read: service_role if available (F03), else anon."""
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_ANON_KEY")
    if not key:
        raise SupabaseFetchError("Neither SUPABASE_SERVICE_ROLE_KEY nor SUPABASE_ANON_KEY is set")
    return key


def auth_headers(key):
    """Headers for either kind of key. The new Supabase keys (sb_secret_...,
    sb_publishable_...) are not tokens and go in `apikey` only; the older
    service_role / anon keys go in both headers, as before."""
    h = {"apikey": key}
    if not key.startswith("sb_"):
        h["Authorization"] = f"Bearer {key}"
    return h


def fetch_latest_payload(table, required=True):
    """Fetches the single most-recently-updated row's `payload` column from
    `table`. Returns None if the table is empty and required=False; raises
    SupabaseFetchError if empty and required=True, or on any HTTP/network
    error - a source adapter should let this propagate rather than catch it
    silently, since a missing source should fail the whole run loudly (same
    philosophy as run_pipeline.py's one_file(required=True) for local files).
    """
    url = (
        f"{_base_url()}/rest/v1/{table}"
        f"?select=payload,updated_at&order=updated_at.desc&limit=1"
    )
    req = urllib.request.Request(
        url,
        headers={
            **auth_headers(_read_key()),
            "Accept-Encoding": "gzip",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = _maybe_gunzip(resp, resp.read())
    except urllib.error.HTTPError as e:
        raise SupabaseFetchError(
            f"Fetching '{table}' failed: HTTP {e.code} -- {e.read().decode(errors='replace')}"
        ) from e
    except urllib.error.URLError as e:
        raise SupabaseFetchError(f"Fetching '{table}' failed: {e}") from e

    rows = json.loads(body)
    if not rows:
        if required:
            raise SupabaseFetchError(f"Table '{table}' has no rows yet")
        return None
    return rows[0]["payload"], rows[0]["updated_at"]


def fetch_all_payloads(table, limit=2000, since=None):
    """Fetches every row's (payload, updated_at) from `table`, oldest first.

    Most of the 16 tables only ever need fetch_latest_payload() above - one
    new row overwrites the previous day's meaning entirely. A few sources
    are different: the live sync pushes one NEW snapshot per day without
    deleting the earlier ones (e.g. exception_sync.gs's one-tab-per-day
    payload, or daily_progress_sync.gs's per-day shortfall log), so the
    table is itself the accumulating history that run_pipeline.py used to
    get by reading one local file per day. Those adapters call this instead
    and fold the rows into whatever day-keyed shape the aggregation step
    expects. Returns [] if the table is empty (never raises on empty - an
    accumulating source legitimately starts empty on day one).
    """
    # `since` (added 20-Dec-2026): an ISO timestamp; only rows updated at or
    # after it are fetched (see exception_reports.fetch_all).
    since_param = f"&updated_at=gte.{since}" if since else ""
    url = (
        f"{_base_url()}/rest/v1/{table}"
        f"?select=payload,updated_at{since_param}&order=updated_at.asc&limit={int(limit)}"
    )
    req = urllib.request.Request(
        url,
        headers={
            **auth_headers(_read_key()),
            "Accept-Encoding": "gzip",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = _maybe_gunzip(resp, resp.read())
    except urllib.error.HTTPError as e:
        raise SupabaseFetchError(
            f"Fetching all rows of '{table}' failed: HTTP {e.code} -- {e.read().decode(errors='replace')}"
        ) from e
    except urllib.error.URLError as e:
        raise SupabaseFetchError(f"Fetching all rows of '{table}' failed: {e}") from e

    rows = json.loads(body)
    return [(row["payload"], row["updated_at"]) for row in rows]


# ---------------------------------------------------------------------
# Page retry (added 19-Dec-2026). fetch_rows() reads rdps_points in ~430
# pages of 1,000 rows. On the 18-Dec-2026 run one page took longer than
# the old 30-second limit ("The read operation timed out"), the whole
# fetch failed, and the Network Map was dropped from that day's payload
# (the website then showed its built-in fallback copy instead). A slow
# page is now given 60 seconds and, if it still fails for a temporary
# reason (timeout, dropped connection, HTTP 408/429/5xx), is tried again
# after a short wait, up to PAGE_ATTEMPTS times in all. A permanent error
# (e.g. HTTP 401/404) still fails at once, exactly as before.
# ---------------------------------------------------------------------
#
# A caller can also give fetch_rows() an overall time budget
# (time_budget_seconds). Once it is used up, no further page or retry is
# started and SupabaseFetchError is raised, so the caller's existing
# "leave this section out today" path runs while the daily refresh still
# finishes well inside the workflow's own 15-minute limit. Without a
# budget, retries could otherwise stretch a bad day past that limit, and
# then nothing at all would be pushed.
PAGE_TIMEOUT_SECONDS = 60
PAGE_ATTEMPTS = 3
RETRY_WAITS_SECONDS = (5, 15)
RETRYABLE_HTTP_CODES = (408, 429, 500, 502, 503, 504)
_sleep = time.sleep        # replaced in tests
_monotonic = time.monotonic  # replaced in tests


def _out_of_time(deadline, extra=0):
    return deadline is not None and _monotonic() + extra > deadline


def _fetch_page_with_retry(req, table, offset, page_size, deadline=None, label=None):
    """-> the page's (decompressed) body bytes, or None on HTTP 416 (end
    of table). Raises SupabaseFetchError once retries are used up, when a
    retry would overrun `deadline`, or at once for a non-temporary
    error."""
    rows_label = label or f"rows {offset}-{offset + page_size - 1} of '{table}'"
    for attempt in range(1, PAGE_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(req, timeout=PAGE_TIMEOUT_SECONDS) as resp:
                return _maybe_gunzip(resp, resp.read())
        except urllib.error.HTTPError as e:
            if e.code == 416:
                return None
            detail = f"HTTP {e.code} -- {e.read().decode(errors='replace')}"
            if e.code not in RETRYABLE_HTTP_CODES or attempt == PAGE_ATTEMPTS:
                raise SupabaseFetchError(f"Fetching {rows_label} failed: {detail}") from e
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError,
                http.client.HTTPException) as e:
            detail = str(getattr(e, 'reason', None) or e)
            if attempt == PAGE_ATTEMPTS:
                raise SupabaseFetchError(
                    f"Fetching {rows_label} failed after {PAGE_ATTEMPTS} attempts: {detail}") from e
        wait = RETRY_WAITS_SECONDS[min(attempt - 1, len(RETRY_WAITS_SECONDS) - 1)]
        if _out_of_time(deadline, wait):
            raise SupabaseFetchError(
                f"Fetching {rows_label} failed and the time limit for this fetch is used up: {detail}")
        log(f"Retrying {rows_label} in {wait} s (attempt {attempt + 1} of {PAGE_ATTEMPTS}) "
            f"after: {detail}")
        _sleep(wait)
    return None  # not reached


def fetch_rows(table, select="*", params="", limit=20000, page_size=1000, order=None,
               time_budget_seconds=None):
    """Fetches raw rows from a table that does NOT follow the standard
    {id, payload jsonb, updated_at} shape - so far, only rdps_points (one
    real row per survey point: division, route, km, distance_m, lat, lon,
    station_code, station_name, review_notes - pushed by rdps_sync.gs,
    which is run by hand per-division rather than on the daily trigger
    every other sync uses). `params` is any extra raw querystring
    (already URL-encoded) to append, e.g. "&division=eq.MYS". Returns []
    if the table is empty - never raises on empty, since this is static
    survey data with no "day one" accumulation expectation the way
    fetch_all_payloads' sources have.

    Fixed 14-Nov-2026: Supabase's PostgREST caps every single response at
    1000 rows (its own server-side max-rows setting) NO MATTER what
    `?limit=` asks for - confirmed directly against the live project (a
    plain `?limit=20000` request and an explicit `Range: 0-1999` request
    both silently came back with exactly 1000 rows, `Content-Range:
    0-999/*`). rdps_points alone holds ~430,000 rows across the three
    divisions, so the un-paginated version of this function was silently
    reading only the first 1000 of them every single run - in practice,
    whichever single route happened to be inserted first - which is why
    the Network Map was only ever placing a small handful of machines
    ("station_not_found" for the rest) no matter how fresh the daily sync
    data was. Now pages through with the PostgREST `Range`/`Range-Unit`
    headers (0-999, 1000-1999, ...) until a page comes back with fewer
    than `page_size` rows (the real end of the table), accumulating every
    page. `limit` is kept as an overall safety cap (stops paging once this
    many rows have been collected, even if more remain) rather than a
    per-request value now.

    Fixed 26-Nov-2026: found while building the new Infra Map feature
    (pipeline/sources/infra_map.py) -- two back-to-back unfiltered fetches
    of this same ~430,000-row table came back with a DIFFERENT division
    split each time (221,326/162,063/47,000 vs. 184,442/195,879/50,068 -
    same total, different per-division counts), and a set of station
    codes confirmed present in the live data (KNP, MGD, GPB, SBH, BJP,
    JRKT, SVNR, GIN, all Hubballi division) were silently MISSING from one
    of the two fetches' results entirely. Root cause: offset/Range-based
    pagination against a query with no `order=` clause has no guarantee
    from Postgres that row order stays stable between separate requests
    (no explicit sort = whatever order the query planner's scan happens
    to produce, which can and does shift) - so paging through ~430 pages
    this way can silently skip or duplicate rows at page boundaries,
    differently on every call. This was already a live, if less visible,
    risk for the Network Map tab's own build_stations_from_rdps() (it
    keeps whichever occurrence of a station code happens to be read
    first, so an unstable fetch order could already have been silently
    varying which single survey reading won for a station from one
    pipeline run to the next). `order`, when given (now always passed by
    rdps_points.fetch_rows() as "division,route,km" - the natural sort
    this data already implicitly assumes elsewhere, e.g. in route/track
    reconstruction), makes every page's boundary deterministic, so the
    full result is identical and complete regardless of how many pages
    it takes or when it's fetched."""
    page_size = min(int(page_size), 1000)  # the server-side cap itself
    order_param = f"&order={order}" if order else ""
    base_url = f"{_base_url()}/rest/v1/{table}?select={select}{params}{order_param}"
    rows = []
    offset = 0
    deadline = (_monotonic() + time_budget_seconds) if time_budget_seconds else None
    while True:
        if _out_of_time(deadline):
            raise SupabaseFetchError(
                f"Fetching rows of '{table}' stopped at row {offset}: the {time_budget_seconds} s "
                f"time limit for this fetch is used up.")
        req = urllib.request.Request(
            base_url,
            headers={
                **auth_headers(_read_key()),
                "Range-Unit": "items",
                "Range": f"{offset}-{offset + page_size - 1}",
                "Accept-Encoding": "gzip",
            },
        )
        body = _fetch_page_with_retry(req, table, offset, page_size, deadline)
        if body is None:
            # A 416 means the table has fewer rows than `offset` - i.e. we
            # already read every row on the previous page - a clean
            # end-of-table, not an error.
            break
        page = json.loads(body)
        rows.extend(page)
        if len(page) < page_size or len(rows) >= limit:
            break
        offset += page_size
    return rows[:limit]



def _get_json_page(url, table, label, deadline):
    """One GET with the same retry/time-limit rules as every other page.
    -> parsed JSON list ([] on HTTP 416)."""
    req = urllib.request.Request(url, headers={
        **auth_headers(_read_key()), "Accept-Encoding": "gzip"})
    body = _fetch_page_with_retry(req, table, 0, 0, deadline, label=label)
    return json.loads(body) if body else []


def _exact_count(table, params, deadline):
    """Row count for `table` (with the same filters), from PostgREST's
    `Prefer: count=exact` Content-Range header; None if the server does
    not report one."""
    url = f"{_base_url()}/rest/v1/{table}?select=id{params}&limit=1"
    req = urllib.request.Request(url, headers={
        **auth_headers(_read_key()),
        "Accept-Encoding": "gzip", "Prefer": "count=exact"})
    for attempt in range(1, PAGE_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(req, timeout=PAGE_TIMEOUT_SECONDS) as resp:
                cr = resp.headers.get("Content-Range") or ""
                resp.read()
            total = cr.rsplit("/", 1)[-1] if "/" in cr else ""
            return int(total) if total.isdigit() else None
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError,
                http.client.HTTPException) as e:
            code = getattr(e, "code", None)
            if (code is not None and code not in RETRYABLE_HTTP_CODES) or attempt == PAGE_ATTEMPTS:
                raise SupabaseFetchError(f"Counting rows of '{table}' failed: {e}") from e
            wait = RETRY_WAITS_SECONDS[min(attempt - 1, len(RETRY_WAITS_SECONDS) - 1)]
            if _out_of_time(deadline, wait):
                raise SupabaseFetchError(f"Counting rows of '{table}' failed and the time limit is used up: {e}")
            _sleep(wait)


def fetch_rows_by_id(table, select="*", params="", page_size=1000, workers=4,
                     time_budget_seconds=None):
    """All rows of `table` (optionally filtered by `params`, e.g.
    "&division=eq.MYS"), returned in `id` order.

    Added 19-Dec-2026 for rdps_points (~430,000 rows). fetch_rows() above
    pages with `Range` offsets and an `order=` on several columns, so for
    every one of its ~431 pages the database sorts the whole table again
    and then skips to the requested offset -- each page costs about as
    much as reading the full table, and the later pages cost the most.
    The full download had grown to about 4 minutes and was stopping at
    the 4-minute limit (daily refresh of 19-Dec-2026: "stopped at row
    360000"). Here every request instead asks for the next rows after the
    last `id` already received (`id=gt.<last>&order=id&limit=<page_size>`),
    which the table's primary-key index answers directly, with no sort and
    no skipping. The id range is split into `workers` contiguous parts
    fetched side by side, each part page by page.

    Each part keeps asking until the server returns an empty page, so a
    server row cap smaller than `page_size` can never cut a part short.
    The total is then checked against the server's own row count
    (`Prefer: count=exact`); a mismatch raises SupabaseFetchError rather
    than returning an incomplete table. Same per-page retry and overall
    time limit as fetch_rows(). `select` must include `id`."""
    if select != "*" and "id" not in [c.strip() for c in select.split(",")]:
        raise ValueError("fetch_rows_by_id needs `id` in `select`")
    deadline = (_monotonic() + time_budget_seconds) if time_budget_seconds else None
    base = f"{_base_url()}/rest/v1/{table}"

    def bound(desc):
        url = f"{base}?select=id{params}&order=id.{'desc' if desc else 'asc'}&limit=1"
        rows = _get_json_page(url, table, f"the {'last' if desc else 'first'} id of '{table}'", deadline)
        return rows[0]["id"] if rows else None

    lo, hi = bound(False), bound(True)
    if lo is None or hi is None:
        return []
    expected = _exact_count(table, params, deadline)
    n_parts = max(1, min(int(workers), hi - lo + 1))
    step = -(-(hi - lo + 1) // n_parts)
    parts = [(lo + i * step, min(hi, lo + (i + 1) * step - 1)) for i in range(n_parts) if lo + i * step <= hi]

    def fetch_part(first, last_id):
        out, after = [], first - 1
        while True:
            if _out_of_time(deadline):
                raise SupabaseFetchError(
                    f"Fetching rows of '{table}' (ids {first}-{last_id}) stopped after id {after}: "
                    f"the {time_budget_seconds} s time limit for this fetch is used up.")
            url = (f"{base}?select={select}{params}&id=gt.{after}&id=lte.{last_id}"
                   f"&order=id.asc&limit={page_size}")
            page = _get_json_page(url, table, f"rows of '{table}' after id {after}", deadline)
            if not page:
                return out
            out.extend(page)
            after = page[-1]["id"]
            if after >= last_id:
                return out

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=len(parts)) as ex:
        results = list(ex.map(lambda p: fetch_part(*p), parts))
    rows = [r for part in results for r in part]
    ids = [r["id"] for r in rows]
    if any(b <= a for a, b in zip(ids, ids[1:])):
        raise SupabaseFetchError(f"Fetching rows of '{table}': ids came back out of order or repeated.")
    if expected is not None and len(rows) != expected:
        raise SupabaseFetchError(
            f"Fetching rows of '{table}': received {len(rows)} rows but the table has {expected}.")
    return rows

def log(*a):
    print(*a, file=sys.stderr)
