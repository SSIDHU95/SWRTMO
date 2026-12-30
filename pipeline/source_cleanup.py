"""Removes old copies from the live-sync source tables (added 20-Dec-2026).

Why: every Apps Script sync adds a NEW row (one full copy of its sheet) to
its own table on every run and never deletes the old ones. The pipeline
only ever reads the newest copy (fetch_latest_payload) -- or, for the
Exception Sheet, the copies of recent days -- so the old copies only grew
the database (about 6 MB a day), heading for the free plan's 500 MB limit.

What it does, run at the end of the push step (push_to_supabase.py), i.e.
only after the day's payload has been saved successfully:
  - for each table in TABLES, find the newest copy (by updated_at, the same
    order fetch_latest_payload uses) and NEVER remove it, however old;
  - keep every copy from the last KEEP_DAYS days as well (a recovery
    window agreed with the user on 20-Dec-2026: 7 days -- the Google
    Sheets themselves keep the full history);
  - remove the rest in small batches (BATCH rows per request) so no single
    request comes near the database's statement time limit;
  - stop for the day once TIME_BUDGET_SECONDS is used up (the rest is
    picked up on the next run).

Never touched: rdps_points (survey points, a row table, not copies),
dashboard_payload / dashboard_parts / map_layers_cache (already kept at
their newest copy by push_to_supabase.py), and any table not listed below.
The Google Sheets themselves are never touched -- this code has no access
to them; it only removes stored copies in Supabase.

Safety:
  - DRY_RUN = True: only counts and logs what WOULD be removed. Switched to
    False only after the user has reviewed a dry-run log.
  - a table whose newest copy cannot be read is skipped;
  - any error is logged as a warning and the step carries on -- cleanup
    never fails the refresh;
  - the log shows table names and counts only (the log is public).
"""
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.request

import supabase_client

DRY_RUN = False          # removal on since 20-Dec-2026 (True = report only, nothing deleted).
KEEP_DAYS = 7           # copies from the last 7 days are kept (plus the newest, always)
BATCH = 20              # rows removed per request
TIME_BUDGET_SECONDS = 240

TABLES = [
    "daily_positions", "daily_progress_srden", "monthly_machine",
    "cumulative_progress", "cumulative_failure", "shortfall_reasons",
    "double_shift_roster", "ioh_poh_planning", "swr_machine_details",
    "unit_cost", "action_plan_53", "indent_position", "sidings_rest_house",
    "tenders_contracts", "hq_summary", "depot_locations", "exception_reports",
    # added 30-Dec-2026
    "camping_coaches", "camping_inspections", "machine_history", "block_planning",
]


def log(*a):
    print(*a, file=sys.stderr)


def _headers(key, extra=None):
    h = supabase_client.auth_headers(key)
    if extra:
        h.update(extra)
    return h


def _get_json(url, key, extra=None, timeout=30):
    req = urllib.request.Request(url, method="GET", headers=_headers(key, extra))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read() or b"[]"), resp.headers


def cutoff_iso(now=None, keep_days=KEEP_DAYS):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return (now - datetime.timedelta(days=keep_days)).strftime('%Y-%m-%dT%H:%M:%SZ')


def _newest(base, key, table):
    rows, _ = _get_json(f"{base}/rest/v1/{table}?select=id,updated_at"
                        f"&order=updated_at.desc.nullslast,id.desc&limit=1", key)
    return rows[0] if rows else None


def _old_filter(cutoff, keep_id):
    return f"updated_at=lt.{cutoff}&id=neq.{keep_id}"


def _count_old(base, key, table, cutoff, keep_id):
    _, headers = _get_json(f"{base}/rest/v1/{table}?select=id&{_old_filter(cutoff, keep_id)}&limit=1",
                           key, {"Prefer": "count=exact"})
    rng = headers.get("Content-Range") or ""
    total = rng.rsplit('/', 1)[-1] if '/' in rng else ''
    return int(total) if total.isdigit() else None


def _old_ids(base, key, table, cutoff, keep_id, n):
    rows, _ = _get_json(f"{base}/rest/v1/{table}?select=id&{_old_filter(cutoff, keep_id)}"
                        f"&order=id.asc&limit={int(n)}", key)
    return [r["id"] for r in rows]


def _delete_ids(base, key, table, ids, cutoff, keep_id, timeout=60):
    # The age filter is repeated on the DELETE itself, so a row can only be
    # removed if it is still older than the cutoff; the newest copy's id is
    # dropped from the list here as well (it is never in it, by the query
    # that produced `ids`).
    ids = [int(i) for i in ids if int(i) != int(keep_id)]
    if not ids:
        return None
    in_list = ",".join(str(i) for i in ids)
    url = f"{base}/rest/v1/{table}?id=in.({in_list})&updated_at=lt.{cutoff}"
    req = urllib.request.Request(url, method="DELETE",
                                 headers=_headers(key, {"Prefer": "return=minimal"}))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status


def _err_text(e):
    if isinstance(e, urllib.error.HTTPError):
        try:
            body = e.read().decode(errors="replace")[:200]
        except Exception:  # noqa: BLE001
            body = ""
        return f"HTTP {e.code} {body}".strip()
    return str(e)


def run(dry_run=None, now=None, tables=None, clock=time.monotonic):
    """-> {table: {'old': n_older_than_cutoff, 'removed': n, 'note': str}}"""
    dry_run = DRY_RUN if dry_run is None else dry_run
    base = (os.environ.get("SUPABASE_URL") or "").rstrip('/')
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not base or not key:
        log("Source cleanup skipped: SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY not set.")
        return {}
    cutoff = cutoff_iso(now)
    started = clock()
    out = {}
    for table in (tables or TABLES):
        res = out[table] = dict(old=None, removed=0, note='')
        try:
            newest = _newest(base, key, table)
            if not newest:
                res['note'] = 'empty, skipped'
                continue
            keep_id = newest["id"]
            res['old'] = _count_old(base, key, table, cutoff, keep_id)
            if dry_run or not res['old']:
                continue
            while clock() - started < TIME_BUDGET_SECONDS:
                ids = _old_ids(base, key, table, cutoff, keep_id, BATCH)
                if not ids:
                    break
                _delete_ids(base, key, table, ids, cutoff, keep_id)
                res['removed'] += len(ids)
            else:
                res['note'] = 'time limit reached, rest next run'
        except Exception as e:  # noqa: BLE001 - cleanup must never fail the refresh
            res['note'] = 'skipped: ' + _err_text(e)
        if clock() - started >= TIME_BUDGET_SECONDS and not res['note']:
            res['note'] = 'time limit reached, rest next run'
    _log_summary(out, dry_run, cutoff)
    return out


def _log_summary(out, dry_run, cutoff):
    head = ("Source cleanup (DRY RUN - nothing removed): copies older than "
            if dry_run else "Source cleanup: removed copies older than ")
    log(head + f"{KEEP_DAYS} days (before {cutoff[:10]}); the newest copy of each table is always kept.")
    for t, r in out.items():
        old = '?' if r['old'] is None else r['old']
        if dry_run:
            line = f"  {t}: {old} old copy(ies) would be removed"
        else:
            line = f"  {t}: {r['removed']} of {old} old copy(ies) removed"
        log(line + (f" ({r['note']})" if r['note'] else ""))
    if dry_run:
        total = sum(r['old'] or 0 for r in out.values())
        log(f"  Total that would be removed: {total}. Nothing was deleted (DRY_RUN = True).")


def run_safely():
    try:
        return run()
    except Exception as e:  # noqa: BLE001
        log(f"Warning: source cleanup did not run ({e}). The refresh itself is not affected.")
        return {}
