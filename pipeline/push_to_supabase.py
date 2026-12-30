"""
Pushes a built dashboard_payload.json to the `dashboard_payload` Supabase
table that the live SAMARTH website (GitHub Pages `index.html`, Supabase-
auth-gated) reads from (`select * order by updated_at desc limit 1`).

This is the only place in the pipeline that WRITES with the service_role
key. (Since 5-Dec-2026, audit F03, the read-only adapters in sources/*.py
also read with that key via supabase_client.py, so the public anon key no
longer needs access to the raw tables -- but they only ever send GETs.)
Since the same date (F04) it also writes the per-tab parts table
`dashboard_parts` -- see push_parts() at the bottom. This
mirrors the hand-rolled `curl` push pattern used throughout this project's
history (see docs/supabase-live-deployment-notes.md) -- same endpoint,
same request shape (`{"payload": <dashboard_payload.json>}`), same table
-- just in Python instead of a one-off shell command, so it can run
unattended inside GitHub Actions (see .github/workflows/daily-refresh.yml,
handed to the user to add to the SWRTMO repo herself).

Why this has to be a separate script, run by GitHub Actions rather than by
this development session directly: the developer's own safety system blocks
persisting a service_role key anywhere for later unattended reuse (hard
rule, confirmed repeatedly across this project's history -- see the
"Daily automation" section of supabase-live-deployment-notes.md). Moving
the secret into GitHub's own Secrets vault and letting Actions read it at
run time sidesteps that entirely: this script never has the key typed
into the developer's own context, the developer never sees or handles it, and nothing
about it is persisted inside this chat/session.

Env vars required:
    SUPABASE_URL
    SUPABASE_SERVICE_ROLE_KEY   (NOT the anon key -- the whole point of
                                 this script is writing, which the anon
                                 key's RLS policy does not permit; see
                                 supabase-live-deployment-notes.md's GRANT
                                 statements)

Usage:
    python3 push_to_supabase.py <path-to-dashboard_payload.json>

---
Added 26-Nov-2026: this table was never trimmed -- every daily run just
added a new row and never removed the old one (see project-status.md
section 4), and a real GitHub Actions failure confirmed the consequence:
the INSERT itself started hitting a Postgres statement timeout (HTTP 500,
code 57014 "canceling statement due to statement timeout") because the
table had grown too large. The website only ever reads the single newest
row (`order=updated_at.desc limit 1`), so nothing is lost by trimming.

Two things changed:
1. On every successful push, this script now deletes every OTHER row in
   the table right after the insert, so the table settles at exactly 1
   row going forward and this can't recur.
2. If the insert itself times out (the state the table was already in),
   this script self-heals once: it finds the current newest existing row,
   deletes every row EXCEPT that one (shrinking the table while still
   leaving a fallback row in place -- if the retry below also fails, the
   website keeps showing that last-good day's data, exactly as it would
   have before this change), then retries the insert exactly once. It
   never retries more than that -- a second failure is raised loudly
   rather than looped on, so a different underlying problem doesn't get
   silently masked.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

import supabase_client

TABLE = "dashboard_payload"


def log(*a):
    print(*a, file=sys.stderr)


def _headers(service_key, extra=None):
    h = supabase_client.auth_headers(service_key)
    if extra:
        h.update(extra)
    return h


def _insert(base_url, service_key, table, dashboard_payload, timeout=30):
    body = json.dumps({"payload": dashboard_payload}).encode("utf-8")
    # `?select=id,updated_at` on the INSERT trims what `Prefer:
    # return=representation` hands back to just the two fields `push()`
    # actually reads below -- without it, PostgREST echoes the ENTIRE
    # inserted row back, including the full multi-MB `payload` column
    # that was just sent up a moment ago. Found 27-Nov-2026 while
    # diagnosing excess Supabase egress: this table's `dashboard_payload`
    # is 4-5 MB, so every push was silently uploading it AND downloading
    # it again right back, doubling this step's egress for no reason.
    url = f"{base_url.rstrip('/')}/rest/v1/{table}?select=id,updated_at"
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers=_headers(service_key, {
            "Content-Type": "application/json",
            # Ask PostgREST to hand back the inserted row (id/updated_at)
            # so this script can confirm and log what landed, same as the
            # project's prior hand-run curl pushes always verified with a
            # follow-up GET.
            "Prefer": "return=representation",
        }),
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read()


def _get_newest_id(base_url, service_key, table, timeout=30):
    """The current newest row's id, via the identity PK's own index
    (`order=id.desc`, not `updated_at`, so this stays fast even on a
    table that's already in the bloated state this module exists to fix).
    None if the table is already empty."""
    url = f"{base_url.rstrip('/')}/rest/v1/{table}?select=id&order=id.desc&limit=1"
    req = urllib.request.Request(url, method="GET", headers=_headers(service_key))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        rows = json.loads(resp.read() or b"[]")
    return rows[0]["id"] if rows else None


def _delete_other_rows(base_url, service_key, table, keep_id, timeout=60):
    """Deletes every row in `table` except `keep_id`. `id` is a positive
    identity column, so `id=neq.<keep_id>` alone safely matches every
    other row with no second SELECT needed."""
    url = f"{base_url.rstrip('/')}/rest/v1/{table}?id=neq.{keep_id}"
    req = urllib.request.Request(
        url, method="DELETE", headers=_headers(service_key, {"Prefer": "return=minimal"})
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status


def _is_statement_timeout(http_code, body_text):
    if http_code != 500:
        return False
    try:
        return json.loads(body_text).get("code") == "57014"
    except (ValueError, AttributeError):
        return False


def push(payload_path, table=TABLE):
    base_url = os.environ.get("SUPABASE_URL")
    if not base_url:
        raise RuntimeError("SUPABASE_URL is not set")
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not service_key:
        raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY is not set")

    with open(payload_path) as f:
        dashboard_payload = json.load(f)

    try:
        status, resp_body = _insert(base_url, service_key, table, dashboard_payload)
    except urllib.error.HTTPError as e:
        err_body = e.read().decode(errors="replace")
        if not _is_statement_timeout(e.code, err_body):
            raise RuntimeError(f"Push to '{table}' failed: HTTP {e.code} -- {err_body}") from e
        log(f"INSERT into '{table}' hit a statement timeout (57014) -- the table has "
            f"likely grown too large (never trimmed before this fix -- see "
            f"project-status.md section 4). Trimming old rows (keeping the most "
            f"recent one as a fallback) and retrying the insert once.")
        try:
            keep_id = _get_newest_id(base_url, service_key, table)
            if keep_id is not None:
                _delete_other_rows(base_url, service_key, table, keep_id)
        except (urllib.error.HTTPError, urllib.error.URLError) as de:
            raise RuntimeError(
                f"Push to '{table}' failed (insert timed out, and the recovery "
                f"cleanup also failed: {de}). The live site should still be showing "
                f"its last successful day's data, untouched."
            ) from de
        try:
            status, resp_body = _insert(base_url, service_key, table, dashboard_payload)
        except urllib.error.HTTPError as e2:
            err_body2 = e2.read().decode(errors="replace")
            raise RuntimeError(
                f"Push to '{table}' failed even after trimming old rows: "
                f"HTTP {e2.code} -- {err_body2}. The live site should still be "
                f"showing its last successful day's data, untouched."
            ) from e2
    except urllib.error.URLError as e:
        raise RuntimeError(f"Push to '{table}' failed: {e}") from e

    rows = json.loads(resp_body) if resp_body else []
    row = rows[0] if rows else {}
    new_id = row.get("id")

    # Keep the table at exactly 1 row going forward, now that the new row
    # is safely in -- this is what stops the timeout above from recurring.
    # Best-effort: a failure here doesn't undo the successful push; it
    # just means the table stays a bit larger until the next run trims it.
    if new_id is not None:
        try:
            _delete_other_rows(base_url, service_key, table, new_id)
        except (urllib.error.HTTPError, urllib.error.URLError) as e:
            log(f"Warning: push succeeded, but trimming old '{table}' rows failed: {e}")

    log(f"Pushed to '{table}': HTTP {status}, new row id={new_id}, "
        f"updated_at={row.get('updated_at')}")
    return row


# ---------------------------------------------------------------------------
# Added 5-Dec-2026 (audit finding F04): per-tab parts.
# The same payload is also written, split by tab, to `dashboard_parts`
# (see payload_parts.py). A row-level-security rule on that table gives
# each login only the parts for its ticked tabs. All parts go up in ONE
# bulk upsert (a single statement, so the website never sees a mix of two
# days), then parts that were not produced this run are deleted so no
# stale data lingers.
PARTS_TABLE = "dashboard_parts"


def _upsert_parts(base_url, service_key, rows, timeout=120):
    body = json.dumps(rows).encode("utf-8")
    url = f"{base_url.rstrip('/')}/rest/v1/{PARTS_TABLE}?on_conflict=part"
    req = urllib.request.Request(url, data=body, method="POST", headers=_headers(service_key, {
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status


# Added 25-Dec-2026: the refresh of that day failed because the database cancelled the
# save after its time limit (HTTP 500, code 57014). A busy moment passes, so the same save
# is tried again; if it still does not go through, the parts are saved one by one, each
# small enough to finish in time.
PARTS_WAIT = (10, 30)


def _save_parts(base_url, service_key, rows):
    def tried(batch, waits):
        for i in range(len(waits) + 1):
            try:
                return _upsert_parts(base_url, service_key, batch)
            except urllib.error.HTTPError as e:
                why = f"HTTP {e.code} -- {e.read().decode(errors='replace')}"
                if e.code < 500 and e.code not in (408, 429):
                    raise RuntimeError(f"Push to '{PARTS_TABLE}' failed: {why}") from e
            except (urllib.error.URLError, TimeoutError) as e:
                why = str(e)
            log(f"Saving {len(batch)} part(s) did not go through ({why}).")
            if i < len(waits):
                time.sleep(waits[i])
        return None

    status = tried(rows, PARTS_WAIT)
    if status:
        return status
    log("Saving the parts one by one.")
    for row in rows:
        status = tried([row], PARTS_WAIT)
        if not status:
            raise RuntimeError(f"Push to '{PARTS_TABLE}' failed for part '{row['part']}' after several tries. "
                               f"The website keeps the last saved copy of the parts not listed as saved. Run the refresh again.")
    return status


def _delete_parts_not_in(base_url, service_key, names, timeout=60):
    in_list = ",".join(names)
    url = f"{base_url.rstrip('/')}/rest/v1/{PARTS_TABLE}?part=not.in.({in_list})"
    req = urllib.request.Request(url, method="DELETE", headers=_headers(service_key, {"Prefer": "return=minimal"}))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status


def push_parts(payload_path):
    import datetime
    import payload_parts
    base_url = os.environ.get("SUPABASE_URL")
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not base_url or not service_key:
        raise RuntimeError("SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY is not set")
    with open(payload_path) as f:
        dashboard_payload = json.load(f)
    parts = payload_parts.split_payload(dashboard_payload)
    if not parts:
        raise RuntimeError("Payload produced no parts -- not touching dashboard_parts.")
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    rows = [dict(p, updated_at=now) for p in parts]
    status = _save_parts(base_url, service_key, rows)
    names = [p["part"] for p in parts]
    try:
        _delete_parts_not_in(base_url, service_key, names)
    except (urllib.error.HTTPError, urllib.error.URLError) as e:
        log(f"Warning: parts pushed, but removing old parts failed: {e}")
    log(f"Pushed {len(parts)} part(s) to '{PARTS_TABLE}': HTTP {status} -- " + ", ".join(names))
    return names


# ---------------------------------------------------------------------------
# Added 19-Dec-2026: the saved copy of the map layers (survey stations and
# track lines -- see sources/map_layers_cache.py). aggregate.py writes
# map_layers_cache.json next to the payload only when that day's survey
# download succeeded; it is stored here (one row kept) so a later refresh
# whose download fails can still draw the maps. Never stops this step: the
# payload and parts above are already pushed, and a missing table (before
# map_layers_cache_setup.sql has been run) only means there is no saved
# copy yet. Counts only in the log, which is public.
MAP_LAYERS_TABLE = "map_layers_cache"
MAP_LAYERS_FILE = "map_layers_cache.json"


def push_map_layers_cache(payload_path):
    path = os.path.join(os.path.dirname(os.path.abspath(payload_path)), MAP_LAYERS_FILE)
    if not os.path.exists(path):
        log("Map layers: no new copy to save this run (survey download not used today).")
        return None
    base_url = os.environ.get("SUPABASE_URL")
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not base_url or not service_key:
        log("Warning: map layers not saved (SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY not set).")
        return None
    try:
        with open(path) as f:
            record = json.load(f)
        status, resp_body = _insert(base_url, service_key, MAP_LAYERS_TABLE, record)
        rows = json.loads(resp_body) if resp_body else []
        new_id = (rows[0] if rows else {}).get("id")
        if new_id is not None:
            try:
                _delete_other_rows(base_url, service_key, MAP_LAYERS_TABLE, new_id)
            except (urllib.error.HTTPError, urllib.error.URLError) as e:
                log(f"Warning: map layers saved, but removing the older copy failed: {e}")
        log(f"Map layers saved to '{MAP_LAYERS_TABLE}': HTTP {status}, "
            f"{record.get('stationCount')} station(s), {record.get('rowCount')} survey rows.")
        return new_id
    except urllib.error.HTTPError as e:
        log(f"Warning: map layers not saved to '{MAP_LAYERS_TABLE}' (HTTP {e.code}). If the table "
            f"has not been created yet, run map_layers_cache_setup.sql once; the maps still work, "
            f"there is just no saved copy to fall back on.")
    except Exception as e:
        log(f"Warning: map layers not saved to '{MAP_LAYERS_TABLE}' ({e}).")
    return None


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python3 push_to_supabase.py <path-to-dashboard_payload.json>", file=sys.stderr)
        sys.exit(1)
    push(sys.argv[1])
    push_parts(sys.argv[1])
    push_map_layers_cache(sys.argv[1])
    # Added 20-Dec-2026: remove source-table copies older than 7 days
    # (newest copy always kept). Runs only here, after the payload and parts
    # above were saved; never fails this step. See source_cleanup.py.
    import source_cleanup
    source_cleanup.run_safely()
