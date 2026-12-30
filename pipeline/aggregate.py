"""
SWR Track Machine Dashboard -- live aggregation pipeline.

Supabase-backed replacement for docs/pipeline/run_pipeline.py's run().
Reads all 16 live-synced Supabase tables (via the sources/*.py adapter
package) instead of local Excel/Word files, applies the EXACT SAME
aggregation/rollup/reconciliation logic run_pipeline.py's
build_base_payload()/run() used -- ported verbatim wherever it has no
filesystem dependency -- and writes the same dashboard_payload.json shape
dashboard_template2.html already expects.

One source genuinely has NO live-sync equivalent and is gracefully
degraded here, exactly matching run_pipeline.py's own WARN-and-degrade
pattern for a missing optional local file:

  - Daily Progress shortfall-category log (run_pipeline.py's
    extract_shortfall_records). This is Task #53's confirmed-still-open
    gap -- none of the 16 live tables cover it (daily_positions and
    shortfall_reasons were both individually checked and are different
    datasets -- see their own adapter docstrings). shortfall_records=[]
    here; every shortfall-dependent payload section (shortfall.*,
    srdenBundle, the Reason-for-Shortfall tab) degrades to empty/zero,
    same as run_pipeline.py would if its local Daily Progress folder were
    empty.

  Fleet Health's currentYear section (previously degraded the same way --
  it used to read a Dy.CE/TM office letter with no Supabase table behind
  it) was fixed 26-Nov-2026: it now reads payload.currentYearProgress
  from ioh_poh_planning, a live-synced sheet that was already being
  pulled for the FY27-30 forecast and just hadn't been read for this
  purpose yet (see extract_current_year_progress() in sources/
  ioh_poh_planning.py). cpohPlanning (the CPOH/RYP forward POH-planning
  letter) was fixed the same day too, but differently: that one really is
  a signed PDF letter issued about once a year with no sheet behind it at
  all, so extract_cpoh_ryp_planning() now reads a hand-transcribed static
  copy of the user's actual signed letter from pipeline/data/
  cpoh_ryp_planning.json instead of degrading to None -- see that
  function's own comment for how it gets updated the next time she
  shares a new one.

Of the other 6 live tables with no consumption anywhere in
run_pipeline.py's run() (cumulative_failure, daily_positions, hq_summary,
monthly_machine, rdps_points, shortfall_reasons -- synced "for later use",
see each adapter's own docstring), this rebuild fetches and reshapes 4 of
them (cumulative_failure, daily_positions, monthly_machine,
shortfall_reasons) and attaches them under the payload's own `rawSources`
key for the Live Data Sources tab to read.

**hq_summary is still intentionally NOT fetched here** (as of 01-Nov-2026,
per the user's explicit instruction -- "Remove HQ summary items as of now.
...") -- it is never consumed by anything.

**rdps_points IS fetched again as of 13-Nov-2026**, reversing the
01-Nov-2026 decision to drop it -- but ONLY for the new `networkMap`
payload below (sources/network_map.py), never re-added to `rawSources`
(that would just be the redundant, unused-by-any-tab duplicate exposure
the 01-Nov-2026 change correctly removed). The user explicitly asked for
the live SWR Network Map tab's machine-stabling positions to actually
refresh from Daily Progress on each website refresh, instead of staying
a frozen one-off snapshot baked into the HTML forever (see
docs/supabase-live-deployment-notes.md's 13-Nov-2026 entry for the
full reasoning). `daily_positions` was already being fetched for
`rawSources`; its cached payload is reused here too (see
`_cached_payload`), so this adds exactly one new network round trip per
run (`rdps_points`), not two.

Usage:
    python3 aggregate.py <OutputDir> [--as-of YYYY-MM-DD]

Produces <OutputDir>/dashboard_payload.json. Requires SUPABASE_URL and
SUPABASE_SERVICE_ROLE_KEY in the environment (reads use the service key
since 5-Dec-2026, audit F03; SUPABASE_ANON_KEY still works as a fallback
until the anon read grants are revoked).
"""
import sys, os, re, json, datetime, difflib
from collections import defaultdict, Counter

import pipeline_helpers as ph
import progress_metrics
import data_checks
import supabase_client
from sources import (
    daily_progress_history,
    swr_machine_details, cumulative_progress, daily_positions, double_shift_roster,
    exception_reports, indent_position, ioh_poh_planning, monthly_machine,
    shortfall_reasons, sidings_rest_house, tenders_contracts, unit_cost,
    action_plan_53, cumulative_failure, rdps_points, rdps_stations, new_lines, network_map,
    block_planning, camping_coaches, daily_progress_srden, infra_map, machine_history, assistant_pack, depot_locations, map_layers_cache,
)
# hq_summary is deliberately NOT imported/fetched here - see the module
# docstring above (01-Nov-2026, the user's explicit request; never consumed
# by anything). rdps_points WAS re-added 13-Nov-2026, but only for
# extract_network_map() below -- never for rawSources.

MONTH_ABBR = ph.MONTH_ABBR
# Fixed 13-Nov-2026 per the user: kept in sync with pipeline_helpers.MONTH_NUM's
# own 13-Nov-2026 fix (FY-relative ordinal, Apr=1..Mar=12) -- this local
# redefinition used to shadow ph.MONTH_NUM with the OLD calendar-month-number
# version, which would have sorted Jan/Feb/Mar before Apr in every MONTH_ORDER
# comparison below once shortfall_records carries a non-Apr-Sep month.
MONTH_NUM = ph.MONTH_NUM
ZONE_LETTER = {'CENTRAL': 'C', 'EAST': 'E', 'WEST': 'W', 'NORTH': 'N', 'SOUTH': 'S', 'HQ': 'HQ'}

# Sourced from SWR's own Cumulative Progress workbooks' official
# Tamping/Non-Tamping grand-total banner rows, SUPERSEDED by the
# definitive, user-supplied classification of 28-Sep-2026 -- copied
# verbatim from run_pipeline.py's TAMPING_INFO. Do not revert without the
# user's explicit sign-off again (see run_pipeline.py's own comment for
# the full history).
#
# Fixed 18-Nov-2026 per the user's corrected SWR_Machine_Details_1.xlsx:
# now just an alias for pipeline_helpers.TAMPING_INFO, which is keyed by
# DISPLAY/canonical type code only (the raw FRM/PBR/SQRS/T/WST/PCT
# prefixes are merged into their real type via ph.disp_type() before
# ever reaching this dict -- every .get() against TAMPING_INFO below
# wraps its key in ph.disp_type(...) first). See pipeline_helpers.py's
# own TAMPING_INFO/UNI_MERGE comment for the full story.
TAMPING_INFO = ph.TAMPING_INFO

# RMV/WST "no progress target" fleet additions (user-confirmed 21-Oct-2026)
# -- copied verbatim from run_pipeline.py. Pure/hardcoded, no filesystem
# dependency, so it ports unchanged.
RMV_WST_NO_TARGET_FLEET = [
    dict(machine='RMV-0332', div='MYS'),
    dict(machine='RMV-0305', div='MYS'),
    dict(machine='RMV-0288', div='MYS'),
    dict(machine='RMV-0295', div='MYS'),
    dict(machine='RMV-0296', div='MYS'),
    dict(machine='RMV-0330', div='MYS'),
    dict(machine='RMV-0329', div='MYS'),
    dict(machine='RMV-0314', div='UBL'),
    dict(machine='RMV-0315', div='UBL'),
    dict(machine='RMV-0333', div='SBC'),
    dict(machine='RMV-0304', div='SBC'),
    dict(machine='WST 01', div='SBC', status='Under Commissioning',
         note='Under Commissioning since 22-Feb-2024 (per Exception Sheet) - not yet operational, '
              'so no progress figures exist yet either.'),
]



def daily_log_unit(cum_unit, log):
    """Unit of the Monthly Progress sheet's day-by-day figures for one
    machine (added 3-Dec-2026). The sheet records tamping machines such as
    MPT in METRES (e.g. 1150 = 1,150 m), while their Cumulative Progress
    unit is Km -- the website used to show "1,150 Km". Decided from the
    machine's own numbers, not a fixed type list: a Km machine whose daily
    figures are typically above 50 is recorded in metres."""
    vals = sorted(v for v in (e.get('value') for e in log or []) if isinstance(v, (int, float)) and v > 0)
    if cum_unit == 'Km' and vals and vals[len(vals) // 2] > 50:
        return 'm'
    return cum_unit

def log(*a):
    print(*a, file=sys.stderr)


def build_rmv_wst_records(home_div, bare_type_div, norm, start_slno):
    """Builds synthetic cum_records-shaped entries for RMV_WST_NO_TARGET_FLEET,
    laid out identically to a real extract_cum_progress() record (same keys)
    so they flow through every downstream aggregation (fleetSize, div/mtype
    rollups, statusCounts, progress.machines) exactly like real data, just
    with every progress/target field left None. Copied verbatim from
    run_pipeline.py."""
    out = []
    for i, entry in enumerate(RMV_WST_NO_TARGET_FLEET):
        machine = entry['machine']
        mtype_match = re.match(r'^([A-Za-z]+)', machine)
        mtype = mtype_match.group(1).upper() if mtype_match else 'UNKNOWN'
        div = entry['div']
        status = entry.get('status', 'Active')
        rec = {
            'SlNo': start_slno + i, 'Machine': machine, 'MachineType': mtype,
            'CurrentDIV': div, 'HomeDivision': home_div.get(norm(machine)) or div,
            'Status': status,
            'Unit': None, 'AnnualTarget': None, 'TargetPerMonth': None,
            'ProportionateTarget': None, 'ActualProg': None, 'PctProg': None,
            'NoProgressTarget': True,
            'NoProgressTargetNote': entry.get(
                'note',
                'No progress target is issued by the Railway Board for this machine type (RMV) - '
                'maintained by the Track Machine Department but operated by the divisions; unique to '
                'SWR. Part of the SWR fleet, but excluded from Target-vs-Progress figures by design.'),
        }
        for abbr in MONTH_ABBR:
            rec[abbr] = None
        out.append(rec)
    log(f"RMV/WST no-progress-target fleet: {len(out)} machines added "
        f"({sum(1 for e in RMV_WST_NO_TARGET_FLEET if e['machine'].startswith('RMV'))} RMV, "
        f"{sum(1 for e in RMV_WST_NO_TARGET_FLEET if e['machine'].startswith('WST'))} WST).")
    return out


# ---------------------------------------------------------------------------
# Small pure helpers used by build_base_payload()/run() with no filesystem
# dependency -- copied verbatim from run_pipeline.py.
# ---------------------------------------------------------------------------
def _num_or_none(v):
    return v if isinstance(v, (int, float)) else None


def _cum_as_of_date(cum_records, fy_start_year):
    """Derives the real 'as of' date the Cumulative Progress sheet's own
    ProportionateTarget column is computed through, from content rather
    than any filename/title text. Copied verbatim from run_pipeline.py."""
    month_lengths = {4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30,
                      12: 31, 1: 31, 2: 29 if (fy_start_year + 1) % 4 == 0 and
                      ((fy_start_year + 1) % 100 != 0 or (fy_start_year + 1) % 400 == 0) else 28, 3: 31}
    month_order = [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3]
    samples = []
    for r in cum_records:
        tm = r.get('TargetPerMonth')
        pt = r.get('ProportionateTarget')
        if isinstance(tm, (int, float)) and tm > 0 and isinstance(pt, (int, float)) and pt > 0:
            samples.append(pt / tm)
    if not samples:
        return None
    samples.sort()
    elapsed_months = samples[len(samples) // 2]
    full_months = max(0, min(11, int(elapsed_months)))
    frac = max(0.0, elapsed_months - full_months)
    cur_month = month_order[full_months]
    cur_year = fy_start_year if full_months <= 8 else fy_start_year + 1
    day_in_month = max(1, min(month_lengths[cur_month], round(frac * month_lengths[cur_month]) or 1))
    try:
        return datetime.date(cur_year, cur_month, day_in_month)
    except ValueError:
        return None


def _elapsed_fy_months(cum_as_of, fy_year):
    """Returns (month_abbrs, period_phrase) for FY `fy_year` (Apr-start):
    month_abbrs is the prefix of MONTH_ABBR (e.g. ['Apr','May',...]) up to
    and including whichever month cum_as_of falls in, and period_phrase is
    the matching human label fragment with the year left out -- "Apr-Sep"
    once the FY has reached 28-Sep or later, else "Apr - <day> <mon>".
    This mirrors build_base_payload()'s own cum_period_label logic exactly
    (same 28-Sep threshold, same phrase shapes), so any caller using this
    helper's window/phrase always describes the same span as
    meta.periodCovered -- added 18-Nov-2026 so the YoY comparison (which
    used to hardcode ['apr'..'sep'] in three places) can use "however far
    the sheet's data currently extends" instead of a fixed 6-month cap,
    for BOTH sides of the "same period" comparison. Falls back to the
    full 12-month FY when cum_as_of can't be derived (no
    ProportionateTarget/TargetPerMonth samples) or falls outside
    fy_year's own Apr-Mar span -- same defensive fallback
    build_base_payload() uses for cum_period_label."""
    order = [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3]
    valid = cum_as_of is not None
    if valid:
        expected_year = fy_year if cum_as_of.month >= 4 else fy_year + 1
        valid = cum_as_of.year == expected_year
    if not valid:
        return list(MONTH_ABBR), f"{MONTH_ABBR[0]}–{MONTH_ABBR[-1]}"
    idx = order.index(cum_as_of.month)
    months = MONTH_ABBR[:idx + 1]
    if cum_as_of.month == 9 and cum_as_of.day >= 28:
        phrase = "Apr–Sep"
    else:
        phrase = f"Apr – {cum_as_of.strftime('%-d %b')}"
    return months, phrase


def _secondary_dict(sec):
    """Builds the client-facing `secondary` sub-object (BCM's Turnout/T/O
    line). Copied verbatim from run_pipeline.py."""
    if not sec:
        return None
    pct = (sec['ActualProg'] / sec['ProportionateTarget']) if sec.get('ProportionateTarget') else 0
    out = dict(unit=sec['Unit'], annualTarget=sec.get('AnnualTarget'), targetMonth=sec.get('TargetPerMonth'),
               targetToDate=sec.get('ProportionateTarget'), actualToDate=sec.get('ActualProg'), pct=round(pct, 4))
    for abbr in MONTH_ABBR:
        out[abbr.lower()] = sec.get(abbr)
    return out


def canon_ds_srden(div, zone):
    if not div or not zone:
        return None
    zl = ZONE_LETTER.get(str(zone).strip().upper())
    if not zl:
        return None
    return f"{div} Sr.DEN/{zl}"


_IOHPOH_MONTH_MAP = {
    'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'april': 4, 'may': 5, 'jun': 6,
    'jul': 7, 'aug': 8, 'sep': 9, 'sept': 9, 'oct': 10, 'nov': 11, 'dec': 12,
}


def parse_iohpoh_month_sort(s):
    """Best-effort chronological sort key for the letter's free-text month
    column. Copied verbatim from run_pipeline.py (kept here even though the
    letter itself is not live-synced, since ioh_poh_planning's own forecast
    events reuse this same sort key)."""
    if not s:
        return (9999, 99)
    low = str(s).lower()
    m = re.search(r'([a-z]{3,5})[.\-\s]*(\d{2,4})', low)
    if not m:
        return (9999, 99)
    mon = _IOHPOH_MONTH_MAP.get(m.group(1)[:4]) or _IOHPOH_MONTH_MAP.get(m.group(1)[:3])
    if mon is None:
        return (9999, 99)
    yr = int(m.group(2))
    if yr < 100:
        yr += 2000
    return (yr, mon)


def classify_iohpoh_status(remark):
    """Copied verbatim from run_pipeline.py -- retained for forward
    compatibility if a future live source ever carries this free-text
    remark; not currently exercised since ioh_poh_letter is always None
    here (see module docstring)."""
    s = str(remark or '').strip()
    if not s or s == '-':
        return 'Scheduled'
    low = s.lower()
    if 'completed' in low:
        return 'Completed'
    if 'yet to release' in low:
        return 'Yet to Release from Division'
    if 'overdue' in low:
        return 'Overdue for Release'
    if re.search(r'under\s*(ioh|poh)\s*attention|under\s*ioh|under\s*poh', low):
        return 'Ongoing / Under Attention'
    if 'due for' in low:
        return 'Due for Release'
    return s


def extract_overdue_months(remark):
    m = re.search(r'overdue\s*by\s*(\d+(?:\.\d+)?)\s*month', str(remark or ''), re.I)
    return float(m.group(1)) if m else None


# =====================================================================
# Supabase-backed extract_* wrappers.
#
# Each one carries the EXACT same name and call signature as its
# filesystem-backed counterpart in run_pipeline.py's run() (including the
# unused `base` parameter, kept purely so run()'s own call sites below
# needed zero changes when ported) -- only its body differs: a Supabase
# fetch instead of an openpyxl/docx read. `base` is accepted and ignored
# everywhere except as a readability marker of "this used to be a folder
# path, now it's just a placeholder".
#
# A payload a module's fetch_payload() might be asked for twice in one
# run() (e.g. extract_home_div/extract_age_profile both need
# swr_machine_details; extract_ioh_poh/extract_ioh_poh_duration_norms
# both need ioh_poh_planning) is cached here so each table is fetched
# over the network exactly once per run, not once per extract_* call.
# =====================================================================
_PAYLOAD_CACHE = {}
# 19-Dec-2026: when each source table was last updated by its Apps Script
# (from the fetches this run already makes -- no extra requests), for the
# admin portal's Sheet sync page (data_checks.source_status).
_SOURCE_TIMES = {}
_SOURCE_FAILED = {}   # table -> why it could not be read on this run (shown as such, never as "fine")


def _note_source_time(table, updated_at):
    if updated_at:
        _SOURCE_TIMES[table] = str(updated_at)
        _SOURCE_FAILED.pop(table, None)
    else:
        _SOURCE_FAILED.setdefault(table, 'no rows')


def _note_source_failed(table, err):
    if table not in _SOURCE_TIMES:
        _SOURCE_FAILED[table] = type(err).__name__


def _cached_payload(module):
    name = module.TABLE
    if name not in _PAYLOAD_CACHE:
        try:
            payload, updated_at = module.fetch_payload()
        except Exception as e:
            _note_source_failed(name, e)
            raise
        _PAYLOAD_CACHE[name] = payload
        _note_source_time(name, updated_at)
        log(f"Fetched '{name}' (updated_at={updated_at})")
    return _PAYLOAD_CACHE[name]


def reset_payload_cache():
    """Tests / repeated runs in one process call this between runs so a
    stale payload from an earlier call never leaks into a later one."""
    _PAYLOAD_CACHE.clear()
    _SOURCE_TIMES.clear()
    _SOURCE_FAILED.clear()


def extract_home_div(base=None):
    payload = _cached_payload(swr_machine_details)
    return swr_machine_details.extract_home_div(payload)


def extract_age_profile(base=None):
    payload = _cached_payload(swr_machine_details)
    return swr_machine_details.extract_age_profile(payload)


def extract_cum_progress(base, home_div, bare_type_div, norm):
    payload = _cached_payload(cumulative_progress)
    return cumulative_progress.extract_cum_progress(payload, home_div, bare_type_div, norm)


def extract_prior_year_by_type(base=None, months=None):
    payload = _cached_payload(cumulative_progress)
    return cumulative_progress.extract_prior_year_by_type(payload, months=months)


def extract_shortfall_records(base=None):
    """Task #53's confirmed-still-open gap -- no live table covers the
    Daily Progress shortfall-category log (see module docstring). Returns
    [] so every downstream shortfall.*/srdenBundle/Reason-for-Shortfall
    section degrades to empty, exactly like run_pipeline.py's own
    behaviour when its local 'Daily Progress' folder is empty."""
    log("WARN: no live source for the Daily Progress shortfall-category log "
        "(Task #53, confirmed still open) - shortfall_records will be empty; "
        "shortfall.*/srdenBundle/Reason-for-Shortfall degrade to zero.")
    return []


def extract_daily_progress_srden(base=None):
    """Sr.DEN (jurisdiction) ONLY, from the daily_progress_srden table --
    The user's explicitly chosen narrower scope (14-Nov-2026), separate from
    and NOT a fix for Task #53 above (the full shortfall-category log
    stays unsynced). Degrades to an empty lookup, same WARN-and-omit
    pattern as extract_raw_sources()'s own try/except entries, if the
    table doesn't exist yet or the sync hasn't run for the first time."""
    try:
        payload = _cached_payload(daily_progress_srden)
        return daily_progress_srden.extract_srden(payload)
    except Exception as e:
        log(f"WARN: daily_progress_srden fetch/extract failed ({e}) - "
            f"per-machine Sr.DEN (progress.machines[].srden) stays empty for "
            f"every machine the shortfall-log fallback (lookup_srden, always "
            f"empty per Task #53) also has no match for.")
        return dict(asOfDate=None, srden={})


def extract_exceptions(base=None):
    try:
        all_rows = exception_reports.fetch_all()
    except Exception as e:
        _note_source_failed(exception_reports.TABLE, e)
        raise
    _note_source_time(exception_reports.TABLE, max((str(u) for _p, u in all_rows if u), default=None))
    return exception_reports.extract_exceptions(all_rows)


def extract_ioh_poh(base=None):
    payload = _cached_payload(ioh_poh_planning)
    return ioh_poh_planning.extract_ioh_poh(payload)


def extract_ioh_poh_duration_norms(base=None):
    payload = _cached_payload(ioh_poh_planning)
    return ioh_poh_planning.extract_ioh_poh_duration_norms(payload)


def extract_current_year_progress(base, as_of):
    payload = _cached_payload(ioh_poh_planning)
    return ioh_poh_planning.extract_current_year_progress(payload, as_of=as_of)


def extract_iohpoh_yearly(base, as_of):
    payload = _cached_payload(ioh_poh_planning)
    return ioh_poh_planning.extract_iohpoh_yearly(payload, as_of=as_of)


def extract_ioh_poh_letter(base, as_of):
    """No live table backs the current-year IOH/POH Dy.CE/TM office letter
    (a Word .docx with no Supabase equivalent) - degrades to None, same as
    run_pipeline.py's own 'WARN: no .docx files found' path. Fleet
    Health's futureYears (FY2027-28..2029-30, from ioh_poh_planning, which
    IS live) is unaffected; only currentYear degrades."""
    log("WARN: no live source for the IOH/POH current-year office letter "
        "(Word .docx, no Supabase table) - ioh_poh_letter will be None; "
        "Fleet Health's currentYear section degrades to empty.")
    return None


_CPOH_RYP_DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'cpoh_ryp_planning.json')


def extract_cpoh_ryp_planning(base=None):
    """Fixed 26-Nov-2026 per the user ("As now I have provided the all data
    for CPOH also, remaining columns can be filled and linked"): a signed
    letter like this one is never going to have a live Google Sheet/
    Supabase sync (it's a PDF, issued roughly once a year, not a sheet
    Apps Script can watch) -- so instead of the permanent None this used
    to return, read the hand-transcribed copy of her actual signed letter
    at pipeline/data/cpoh_ryp_planning.json. See that file's own
    "_comment" key for exactly how to update it the next time she shares
    a new signed letter (replace the whole file, same shape -- no code
    change needed here)."""
    try:
        with open(_CPOH_RYP_DATA_FILE, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        log(f"WARN: could not read {_CPOH_RYP_DATA_FILE} ({e}) - cpoh_planning will be None.")
        return None
    return dict(
        letterDate=data.get('letterDate'),
        proposed2728=data.get('proposed2728') or [],
        tentative2829=data.get('tentative2829') or [],
        tentative2930=data.get('tentative2930') or [],
        tampingDemand=data.get('tampingDemand') or [],
    )


def extract_double_shift(base=None):
    payload = _cached_payload(double_shift_roster)
    return double_shift_roster.extract_double_shift(payload)


def extract_action_plan_53(base=None):
    payload = _cached_payload(action_plan_53)
    return action_plan_53.extract_action_plan_53(payload)


def extract_sidings_rest_houses(base=None):
    payload = _cached_payload(sidings_rest_house)
    return sidings_rest_house.extract_sidings_rest_houses(payload)


def extract_tenders_contracts(base, as_of):
    payload = _cached_payload(tenders_contracts)
    return tenders_contracts.extract_tenders_contracts(payload, as_of)


def extract_indent_position(base, as_of):
    payload = _cached_payload(indent_position)
    return indent_position.extract_indent_position(payload, as_of)


def extract_unit_cost(base=None):
    payload = _cached_payload(unit_cost)
    return unit_cost.extract_unit_cost(payload)


# ---------------------------------------------------------------------
# 4 of the 6 "for later use" live sources (see module docstring) --
# fetched and reshaped for the Live Data Sources tab. hq_summary is
# deliberately excluded here (01-Nov-2026) -- see the module docstring's
# explanation. rdps_points is ALSO excluded from rawSources specifically
# (it is fetched elsewhere now, by extract_network_map() below, but never
# duplicated into this dict). Collected into one dict and attached to the
# payload under `rawSources`, exactly mirroring each adapter's own "kept
# as a thin, honest pass-through" framing.
# ---------------------------------------------------------------------
def extract_raw_sources():
    out = {}
    try:
        out['cumulativeFailure'] = cumulative_failure.extract_cumulative_failure(
            _cached_payload(cumulative_failure))
    except Exception as e:
        log(f"WARN: cumulative_failure fetch/extract failed ({e}) - omitted from rawSources.")
    try:
        out['dailyPositions'] = daily_positions.extract_positions(_cached_payload(daily_positions))
    except Exception as e:
        log(f"WARN: daily_positions fetch/extract failed ({e}) - omitted from rawSources.")
    try:
        out['monthlyMachine'] = monthly_machine.extract_monthly_machine(_cached_payload(monthly_machine))
    except Exception as e:
        log(f"WARN: monthly_machine fetch/extract failed ({e}) - omitted from rawSources.")
    try:
        out['shortfallReasonsRaw'] = shortfall_reasons.extract_shortfall_reasons(
            _cached_payload(shortfall_reasons))
    except Exception as e:
        log(f"WARN: shortfall_reasons fetch/extract failed ({e}) - omitted from rawSources.")
    log(f"rawSources (for-later-use tables): {len(out)}/4 fetched successfully "
        f"(hq_summary intentionally excluded -- see module docstring; rdps_points is "
        f"fetched separately, for the Network Map only -- see extract_network_map()).")
    return out


# ---------------------------------------------------------------------
# Live SWR Network Map payload -- added 13-Nov-2026 (see module
# docstring). Combines rdps_points (geometry) + daily_positions
# (today's machine placement) via sources/network_map.py's pure
# build_network_map(). Kept OUTSIDE extract_raw_sources() and wrapped in
# its own try/except, deliberately: unlike the 4 for-later-use tables
# (whose failure only empties one Live-Data-Sources-tab card), a failure
# here must never abort the whole run. With no `networkMap` key the
# website shows a "map not available" note (19-Dec-2026; the old baked
# map copy in the HTML was removed then), so the correct degrade-on-failure
# is to omit the key, not to crash the pipeline over a map refresh. Since
# 19-Dec-2026 a failed survey download first falls back to the saved map
# layers (_survey() below), so the key is only omitted if both fail.
# ---------------------------------------------------------------------
# rdps_points.fetch_rows() with no division filter is the ~430,000-row
# fetch described in its own docstring. Cached here (separately
# from _PAYLOAD_CACHE, which only covers the {payload jsonb} adapters) so
# extract_infra_map() below -- added 26-Nov-2026, needs the exact same
# rows for its own station-geo lookup -- reuses it instead of paying for
# a second full fetch every run.
_RDPS_ROWS_CACHE = None
_RDPS_FETCH_ERROR = None   # 19-Dec-2026: a failed download is not repeated in the same run
_SURVEY = None


def _cached_rdps_rows():
    global _RDPS_ROWS_CACHE, _RDPS_FETCH_ERROR
    if _RDPS_ROWS_CACHE is None:
        if _RDPS_FETCH_ERROR is not None:
            raise _RDPS_FETCH_ERROR
        try:
            _RDPS_ROWS_CACHE = rdps_points.fetch_rows()
        except Exception as e:
            _RDPS_FETCH_ERROR = e
            raise
    return _RDPS_ROWS_CACHE


def _sheet_stations(rdps_by_div):
    """Station rows of the RDPS sheets as last sent, or None to use the survey's own
    (table not there, empty or unreadable). Counts only in the log, which is public."""
    try:
        stations, note = rdps_stations.merge(rdps_by_div, _cached_payload(rdps_stations))
    except Exception as e:
        log(f"WARN: rdps_stations not used ({type(e).__name__}); stations are taken from the survey table.")
        return None
    if not note['used']:
        return None
    log(f"Stations from the RDPS sheets: {', '.join(note['used'])}; {note['new']} new, {note['corrected']} row(s) corrected, {note['gone']} no longer in the sheet"
        + (f", {note['mistakes']} row(s) with a doubtful position" if note['mistakes'] else '')
        + (f", {note['opened']} from the new lines" if note.get('opened') else '')
        + (f"; {', '.join(note['kept'])} from the survey table" if note['kept'] else '') + '.')
    return stations


def _survey():
    """Added 19-Dec-2026. -> dict(layers, by_div, source, rowCount, builtAt):
    the survey stations and track lines used by BOTH maps this run.
    source='today'  -- built from today's rdps_points download;
    source='saved'  -- today's download failed, so the copy saved by the
                       last successful refresh (sources/map_layers_cache.py)
                       is used with today's machine positions;
    source=None     -- neither available: both maps are left out and the
                       website shows its "map not available" note."""
    global _SURVEY
    if _SURVEY is not None:
        return _SURVEY
    try:
        rows = _cached_rdps_rows()
        by_div = rdps_points.extract_points(rows)
        layers = network_map.build_survey_layers(rows, _sheet_stations(by_div))
        _SURVEY = dict(layers=layers, by_div=by_div, source='today',
                       rowCount=len(rows), builtAt=None)
        log(f"Survey points: {len(rows)} rows downloaded; {len(layers['stations'])} station(s) and "
            f"{sum(len(v) for v in layers['tracksByDiv'].values())} track line(s) built.")
        return _SURVEY
    except Exception as e:
        log(f"WARN: rdps_points fetch failed ({e}).")
    layers, record = map_layers_cache.fetch_saved()
    if layers:
        _SURVEY = dict(layers=layers, by_div=None, source='saved',
                       rowCount=record.get('rowCount'), builtAt=record.get('builtAt'))
        log(f"Using the saved track lines and station positions built on {record.get('builtAt')} "
            f"({len(layers['stations'])} station(s)); machine positions are today's.")
    else:
        _SURVEY = dict(layers=None, by_div=None, source=None, rowCount=None, builtAt=None)
        log("WARN: no saved copy of the map layers is available (table 'map_layers_cache' empty, "
            "missing or unreadable) - 'networkMap' and 'infraMap' omitted; the website shows its "
            "'map not available' note.")
    return _SURVEY


def _write_map_layers_cache(outdir):
    """Writes <outdir>/map_layers_cache.json when today's layers were built
    from today's download (push_to_supabase.py stores it). Counts only in
    the log, which is public."""
    s = _SURVEY
    if not s or s.get('source') != 'today':
        return None
    path = os.path.join(outdir, map_layers_cache.FILE_NAME)
    with open(path, 'w') as f:
        json.dump(map_layers_cache.make_record(s['layers'], s['rowCount']), f)
    log(f"Map layers saved for the next refresh to fall back on ({s['rowCount']} survey rows).")
    return path


def _attach_data_checks(p, progress_lines, shortfall_lines):
    """Data checks and sheet sync status (19-Dec-2026; admins only).
    Everything the dashboard used to flag ("BEING VERIFIED" rows, review
    notes beside the Sr.DEN drafts, the row count card, "Left off this
    map", "Not mapped yet", ...) is worked out here instead and shown on
    the admin portal's Data checks page only (data_checks.py). The
    dashboard's rows and figures are unchanged. A failure is recorded as
    such (never as an empty list) and never stops the refresh. Counts
    only in the log, which is public."""
    sc = p.setdefault('sheetChecks', {})
    sc['version'] = 2
    built_at = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')
    try:
        # The checks read the payload exactly as the website receives it
        # (the same JSON conversion as dashboard_payload.json), so they see
        # the same numbers and blanks the dashboard did.
        seen = json.loads(json.dumps({k: p.get(k) for k in ('progress', 'rawSources', 'networkMap', 'infraMap') if k in p},
                                     default=str))
        sc.update(data_checks.build(seen, progress_lines, shortfall_lines))
        log("Data checks for the admin portal: " + ", ".join(
            f"{k} {'not worked out' if v is None else v}" for k, v in sc['counts'].items()) + ".")
    except Exception as e:
        sc['buildError'] = f"{type(e).__name__}: {str(e)[:200]}"
        log(f"WARN: data checks for the admin portal not worked out ({type(e).__name__}).")
    try:
        sc['sources'] = data_checks.source_status(dict(_SOURCE_TIMES), _SURVEY, built_at, dict(_SOURCE_FAILED))
        log(f"Sheet sync status: {len(_SOURCE_TIMES)} table(s) with an update time.")
    except Exception as e:
        log(f"WARN: sheet sync status not recorded ({type(e).__name__}).")
    return sc


def _fetch_depots_payload():
    """Added 19-Dec-2026: the office's separate Depots sheet (exact depot
    coordinates and names -- see sources/depot_locations.py). Never stops
    the run: if the table is missing, empty or unreadable, the map keeps
    its built-in depot positions and this says so in the log."""
    try:
        payload, updated_at = depot_locations.fetch_payload()
    except Exception as e:
        _note_source_failed(depot_locations.TABLE, e)
        log(f"WARN: depot_locations fetch failed ({e}) - the map uses its built-in depot positions.")
        return None
    if payload is None:
        _note_source_time(depot_locations.TABLE, None)
        log("WARN: depot_locations has no rows yet - the map uses its built-in depot positions.")
        return None
    _note_source_time(depot_locations.TABLE, updated_at)
    got = depot_locations.extract_depots(payload)
    # Counts only: this log is public, so no names or coordinates in it.
    log(f"Fetched '{depot_locations.TABLE}' (updated_at={updated_at}): "
        f"{len(got['depots'])} depot(s) from the Depots sheet"
        + (f", {len(got['skipped'])} row(s) skipped as unusable" if got['skipped'] else "") + ".")
    return payload


_NEW_LINES = None


def _new_lines():
    """Lines under construction and doubling (sources/new_lines.py), built once for the three
    maps. {} if the sheets have none, or they cannot be read."""
    global _NEW_LINES
    if _NEW_LINES is None:
        _NEW_LINES = {}
        try:
            _NEW_LINES = new_lines.build(_cached_payload(rdps_stations), _survey()['layers']) or {}
            if _NEW_LINES:
                log(f"New lines: {len(_NEW_LINES['lines'])} line(s), {len(_NEW_LINES['doubling'])} doubling work(s)"
                    + (f", {len(_NEW_LINES['notDrawn'])} doubling stretch(es) not drawn" if _NEW_LINES['notDrawn'] else '') + '.')
        except Exception as e:
            log(f"WARN: new lines not used ({type(e).__name__}).")
    return _NEW_LINES


def extract_map_history():
    """Added 21-Dec-2026: the machine drawer's last 15 working Daily Progress
    records per machine (sources/daily_progress_history.py). Optional: if the
    history table is missing or unreadable, the drawer simply has no date
    choice -- the rest of the payload is unaffected."""
    try:
        rows = daily_progress_history.fetch_rows()
    except Exception as e:
        log(f"WARN: {daily_progress_history.TABLE} fetch failed ({e}) - 'mapHistory' omitted.")
        return None
    if not rows:
        log(f"'{daily_progress_history.TABLE}' is empty - 'mapHistory' omitted.")
        return None
    layers = _survey().get('layers') or {}
    chain = layers.get('chainIndex')
    st_chain = {c.upper(): st.get('chainages') for c, st in (layers.get('stations') or {}).items()
                if st.get('chainages')} if chain else None
    try:
        hist = daily_progress_history.build_history(rows, chain, st_chain, new_lines.chain_routes(_new_lines()) if _new_lines() else None)
    except Exception as e:
        log(f"WARN: daily_progress_history.build_history() failed ({e}) - 'mapHistory' omitted.")
        return None
    log(f"mapHistory built: {len(hist['days'])} day(s), {len(hist['machines'])} machine(s).")
    return hist


def extract_network_map():
    survey = _survey()
    if not survey['layers']:
        return None
    try:
        positions_payload = _cached_payload(daily_positions)
    except Exception as e:
        log(f"WARN: daily_positions fetch failed ({e}) - 'networkMap' omitted from payload.")
        return None
    # Added 18-Nov-2026: Sr.DEN jurisdiction, for the map's own "Jump
    # closer by Sr.DEN jurisdiction" box (see network_map.py's
    # build_network_map docstring entry on this date for the full
    # story). Shares the same _PAYLOAD_CACHE entry as
    # extract_daily_progress_srden() above (keyed by table name), so
    # this never triggers a second network fetch regardless of call
    # order. Degrades to None (not a pipeline-aborting failure) exactly
    # like the two fetches above -- build_network_map()'s own
    # srden_payload=None default already means "no Sr.DEN data this
    # run", not a crash.
    try:
        srden_payload = _cached_payload(daily_progress_srden)
    except Exception as e:
        log(f"WARN: daily_progress_srden fetch failed ({e}) - networkMap's machines "
            f"will simply have no 'srDen' field this run (its own jump box degrades "
            f"to \"No Sr.DEN jurisdiction data\", same as it always has until now).")
        srden_payload = None
    depots_payload = _fetch_depots_payload()
    try:
        nm = network_map.build_network_map(None, positions_payload, srden_payload,
                                           depots_payload, layers=survey['layers'], lines=_new_lines() or None)
        on_new = sum(len(s['machines']) for s in nm['stations'].values() if s.get('kind') == 'new_line')
        if on_new:
            log(f"Machines placed at stations of new lines: {on_new}.")
        if survey['source'] == 'saved':
            nm['surveyLayers'] = dict(source='saved copy', builtAt=survey['builtAt'])
        return nm
    except Exception as e:
        log(f"WARN: network_map.build_network_map() failed ({e}) - 'networkMap' omitted from payload.")
        return None


_INFRA_SUPPLEMENT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'infra_supplement.json')


def extract_failure_history(fleet):
    """Failure History tab: the TMC failure record of the fleet, beside the machine
    histories. Either one alone still shows; None only if neither can be read."""
    history = years = None
    try:
        history = _cached_payload(machine_history)
    except Exception as e:
        log(f"WARN: machine_history fetch failed ({type(e).__name__}) - failure tab shows the TMC record only.")
    try:
        years = cumulative_failure.extract_cumulative_failure(_cached_payload(cumulative_failure))
    except Exception as e:
        log(f"WARN: cumulative_failure not available for the failure tab ({type(e).__name__}).")
    if not history and not years:
        return None
    try:
        return machine_history.build(history, years, fleet)
    except Exception as e:
        log(f"WARN: machine_history.build() failed ({type(e).__name__}: {e}) - 'failureHistory' omitted from payload.")
        return None


def extract_block_plan(fleet):
    """Block plan of the coming days for the machine drawers. None (the drawers simply
    do not show the section) if the table is not there or cannot be read."""
    try:
        return block_planning.build(_cached_payload(block_planning), fleet)
    except Exception as e:
        log(f"WARN: block_planning not available ({type(e).__name__}) - 'blockPlan' omitted from payload.")
        return None


def extract_camping_coaches(network_map_payload):
    """Camping Coaches tab. None (tab shows "not received yet") if its tables are
    missing or unreadable; a missing inspections table alone only empties that part."""
    try:
        coaches = _cached_payload(camping_coaches)
    except Exception as e:
        log(f"WARN: camping_coaches fetch failed ({type(e).__name__}) - 'campingCoaches' omitted from payload.")
        return None
    inspections = None
    try:
        inspections, updated_at = supabase_client.fetch_latest_payload(camping_coaches.INSPECTION_TABLE)
        _note_source_time(camping_coaches.INSPECTION_TABLE, updated_at)
    except Exception as e:
        _note_source_failed(camping_coaches.INSPECTION_TABLE, e)
        log(f"WARN: camping_inspections fetch failed ({type(e).__name__}) - coaches shown without inspections.")
    try:
        return camping_coaches.build(coaches, inspections, network_map_payload)
    except Exception as e:
        log(f"WARN: camping_coaches.build() failed ({type(e).__name__}: {e}) - 'campingCoaches' omitted from payload.")
        return None


def extract_infra_map():
    """Added 26-Nov-2026 per the user's request for a new Infra tab map +
    Sr.DEN breakdown (see docs/project-status.md section 3 and
    sources/infra_map.py's own module docstring for the full design and
    exactly which pieces are live vs. the static supplement file below).

    Degrades to None (own try/except, same convention as
    extract_network_map() above) rather than aborting the whole run --
    losing this one new section on a bad day is far better than losing
    the entire daily refresh over it."""
    survey = _survey()
    if not survey['layers']:
        return None
    rdps_by_div = survey['by_div']
    try:
        payload = _cached_payload(sidings_rest_house)
    except Exception as e:
        log(f"WARN: sidings_rest_house fetch failed ({e}) - 'infraMap' omitted from payload.")
        return None
    supplement = None
    try:
        with open(_INFRA_SUPPLEMENT_FILE, encoding='utf-8') as f:
            supplement = json.load(f)
    except (OSError, ValueError) as e:
        log(f"WARN: could not read {_INFRA_SUPPLEMENT_FILE} ({e}) - 'infraMap' will still be built "
            f"from live data only (KPI figures fall back to the live, confirmed-incomplete "
            f"masterSummary; strikeouts/depot/RB-target sections omitted).")
    lines = _new_lines()
    try:
        built = infra_map.build_infra_map(payload, rdps_by_div, supplement, layers=survey['layers'], new_places=new_lines.places(lines))
        if built and lines:
            built['newLines'] = lines
        return built
    except Exception as e:
        log(f"WARN: infra_map.build_infra_map() failed ({e}) - 'infraMap' omitted from payload.")
        return None


# =====================================================================
# AGGREGATION: base payload skeleton -- copied VERBATIM from
# run_pipeline.py's build_base_payload(). It has no filesystem dependency
# at all (it only ever touches the already-extracted cum_records/
# shortfall_records/exception_data/age_profile/as_of arguments), so it
# ports unchanged.
# =====================================================================
def build_base_payload(cum_records, shortfall_records, exception_data, age_profile, as_of):
    fy_year = as_of.year if as_of.month >= 4 else as_of.year - 1
    cum_as_of = _cum_as_of_date(cum_records, fy_year)
    if cum_as_of is not None:
        if cum_as_of.month == 9 and cum_as_of.day >= 28:
            cum_period_label = f"Apr–Sep {cum_as_of.year}"
        else:
            cum_period_label = f"Apr – {cum_as_of.strftime('%-d %b')} {cum_as_of.year}"
    else:
        cum_period_label = f"{MONTH_ABBR[0]}–{MONTH_ABBR[-1]} {as_of.year}"
    meta = dict(
        asOf=as_of.strftime('%d-%b-%Y'),
        fy=f"FY {fy_year}-{str(fy_year + 1)[-2:]}",
        periodCovered=cum_period_label,
        cumAsOfDate=(cum_as_of.strftime('%Y-%m-%d') if cum_as_of else None),
        fleetSize=len(cum_records),
        statusCounts=dict(Counter(r['Status'] for r in cum_records)),
    )

    def rollup(records, keyfn):
        by = defaultdict(lambda: dict(count=0, annualTarget=0.0, targetToDate=0.0, actualToDate=0.0))
        for r in records:
            k = keyfn(r)
            d = by[k]
            d['count'] += 1
            d['annualTarget'] += (r.get('AnnualTarget') or 0)
            d['targetToDate'] += (r.get('ProportionateTarget') or 0)
            d['actualToDate'] += (r.get('ActualProg') or 0)
        out = []
        for k, d in sorted(by.items(), key=lambda x: str(x[0])):
            pct = (d['actualToDate'] / d['targetToDate']) if d['targetToDate'] else 0
            out.append(dict(count=d['count'], annualTarget=round(d['annualTarget'], 1),
                             targetToDate=round(d['targetToDate'], 1), actualToDate=round(d['actualToDate'], 1),
                             pct=round(pct, 4), **{'div' if keyfn is div_key else 'type': k}))
        return out

    def div_key(r):
        return r['HomeDivision']

    div_rollup = rollup(cum_records, div_key)
    # Fixed 18-Nov-2026: ph.disp_type() merges FRM->SBCM, PBR->BRM,
    # SQRS->TLE, T->PCCM, WST->DUO (and the pre-existing PCTM/PCT->UNI) so
    # these phantom raw-prefix "types" never appear as their own bucket
    # here -- same fix as the v3 mtypeRollup rebuild below; kept here too
    # since this is the payload's `progress.divRollup`/early machines
    # shape before that rebuild runs.
    mtype_rollup = rollup(cum_records, lambda r: ph.disp_type(r['MachineType']))

    secondary_cum_records = []
    for r in cum_records:
        sec = r.get('Secondary')
        if sec:
            secondary_cum_records.append({
                'MachineType': f"{ph.disp_type(r['MachineType'])} ({sec['Unit']})",
                'AnnualTarget': sec.get('AnnualTarget'),
                'ProportionateTarget': sec.get('ProportionateTarget'),
                'ActualProg': sec.get('ActualProg'),
                '_unit': sec['Unit'],
            })
    if secondary_cum_records:
        sec_rollup = rollup(secondary_cum_records, lambda r: r['MachineType'])
        unit_by_pseudo_type = {r['MachineType']: r['_unit'] for r in secondary_cum_records}
        for row in sec_rollup:
            row['unit'] = unit_by_pseudo_type.get(row['type'])
            row['isSecondaryMetric'] = True
        mtype_rollup = mtype_rollup + sec_rollup
        log(f"Cumulative Progress: {len(secondary_cum_records)} secondary-unit records rolled up into "
            f"{len(sec_rollup)} pseudo-type row(s): {', '.join(r['type'] for r in sec_rollup)}")

    machines_base = []
    for r in cum_records:
        d = r['CurrentDIV'] if r['CurrentDIV'] in ('MYS', 'SBC', 'UBL') else r['HomeDivision']
        m = dict(type=ph.disp_type(r['MachineType']), machine=r['Machine'], div=d, status=r['Status'], unit=r['Unit'],
                  annualTarget=r['AnnualTarget'], targetMonth=r['TargetPerMonth'])
        for abbr in MONTH_ABBR:
            m[abbr.lower()] = r.get(abbr)
        m['targetToDate'] = r['ProportionateTarget']
        m['actualToDate'] = r['ActualProg']
        m['pct'] = r['PctProg']
        m['secondary'] = _secondary_dict(r.get('Secondary'))
        machines_base.append(m)

    progress = dict(machines=machines_base, divRollup=div_rollup, mtypeRollup=mtype_rollup)

    cat_counts = Counter(r['Category'] for r in shortfall_records if r.get('Category') and r.get('Machine'))
    by_month_cat = defaultdict(Counter)
    by_div_cat = defaultdict(Counter)
    by_mtype_cat = defaultdict(Counter)
    machine_counts = Counter()

    def norm_div_for_shortfall(v):
        if v in ('MYS', 'SBC', 'UBL'):
            return v
        if not v:
            return 'Unknown'
        s = str(v).strip().upper()
        if 'KONKAN' in s or s == 'KRCL':
            return 'Deputed-KRCL'
        if 'NWR' in s or 'NORTH WESTERN' in s:
            return 'Deputed-NWR'
        if s in ('CR', 'C.RLY') or 'CENTRAL RLY' in s or 'CENTRAL RAILWAY' in s or 'C.RLY' in s:
            return 'Deputed-C.Rly'
        return 'Unknown'

    for r in shortfall_records:
        cat = r.get('Category')
        if not cat or not r.get('Machine'):
            continue
        by_month_cat[r.get('Month') or 'Unknown'][cat] += 1
        by_div_cat[norm_div_for_shortfall(r.get('Division'))][cat] += 1
        if r.get('Machine'):
            mt = ph.disp_type(ph.mtype_of(r['Machine']))
            by_mtype_cat[mt][cat] += 1
            if cat != 'Productive Work - Full Progress':
                machine_counts[r['Machine']] += 1
    top_machines = machine_counts.most_common(15)

    shortfall = dict(
        catCounts=dict(cat_counts),
        byMonthCat={k: dict(v) for k, v in by_month_cat.items()},
        byDivCat={k: dict(v) for k, v in by_div_cat.items()},
        byMtypeCat={k: dict(v) for k, v in by_mtype_cat.items()},
        topMachines=[list(x) for x in top_machines],
        totalEntries=sum(cat_counts.values()),
    )

    # Exception Sheet day keys carry their own year ('5-Dec-2026') since
    # 5-Dec-2026 (audit F06) -- previously the current year was glued on
    # here, which would have made 31-Dec look newer than 1-Jan from
    # 1-Jan-2027 onwards. Sorted by the real date; the website still gets
    # the short '5-Dec' label it always showed.
    def _key_date(k):
        return datetime.datetime.strptime(k, '%d-%b-%Y')

    def _short(k):
        return _key_date(k).strftime('%d-%b').lstrip('0')

    def _fmt_day(k):
        return _key_date(k).strftime('%d-%b-%Y') if k else None

    days_sorted = sorted(exception_data.keys(), key=_key_date)
    trend = [dict(day=_short(d), date=_key_date(d).strftime('%Y-%m-%d'), count=len(exception_data[d]))
             for d in days_sorted]
    latest_key = days_sorted[-1] if days_sorted else None
    latest_rows = exception_data.get(latest_key, []) if latest_key else []
    latest_cat_counts = Counter(ph.classify_exc_category(r['Category'])[1] for r in latest_rows if r.get('Category'))

    latest_day = _short(latest_key) if latest_key else None
    latest_day_label = _fmt_day(latest_key)
    if len(days_sorted) > 1:
        first = days_sorted[0]
        same_year = _key_date(first).year == _key_date(latest_key).year
        trend_range_label = f"{_short(first) if same_year else _fmt_day(first)}–{latest_day_label}"
    else:
        trend_range_label = latest_day_label or ''

    exceptions = dict(trend=trend, latest=latest_rows, latestCatCounts=dict(latest_cat_counts),
                       latestDay=latest_day, latestDayLabel=latest_day_label, trendRangeLabel=trend_range_label)

    def age_bucket(age):
        if age is None:
            return None
        if age <= 10:
            return '0-10 yrs'
        if age <= 20:
            return '11-20 yrs'
        if age <= 30:
            return '21-30 yrs'
        return '30+ yrs'

    age_buckets = Counter(age_bucket(a.get('AgeYears')) for a in age_profile if age_bucket(a.get('AgeYears')))
    fleet = dict(ageBuckets=dict(age_buckets))

    return dict(meta=meta, progress=progress, shortfall=shortfall, exceptions=exceptions, fleet=fleet), latest_key


def run(outdir, as_of=None):
    """Supabase-backed port of run_pipeline.py's run(base, outdir). Every
    line below this point that isn't the extraction block or the one
    `iohPohSchedule.futureYears.source` line is copied VERBATIM from
    run_pipeline.py's run() -- it only ever operates on the
    already-extracted record lists/dicts above, which are shape-identical
    regardless of whether they came from a local file or a live Supabase
    table, so the aggregation/rollup/reconciliation logic needed no
    changes at all.

    `base` is kept as a local dummy below (always None) purely so every
    extract_*(base) call site reads identically to its run_pipeline.py
    counterpart -- a deliberate port-fidelity choice, not a leftover.
    """
    reset_payload_cache()
    os.makedirs(outdir, exist_ok=True)
    as_of = as_of or datetime.date.today()
    base = None  # no local folder in this Supabase-backed pipeline -- every extract_*(base) call below ignores it

    home_div, bare_type_div, norm = extract_home_div(base)
    cum_records = extract_cum_progress(base, home_div, bare_type_div, norm)
    # RMV/WST "no progress target" fleet addition - user-confirmed 21-Oct-2026.
    cum_records = cum_records + build_rmv_wst_records(
        home_div, bare_type_div, norm,
        start_slno=max((r['SlNo'] for r in cum_records), default=0) + 1)
    age_profile = extract_age_profile(base)
    shortfall_records = extract_shortfall_records(base)
    daily_progress_srden_live = extract_daily_progress_srden(base)
    exception_data = extract_exceptions(base)
    ioh_poh_records = extract_ioh_poh(base)
    ioh_poh_norms = extract_ioh_poh_duration_norms(base)
    cpoh_planning = extract_cpoh_ryp_planning(base)
    current_year_progress = extract_current_year_progress(base, as_of)
    ds_records = extract_double_shift(base)
    action_plan_53 = extract_action_plan_53(base)
    infra = extract_sidings_rest_houses(base)
    tenders_contracts = extract_tenders_contracts(base, as_of)
    indent_position = extract_indent_position(base, as_of)
    unit_cost = extract_unit_cost(base)
    raw_sources = extract_raw_sources()
    network_map_payload = extract_network_map()
    infra_map_payload = extract_infra_map()

    # Data-quality fix for ioh_poh_records' Division field: backfill from
    # the Cumulative Progress home-division map wherever the source
    # sheet didn't give a clean MYS/SBC/UBL value.
    for r in ioh_poh_records:
        if not r.get('Division'):
            hd = home_div.get(norm(r['Machine']))
            r['Division'] = hd or r.get('DivisionRaw') or 'Unknown'

    p, latest_ex_day = build_base_payload(cum_records, shortfall_records, exception_data, age_profile, as_of)
    p['actionPlan53'] = action_plan_53
    if infra:
        p['infra'] = infra
        log("Infra (Sidings/Rest House) added to payload.")
    else:
        log("WARN: 'infra' key omitted from payload (extraction returned nothing).")
    if tenders_contracts:
        p['tendersContracts'] = tenders_contracts
        log("Tenders & Contracts added to payload.")
    else:
        log("WARN: 'tendersContracts' key omitted from payload (extraction returned nothing).")
    if indent_position:
        p['indentPosition'] = indent_position
        log("Indent Position added to payload.")
    else:
        log("WARN: 'indentPosition' key omitted from payload (extraction returned nothing).")
    if unit_cost:
        p['unitCost'] = unit_cost
        log(f"Unit Cost added to payload ({len(unit_cost['years'])} year(s), latest {unit_cost['latestFy']}).")
    else:
        log("WARN: 'unitCost' key omitted from payload (extraction returned nothing).")
    if raw_sources:
        p['rawSources'] = raw_sources
        log(f"rawSources added to payload ({len(raw_sources)} for-later-use table(s)).")
    if network_map_payload:
        p['networkMap'] = network_map_payload
        log(f"networkMap added to payload ({len(network_map_payload['stations'])} station(s), "
            f"{sum(len(s['machines']) for s in network_map_payload['stations'].values())} machine(s) placed, "
            f"{len(network_map_payload['unmatched'])} unmatched).")
    else:
        log("WARN: 'networkMap' key omitted from payload (see the WARN above; the website shows "
            "its 'map not available' note).")
    map_history = extract_map_history() if network_map_payload else None
    if map_history:
        p['mapHistory'] = map_history
    if infra_map_payload:
        p['infraMap'] = infra_map_payload
        log(f"infraMap added to payload ({len(infra_map_payload['mapStations'])} station(s) placed, "
            f"{len(infra_map_payload['unmappedStations'])} unmapped, "
            f"{len(infra_map_payload['depots'])} sanctioned depot(s)).")
    else:
        log("WARN: 'infraMap' key omitted from payload (see extract_infra_map()'s own WARN above).")

    camping = extract_camping_coaches(network_map_payload)
    if camping:
        p['campingCoaches'] = camping
        log(f"campingCoaches added to payload ({len(camping['coaches'])} coach(es), "
            f"{sum('lat' in c for c in camping['coaches'])} on the map, {len(camping['issues'])} point(s) to check in the sheets).")

    # ---- Sr.DEN rollups (build_srden_and_fixes.py equivalent) ----
    MONTH_ORDER = MONTH_NUM

    def parse_date(d):
        if not d:
            return None
        d = str(d).strip().split(' ')[0]
        try:
            return datetime.datetime.strptime(d, '%d.%m.%Y')
        except Exception:
            return None

    machine_latest = {}
    for r in shortfall_records:
        if not r.get('SrDENKey'):
            continue
        nm = ph.norm_machine(r['Machine'])
        if not nm:
            continue
        nm = ph.canon_machine_alias(nm)
        dt = parse_date(r['Date'])
        sortkey = (MONTH_ORDER.get(r['Month'], 0), dt or datetime.datetime.min)
        if nm not in machine_latest or sortkey > machine_latest[nm][0]:
            machine_latest[nm] = (sortkey, r['SrDENKey'])

    _key_groups = defaultdict(list)
    for nm, (sortkey, k) in machine_latest.items():
        _key_groups[ph.machine_key(nm)].append((nm, sortkey, k))
    _ambiguous_keys = {}
    for key, entries in _key_groups.items():
        if len(entries) < 2:
            continue
        if len({k for _, _, k in entries}) == 1:
            keep_nm = max(entries, key=lambda e: e[1])[0]
            for nm, _, _ in entries:
                if nm != keep_nm:
                    del machine_latest[nm]
        else:
            _ambiguous_keys[key] = entries
    if _ambiguous_keys:
        log(f"WARN: {len(_ambiguous_keys)} machine spelling(s) map to the same machine_key "
            f"but were logged against DIFFERENT Sr.DEN jurisdictions at different times - "
            f"left unmerged, not auto-attributed to either: " +
            "; ".join(f"{key}: " + ", ".join(f"{nm}->{k}" for nm, _, k in entries)
                      for key, entries in _ambiguous_keys.items()))

    machine_to_srden = {k: v[1] for k, v in machine_latest.items()}

    def _unambiguous_fallback(keyfn):
        groups = defaultdict(set)
        for nm, k in machine_to_srden.items():
            groups[keyfn(nm)].add(k)
        return {key: next(iter(ks)) for key, ks in groups.items() if len(ks) == 1}

    machine_to_srden_alnum = _unambiguous_fallback(ph.alnum)
    machine_to_srden_key = _unambiguous_fallback(ph.machine_key_aliased)

    def lookup_srden(machine_name):
        nm = ph.canon_machine_alias(ph.norm_machine(machine_name))
        if nm in machine_to_srden:
            return machine_to_srden[nm]
        a = machine_to_srden_alnum.get(ph.alnum(machine_name))
        if a:
            return a
        return machine_to_srden_key.get(ph.machine_key_aliased(machine_name))

    latest_month = max((r['Month'] for r in shortfall_records if r.get('SrDENKey')),
                        key=lambda m: MONTH_ORDER.get(m, 0), default=None)
    srden_month_cat = defaultdict(Counter)
    srden_machines = defaultdict(set)
    for nm, k in machine_to_srden.items():
        srden_machines[k].add(nm)
    srden_month_machine_cat = defaultdict(lambda: defaultdict(Counter))
    for r in shortfall_records:
        k = r.get('SrDENKey')
        if not k:
            continue
        if r['Month'] == latest_month:
            srden_month_cat[k][r['Category']] += 1
            if r['Category'] != 'Productive Work - Full Progress' and r.get('Machine'):
                srden_month_machine_cat[k][ph.norm_machine(r['Machine'])][r['Category']] += 1

    srden_exceptions = defaultdict(list)
    if latest_ex_day:
        for row in exception_data.get(latest_ex_day, []):
            nm = ph.norm_machine(row['Machine'])
            k = machine_to_srden.get(nm)
            srden_exceptions[k or f"UNMAPPED|{row.get('Division')}"].append(row)

    # ---- progress_fixed: tamping classification + status correction + IOH/POH dates ----
    progress_fixed = []
    for r in cum_records:
        r = dict(r)
        mt = r.get('MachineType')
        # Fixed 18-Nov-2026: TAMPING_INFO is keyed by canonical/display
        # type now (BRM, SBCM, TLE, PCCM, DUO, ...), not the raw sheet
        # prefix (PBR/FRM/SQRS/T/WST) -- disp_type() first, same as
        # MachineTypeDisplay just below, so a PBR/FRM/SQRS/T/WST machine
        # gets its real Tamping classification and full-name note
        # instead of silently falling to the ('Non-Tamping',
        # 'Unclassified') default.
        info = TAMPING_INFO.get(ph.disp_type(mt), ('Non-Tamping', 'Unclassified'))
        r['MachineTypeDisplay'] = ph.disp_type(mt)
        r['TampingCategory'] = info[0]
        r['TampingNote'] = info[1]
        if r.get('Status') == 'Deputed-NWR':
            k = lookup_srden(r['Machine'])
            if k and k.startswith('UBL'):
                r['StatusCorrectedFrom'] = 'Deputed-NWR'
                r['Status'] = 'Active'
                r['CurrentDIV'] = 'UBL'
                r['StatusCorrected'] = True
                r['StatusCorrectionNote'] = ('Cumulative Progress sheet showed Deputed-NWR, but Daily Progress '
                                              'confirms the machine has returned and is working in UBL division '
                                              '- corrected.')
        progress_fixed.append(r)

    # Fixed 24-Nov-2026 per the user: BRM 33 and SBCM 1889 showed an
    # ambiguous "IOH/POH" badge (instead of a specific IOH or POH), no
    # "X of Y days designated" total, and didn't open on click. Root
    # cause: SBCM and BRM are two of the three machine-type prefixes in
    # MACHINE_PREFIX_ALIASES that the Exception Sheet/IOH-POH Planning
    # sheets spell one way (SBCM/BRM/PCTM) while Cumulative Progress
    # still spells the same physical machines the old way (FRM/PBR/PCT)
    # -- e.g. "SBCM 1889" here is "FRM-1889" there. This whole block
    # already had the alias map built (machine_key_aliased, used
    # correctly for the Type tag at machine_type_display_by_key below)
    # but every join in THIS block used the plain, non-aliased
    # machine_key() -- so an SBCM/BRM/PCTM machine's Exception Sheet row
    # could never find its own Cumulative Progress record, and every
    # lookup that depends on that match (the IOH/POH day count below,
    # and the Status/Type reconciliation further down) silently failed
    # for exactly these three machine types, every time, regardless of
    # which day's data this is.
    ioh_poh_live = {}
    if latest_ex_day:
        for row in exception_data.get(latest_ex_day, []):
            if row.get('Category') == 'M/c under IOH/POH':
                ioh_poh_live[ph.machine_key_aliased(row['Machine'])] = row
    for r in progress_fixed:
        if r.get('Status') in ('IOH', 'POH'):
            hit = ioh_poh_live.get(ph.machine_key_aliased(r['Machine']))
            if hit:
                r['IOHPOH_StartDate'] = hit.get('UnderSince')
                r['IOHPOH_ExpectedCompletion'] = hit.get('Tentative')
                r['IOHPOH_DaysUnder'] = hit.get('DaysUnder')
                r['IOHPOH_Location'] = hit.get('Location')

    # ---- Status correction pass 2: stale IOH/POH flags ----
    STALE_IOHPOH_WINDOW_DAYS = 60
    _ioh_poh_by_machine_early = {ph.machine_key_aliased(r['Machine']): r for r in ioh_poh_records}
    for r in progress_fixed:
        if r.get('Status') in ('IOH', 'POH') and ph.machine_key_aliased(r['Machine']) not in ioh_poh_live:
            planning_rec = _ioh_poh_by_machine_early.get(ph.machine_key_aliased(r['Machine']))
            if not planning_rec:
                continue
            key = 'LastPOH_Date' if r['Status'] == 'POH' else 'LastIOH_Date'
            completion_dt = ph.parse_ddmmyyyy(planning_rec.get(key))
            if completion_dt and 0 <= (as_of - completion_dt.date()).days <= STALE_IOHPOH_WINDOW_DAYS:
                old_status = r['Status']
                r['StatusCorrectedFrom'] = old_status
                r['Status'] = 'Active'
                r['CurrentDIV'] = planning_rec.get('Division') or r.get('CurrentDIV')
                r['StatusCorrected'] = True
                r['StatusCorrectionNote'] = (
                    f"Cumulative Progress Status showed {old_status}, but IOH/POH Planning sheet's "
                    f"Last {old_status} Date ({completion_dt.strftime('%d-%b-%Y')}) confirms it completed, "
                    f"and it is absent from today's Exception Sheet - corrected to Active.")
        progress_fixed_item = r  # no-op, keeps loop body non-trivial for readability

    # ---- IOH/POH reconciled: latest Exception Sheet is authoritative ----
    ioh_poh_by_machine = {ph.machine_key_aliased(r['Machine']): r for r in ioh_poh_records}
    cp_iohpoh = {ph.machine_key_aliased(r['Machine']): r for r in cum_records if r['Status'] in ('IOH', 'POH')}
    ex_iohpoh = {ph.machine_key_aliased(row['Machine']): row for row in exception_data.get(latest_ex_day, [])
                 if row.get('Category') == 'M/c under IOH/POH'} if latest_ex_day else {}
    # Added 13-Nov-2026 (mirrors run_pipeline.py's own 13-Nov-2026 addition) so
    # the dashboard's per-machine-type drill-down (openMachineTypeMonthlyDrawer
    # in dashboard_template2.html) can show "which of THIS type's machines are
    # under IOH/POH" by filtering this same list client-side, instead of
    # building a second, possibly-disagreeing IOH/POH computation there. Keyed
    # via machine_key_aliased() (not plain machine_key()) because the
    # Exception Sheet/IOH-POH Planning machine spelling can use a different
    # type prefix than the Cumulative Progress sheet for the same machine
    # (e.g. "SBCM 1889" there vs "FRM-1889" here) - see MACHINE_PREFIX_ALIASES.
    # progress_fixed's own MachineTypeDisplay is reused verbatim so this tag
    # always matches exactly the `type` the chart groups by.
    machine_type_display_by_key = {ph.machine_key_aliased(r['Machine']): r.get('MachineTypeDisplay') for r in progress_fixed}

    def _last_completion(planning_rec, status):
        if not planning_rec:
            return None
        key = 'LastPOH_Date' if status == 'POH' else 'LastIOH_Date'
        return ph.parse_ddmmyyyy(planning_rec.get(key))

    iohpoh_reconciled = []
    iohpoh_stale = []
    iohpoh_cp_only_unconfirmed = []
    for k in sorted(set(cp_iohpoh) | set(ex_iohpoh)):
        cpr, exr = cp_iohpoh.get(k), ex_iohpoh.get(k)
        name = (cpr or {}).get('Machine') or (exr or {}).get('Machine')
        if exr:
            sources = ['Exception Sheet (latest snapshot)'] + (['Cumulative Progress (Status field)'] if cpr else [])
            iohpoh_reconciled.append(dict(
                # Fixed 24-Nov-2026: use exr's own name (e.g. "SBCM 1889"),
                # not `name`, which now that cpr resolves correctly for
                # SBCM/BRM/PCTM machines (see ProgressMachine note below)
                # would otherwise prefer cpr's OLDER alias spelling (e.g.
                # "FRM-1889") -- that's the right internal join key, but
                # the wrong thing to show the user, who reads this straight
                # off the Exception Sheet under its current (SBCM/BRM/
                # PCTM) name.
                Machine=exr.get('Machine'), Status=(cpr or {}).get('Status') or 'IOH/POH',
                Division=(cpr or {}).get('CurrentDIV') or exr.get('Division'),
                StartDate=exr.get('UnderSince'), ExpectedCompletion=exr.get('Tentative'),
                DaysUnder=exr.get('DaysUnder'), Sources=sources,
                Type=machine_type_display_by_key.get(k),
                # Added 24-Nov-2026 (same BRM/SBCM/PCTM alias fix as
                # above): the frontend's own machine lookup in
                # openIohPohDrawer() only tried an exact-name/space-to-
                # hyphen match against progress.machines, which can never
                # bridge "SBCM 1889" (Exception Sheet spelling) to
                # "FRM-1889" (Cumulative Progress spelling, where
                # iohPohDays/iohPohDaysElapsed actually live) -- or any
                # other SBCM/BRM/PCTM machine. cpr['Machine'] is already
                # the correctly-aliased-matched Cumulative Progress
                # record's own name when one was found, so handing it
                # over directly lets the frontend match exactly, with no
                # alias logic of its own needed.
                ProgressMachine=(cpr or {}).get('Machine'),
            ))
            continue
        planning_rec = ioh_poh_by_machine.get(k)
        completion_dt = _last_completion(planning_rec, cpr.get('Status'))
        if completion_dt and 0 <= (as_of - completion_dt.date()).days <= STALE_IOHPOH_WINDOW_DAYS:
            iohpoh_stale.append(dict(
                Machine=name, Status=cpr.get('Status'), Division=cpr.get('CurrentDIV'),
                CompletionDate=completion_dt.strftime('%d.%m.%Y'),
                Note=(f"Cumulative Progress Status still shows {cpr.get('Status')}, but IOH/POH Planning "
                      f"sheet's Last {cpr.get('Status')} Date is {completion_dt.strftime('%d-%b-%Y')} "
                      f"(on/before as-of {as_of.strftime('%d-%b-%Y')}) and it is absent from today's "
                      f"Exception Sheet - treated as completed, excluded from the live IOH/POH list."),
            ))
            continue
        iohpoh_cp_only_unconfirmed.append(dict(
            Machine=name, Status=cpr.get('Status'), Division=cpr.get('CurrentDIV'),
            Note=(f"Cumulative Progress Status shows {cpr.get('Status')}, but the machine is not in "
                  f"today's ({as_of.strftime('%d-%b-%Y')}) Exception Sheet and there is no IOH/POH "
                  f"Planning completion date confirming it finished. The Exception Sheet is authoritative "
                  f"for 'currently under IOH/POH', so this machine is excluded from that list/count until "
                  f"it either reappears in the Exception Sheet or shows a completion date."),
        ))
    iohpoh_reconciled.sort(key=lambda r: r['Machine'] or '')
    iohpoh_stale.sort(key=lambda r: r['Machine'] or '')
    iohpoh_cp_only_unconfirmed.sort(key=lambda r: r['Machine'] or '')

    # ---- Sr.DEN messages (longest-pending-first) ----
    def fmt_list(items, n=3):
        return ', '.join(items[:n]) + (f' +{len(items)-n} more' if len(items) > n else '')

    srden_bundle = {}
    for k in sorted(srden_month_cat.keys()):
        cats = srden_month_cat[k]
        top_cats = sorted(cats.items(), key=lambda x: -x[1])[:5]
        n_machines = len(srden_machines.get(k, []))
        exc_rows = srden_exceptions.get(k, [])
        exc_by_type_rows = defaultdict(list)
        for row in exc_rows:
            t, label = ph.classify_exc_category(row['Category'])
            exc_by_type_rows[label].append(row)
        for label in exc_by_type_rows:
            exc_by_type_rows[label].sort(key=lambda r: -(r.get('DaysUnder') or 0))
        label_order = sorted(exc_by_type_rows.keys(),
                              key=lambda lbl: -max((r.get('DaysUnder') or 0) for r in exc_by_type_rows[lbl]))
        exc_by_type = {lbl: [r['Machine'] for r in rows] for lbl, rows in exc_by_type_rows.items()}

        div, code = k.split(' Sr.DEN/')
        lines = [f"*Track Machine Update — {k} — {as_of.strftime('%d-%b-%Y')}*",
                 f"({n_machines} machines working in this jurisdiction)", ""]
        if exc_by_type_rows:
            lines.append("*Machines needing your attention today (longest-pending first):*")
            for label in label_order:
                rows = exc_by_type_rows[label]
                lines.append(f"- {label}:")
                for r in rows:
                    days = r.get('DaysUnder')
                    days_txt = f"{days}d" if isinstance(days, (int, float)) else "—"
                    where = r.get('Location') or r.get('Division') or ''
                    lines.append(f"    • {r['Machine']} — {days_txt} pending" + (f" ({where})" if where else ""))
            lines.append("")
        machine_cats = srden_month_machine_cat.get(k, {})
        machine_shortfalls = sorted(machine_cats.items(), key=lambda kv: -sum(kv[1].values()))
        open_exc_machines = {ph.norm_machine(r['Machine']) for r in exc_rows}
        message_shortfalls = [(m, c) for m, c in machine_shortfalls if m in open_exc_machines]
        if message_shortfalls:
            lines.append(f"*Machines with shortfall reasons this month ({latest_month}), open exceptions only:*")
            for machine, cat_counter in message_shortfalls:
                cat_txt = ', '.join(f"{cat} ({cnt}x)" for cat, cnt in sorted(cat_counter.items(), key=lambda x: -x[1]))
                lines.append(f"    • {machine} — {cat_txt}")
            lines.append("")
        asks = []
        if any('Line Clear' in l or 'Block' in l for l in exc_by_type):
            asks.append('please expedite line clear / block sanction for the machines flagged above')
        if any('Failure' in l or 'Repair' in l for l in exc_by_type):
            asks.append('please arrange local maintenance support for machines under repair')
        longest = None
        if exc_by_type_rows:
            all_rows = [r for rows in exc_by_type_rows.values() for r in rows]
            longest = max(all_rows, key=lambda r: (r.get('DaysUnder') or 0))
        if longest and (longest.get('DaysUnder') or 0) >= 20:
            asks.append(f"{longest['Machine']} has been pending {longest.get('DaysUnder')} days — please prioritise this one first")
        if not asks:
            asks.append('no critical blockers today — request continued block support to sustain progress')
        lines.append("*Request:* " + '; '.join(asks) + '.')
        lines.append("")
        lines.append("— Dy.CE/TM, SWR")

        sf_lines = [f"*Shortfall Flag — {k} — {latest_month} {as_of.year}*", ""]
        if message_shortfalls:
            sf_lines.append("*Machine-wise shortfall reasons this month, open exceptions only:*")
            for machine, cat_counter in message_shortfalls:
                cat_txt = ', '.join(f"{cat} ({cnt}x)" for cat, cnt in sorted(cat_counter.items(), key=lambda x: -x[1]))
                sf_lines.append(f"    • {machine} — {cat_txt}")
            sf_lines.append("")
            worst_machine, worst_cats = message_shortfalls[0]
            worst_cat_name = sorted(worst_cats.items(), key=lambda x: -x[1])[0][0]
            sf_lines.append(f"*Request:* please review {worst_machine} ({worst_cat_name}) and the other machines "
                             f"above with the concerned section engineers before the next planning cycle.")
        else:
            sf_lines.append("No open-exception machines in this jurisdiction have a shortfall entry logged this month.")
            sf_lines.append("")
            sf_lines.append("*Request:* none — keep up the current block-utilisation discipline.")
        sf_lines.append("")
        sf_lines.append("— Dy.CE/TM, SWR")

        srden_bundle[k] = dict(key=k, division=div, code=code, machineCount=n_machines,
                                machines=sorted(srden_machines.get(k, [])), topCategories=top_cats,
                                exceptionsByType={lbl: sorted(set(m)) for lbl, m in exc_by_type.items()},
                                exceptionRows={lbl: exc_by_type_rows[lbl] for lbl in label_order},
                                machineShortfalls=[[m, sorted(c.items(), key=lambda x: -x[1])] for m, c in machine_shortfalls],
                                longestPending=longest, message='\n'.join(lines),
                                shortfallMessage='\n'.join(sf_lines))

    # ---- Reason-for-Shortfall tab: Sr.DEN-wise aggregates, full period + last 7 days ----
    dated_sf = [(r, ph.parse_ddmmyyyy(r.get('Date'))) for r in shortfall_records if r.get('SrDENKey')]
    dated_sf = [(r, dt) for r, dt in dated_sf if dt]
    max_sf_date = max((dt for _, dt in dated_sf), default=None)

    srden_cat_full = defaultdict(Counter)
    srden_machine_cat_full = defaultdict(lambda: defaultdict(Counter))
    for r in shortfall_records:
        k = r.get('SrDENKey')
        if not k:
            continue
        srden_cat_full[k][r['Category']] += 1
        if r['Category'] != 'Productive Work - Full Progress' and r.get('Machine'):
            srden_machine_cat_full[k][ph.norm_machine(r['Machine'])][r['Category']] += 1

    last7_start = last7_end = None
    srden_cat_last7 = defaultdict(Counter)
    srden_machine_cat_last7 = defaultdict(lambda: defaultdict(Counter))
    if max_sf_date:
        last7_end = max_sf_date.date()
        last7_start = last7_end - datetime.timedelta(days=6)
        for r, dt in dated_sf:
            if last7_start <= dt.date() <= last7_end:
                k = r['SrDENKey']
                srden_cat_last7[k][r['Category']] += 1
                if r['Category'] != 'Productive Work - Full Progress' and r.get('Machine'):
                    srden_machine_cat_last7[k][ph.norm_machine(r['Machine'])][r['Category']] += 1

    shortfall_by_srden_cat = {k: dict(c) for k, c in srden_cat_full.items()}
    shortfall_by_srden_machine_cat = {
        k: {m: dict(c) for m, c in mc.items()} for k, mc in srden_machine_cat_full.items()
    }
    shortfall_last7 = dict(
        startDate=last7_start.strftime('%d-%b-%Y') if last7_start else None,
        endDate=last7_end.strftime('%d-%b-%Y') if last7_end else None,
        bySrdenCat={k: dict(c) for k, c in srden_cat_last7.items()},
        bySrdenMachineCat={k: {m: dict(c) for m, c in mc.items()} for k, mc in srden_machine_cat_last7.items()},
    )

    # ---- progress.machines rebuild (v2 step) ----
    new_machines = []
    for r in progress_fixed:
        nm = dict(
            type=r.get('MachineTypeDisplay') or r.get('MachineType'), origType=r.get('MachineType'),
            machine=r['Machine'],
            div=(r.get('CurrentDIV') if r.get('CurrentDIV') in ('MYS', 'SBC', 'UBL') else r.get('HomeDivision')),
            homeDiv=r.get('HomeDivision'), workingAt=r.get('CurrentDIV'), status=r.get('Status'),
            statusCorrected=bool(r.get('StatusCorrected')), statusNote=r.get('StatusCorrectionNote'),
            unit=r.get('Unit'), annualTarget=r.get('AnnualTarget'), targetMonth=r.get('TargetPerMonth'),
            targetToDate=r.get('ProportionateTarget'), actualToDate=r.get('ActualProg'), pct=r.get('PctProg'),
            tamping=r.get('TampingCategory'), tampingNote=r.get('TampingNote'),
            # Added 18-Nov-2026 per the user: "when we go to any machine
            # chart, you can write the full form of the machine at the
            # top" - ph.MTYPE_FULL_NAME is keyed by the same display type
            # code as `type` above, so this is never out of step with it.
            typeFullName=ph.MTYPE_FULL_NAME.get(r.get('MachineTypeDisplay') or r.get('MachineType')),
            iohPohStart=r.get('IOHPOH_StartDate'), iohPohExpected=r.get('IOHPOH_ExpectedCompletion'),
            iohPohDays=None, iohPohDaysUnderSrc=r.get('IOHPOH_DaysUnder'), iohPohLocation=r.get('IOHPOH_Location'),
            srden=machine_to_srden.get(ph.norm_machine(r['Machine'])),
            secondary=_secondary_dict(r.get('Secondary')),
        )
        for abbr in MONTH_ABBR:
            nm[abbr.lower()] = r.get(abbr)
        new_machines.append(nm)
    p['progress']['machines'] = new_machines
    p['progress']['tampingRollup'] = dict(Counter(m['tamping'] for m in new_machines))

    # ---- Monthly Machine sheet: per-machine day-by-day log (added
    # 18-Nov-2026 per the user: "there is one monthly machine progress
    # sheet also, which we already have taken in Supabase... connected
    # with the monthly progress sheet") -- feeds the Network Map popup's
    # "last team's progress" (just the most recent day) and the machine
    # detail drawer's "last 15 days" day-by-day breakdown. _cached_payload
    # means this never re-fetches monthly_machine even though
    # extract_raw_sources() above already fetched it for rawSources.
    # Not every machine has a row here -- MDU/RBMV/UNI/RMV aren't tracked
    # in this sheet at all (confirmed against live data) -- so dailyLog
    # is simply [] for those, which the frontend treats as "no data for
    # this machine", not an error.
    try:
        mm_by_machine = monthly_machine.extract_monthly_machine_by_machine(_cached_payload(monthly_machine))
    except Exception as e:
        log(f"WARN: monthly_machine_by_machine fetch/extract failed ({e}) - "
            f"m.dailyLog will be [] for every machine this run.")
        mm_by_machine = {}
    for m in p['progress']['machines']:
        m['dailyLog'] = mm_by_machine.get(ph.machine_key_aliased(ph.norm_machine(m['machine'])), [])
        m['dailyLogUnit'] = daily_log_unit(m.get('unit'), m['dailyLog'])

    # ---- IOH/POH days-elapsed AND days-designated (added 13-Nov-2026 per
    # The user: "add an IOH/POH remark at the bottom of this chart... you're
    # showing it as zero... take it directly from the exception sheet").
    # Mirrors run_pipeline.py's own 28-Sep-2026 fix exactly: this used to
    # leave iohPohDays hardcoded to None and never set iohPohDaysElapsed at
    # all, so dashboard_template2.html's machineRowHtml()/
    # openMachineDetailDrawer() (which already read m.iohPohDaysElapsed/
    # m.iohPohDays) always rendered the "— of — days" placeholder. Both
    # iohPohStart (UnderSince) and iohPohExpected (Tentative) already come
    # straight from the Exception Sheet (exception_reports table) via the
    # IOHPOH_StartDate/IOHPOH_ExpectedCompletion fields set in the
    # progress_fixed pass above -- designated days = expected-completion
    # date minus start date, exactly as the Exception Sheet's own
    # Since/Tentative columns define it (same machines the user named:
    # BCM-351/400, Duomatic-090, UTV-02 all carry UnderSince/Tentative there).
    for m in p['progress']['machines']:
        if m.get('iohPohStart'):
            dt = ph.parse_ddmmyyyy(m['iohPohStart'])
            if dt:
                m['iohPohDaysElapsed'] = (datetime.datetime.combine(as_of, datetime.time()) - dt).days
                exp = ph.parse_ddmmyyyy(m.get('iohPohExpected'))
                if exp:
                    # Fixed 18-Nov-2026 per the user: "if the number of days
                    # designated is 105, you are showing it as 104" --
                    # (exp - dt).days is an EXCLUSIVE day count (just the
                    # gap between the two dates); TMM/IRTMM's "days
                    # designated" counts both the start day and the end
                    # day as whole days under IOH/POH, so it is inclusive
                    # of both endpoints -- one more than the plain
                    # subtraction (confirmed against BCM-351: 29-Sep-2026
                    # to 11-Jan-2027 is 104 days apart, but 105 designated
                    # days inclusive).
                    m['iohPohTotalSpan'] = (exp - dt).days + 1
                    m['iohPohDays'] = m['iohPohTotalSpan']  # designated days = target date - start date (TMM/IRTMM)

    # ---- Unit Cost enrichment ----
    if p.get('unitCost'):
        progress_idx = {ph.machine_key_aliased(ph.norm_machine(m['machine'])): m for m in new_machines}
        fy_years = p['unitCost']['years']
        fy_order = sorted(fy_years.keys())
        for i, fy_label in enumerate(fy_order):
            year_block = fy_years[fy_label]
            prev_block = fy_years[fy_order[i - 1]] if i > 0 else None
            prev_by_key = {m['machineKey']: m for m in prev_block['machines']} if prev_block else {}
            type_rollup = defaultdict(lambda: dict(count=0, totalDailyCost=0.0, totalUnitCost=0.0,
                                                     unitCostCount=0, totalInitialCost=0.0))
            for rec in year_block['machines']:
                pm = progress_idx.get(rec['machineKey'])
                rec['unit'] = ph.norm_unit(pm.get('unit')) if pm else None
                rec['type'] = ph.disp_type(pm.get('type') or ph.mtype_of(rec['machine'])) if pm else ph.disp_type(ph.mtype_of(rec['machine']))
                rec['div'] = pm.get('div') if pm else None
                rec['status'] = pm.get('status') if pm else None
                rec['matchedToFleet'] = pm is not None
                prev = prev_by_key.get(rec['machineKey'])
                if prev and isinstance(prev.get('unitCost'), (int, float)) and isinstance(rec.get('unitCost'), (int, float)) and prev['unitCost']:
                    rec['prevUnitCost'] = prev['unitCost']
                    rec['unitCostChangePct'] = round((rec['unitCost'] - prev['unitCost']) / prev['unitCost'] * 100, 1)
                if prev and isinstance(prev.get('dailyCost'), (int, float)) and isinstance(rec.get('dailyCost'), (int, float)) and prev['dailyCost']:
                    rec['prevDailyCost'] = prev['dailyCost']
                    rec['dailyCostChangePct'] = round((rec['dailyCost'] - prev['dailyCost']) / prev['dailyCost'] * 100, 1)
                t = rec['type'] or 'Other'
                tr = type_rollup[t]
                tr['count'] += 1
                if isinstance(rec.get('dailyCost'), (int, float)):
                    tr['totalDailyCost'] += rec['dailyCost']
                if isinstance(rec.get('unitCost'), (int, float)):
                    tr['totalUnitCost'] += rec['unitCost']
                    tr['unitCostCount'] += 1
                if isinstance(rec.get('initialCost'), (int, float)):
                    tr['totalInitialCost'] += rec['initialCost']
            by_type = []
            for t, tr in sorted(type_rollup.items()):
                by_type.append(dict(
                    type=t, count=tr['count'],
                    avgDailyCost=round(tr['totalDailyCost'] / tr['count'], 2) if tr['count'] else 0,
                    avgUnitCost=round(tr['totalUnitCost'] / tr['unitCostCount'], 2) if tr['unitCostCount'] else None,
                    totalInitialCost=round(tr['totalInitialCost'], 2),
                ))
            year_block['byType'] = by_type
            all_daily = [m['dailyCost'] for m in year_block['machines'] if isinstance(m.get('dailyCost'), (int, float))]
            all_unit = [m['unitCost'] for m in year_block['machines'] if isinstance(m.get('unitCost'), (int, float))]
            year_block['kpi'] = dict(
                machineCount=len(year_block['machines']),
                totalDailyCost=round(sum(all_daily), 2) if all_daily else 0,
                avgDailyCost=round(sum(all_daily) / len(all_daily), 2) if all_daily else 0,
                avgUnitCost=round(sum(all_unit) / len(all_unit), 2) if all_unit else 0,
                costliestMachine=(max(year_block['machines'], key=lambda m: m.get('unitCost') or 0)['machine']
                                   if year_block['machines'] else None),
                costliestUnitCost=(max((m.get('unitCost') or 0) for m in year_block['machines'])
                                    if year_block['machines'] else 0),
            )

    for row in p['exceptions']['latest']:
        bucket, clean_label = ph.classify_exc_category(row['Category'])
        row['Type'] = bucket
        row['CategoryLabel'] = clean_label
        row['SrDEN'] = machine_to_srden.get(ph.norm_machine(row['Machine']))
    p['exceptions']['iohPohReconciled'] = iohpoh_reconciled
    p['exceptions']['iohPohReconciledCount'] = len(iohpoh_reconciled)
    p['exceptions']['iohPohStale'] = iohpoh_stale
    p['exceptions']['iohPohStaleCount'] = len(iohpoh_stale)
    p['exceptions']['iohPohCpOnlyUnconfirmed'] = iohpoh_cp_only_unconfirmed
    p['exceptions']['iohPohCpOnlyUnconfirmedCount'] = len(iohpoh_cp_only_unconfirmed)
    commissioning_rows = [r for r in p['exceptions']['latest'] if r['Type'] == 'commissioning']
    longest_iohpoh = max([r for r in p['exceptions']['latest'] if r['Type'] == 'iohpoh'],
                          key=lambda r: r.get('DaysUnder') or 0, default=None)
    longest_commissioning = max(commissioning_rows, key=lambda r: r.get('DaysUnder') or 0, default=None)
    p['exceptions']['longestIohPoh'] = longest_iohpoh
    p['exceptions']['longestCommissioning'] = longest_commissioning

    p['shortfall']['srdenBundle'] = srden_bundle
    p['shortfall']['bySrdenCat'] = shortfall_by_srden_cat
    p['shortfall']['bySrdenMachineCat'] = shortfall_by_srden_machine_cat
    p['shortfall']['last7'] = shortfall_last7

    overdue = []
    for r in ioh_poh_records:
        nd_ioh, nd_poh = r.get('NextDueIOH_Months'), r.get('NextDuePOH_Months')
        is_overdue_ioh = isinstance(nd_ioh, (int, float)) and nd_ioh < 0
        is_overdue_poh = isinstance(nd_poh, (int, float)) and nd_poh < 0
        if not (is_overdue_ioh or is_overdue_poh):
            continue
        mt = re.match(r'[A-Za-z]+', r['Machine'].replace(' ', '').replace('-', ''))
        typecode = mt.group(0).upper() if mt else ''
        # Fixed 18-Nov-2026: disp_type() first (same merge as the `type`
        # field just below), since TAMPING_INFO no longer has its own
        # PBR/FRM/SQRS/T/WST entries.
        tamping = TAMPING_INFO.get(ph.disp_type(typecode), ('Non-Tamping', ''))[0]
        overdue.append(dict(machine=r['Machine'], division=r['Division'], type=ph.disp_type(typecode), tamping=tamping,
                             commission=r['Commission'],
                             overdueIOHMonths=round(nd_ioh, 1) if is_overdue_ioh else None,
                             overduePOHMonths=round(nd_poh, 1) if is_overdue_poh else None,
                             lastIOHDate=r['LastIOH_Date'], lastPOHDate=r['LastPOH_Date'], remark=r['Remark']))
    overdue.sort(key=lambda x: min(x['overdueIOHMonths'] or 0, x['overduePOHMonths'] or 0))
    p['fleet']['iohPohOverdue'] = overdue
    p['fleet']['iohPohOverdueCount'] = len(overdue)
    p['fleet']['iohPohTotalTracked'] = len(ioh_poh_records)

    for r in progress_fixed:
        old = r.get('StatusCorrectedFrom')
        if not old:
            continue
        p['meta']['statusCounts']['Active'] = p['meta']['statusCounts'].get('Active', 0) + 1
        p['meta']['statusCounts'][old] = p['meta']['statusCounts'].get(old, 0) - 1
        if p['meta']['statusCounts'][old] <= 0:
            p['meta']['statusCounts'].pop(old, None)
    p['meta']['iohPohReconciledCount'] = len(iohpoh_reconciled)
    p['meta']['iohPohOverdueCount'] = len(overdue)
    p['meta']['iohPohStaleCount'] = len(iohpoh_stale)

    # ---- v3: age enrichment + catMachine/catDivMachine drilldowns + merged mtypeRollup ----
    # Fixed 18-Nov-2026 per the user ("the machine details are utilized
    # elsewhere also, in age profile and all -- you connect it there
    # also"): this join used to be plain norm_machine(), which only
    # normalizes whitespace/dashes, not the FRM/SBCM or PBR/BRM type
    # aliasing -- so a machine listed as "BRM 04" in the Age Profile
    # sheet but "PBR 04" in Cumulative Progress (or vice versa) silently
    # never got an age/commissioning-date attached, exactly the same
    # cross-sheet mismatch as the home_div fix in swr_machine_details.py.
    # machine_key_aliased() (already proven for the Sr.DEN and Unit Cost
    # joins) fixes this the same way: both spellings key identically.
    # Two machines are called T-28: machine_history.key_of() keeps them apart (25-Dec-2026).
    age_by_machine = {machine_history.key_of(ph.norm_machine(a['Machine'])): a for a in age_profile}
    for m in p['progress']['machines']:
        a = age_by_machine.get(machine_history.key_of(ph.norm_machine(m['machine'])))
        if a:
            m['age'] = a['AgeYears']
            m['ageBucket'] = ('0-10 yrs' if (a['AgeYears'] or 0) <= 10 else
                               '11-20 yrs' if (a['AgeYears'] or 0) <= 20 else
                               '21-30 yrs' if (a['AgeYears'] or 0) <= 30 else '30+ yrs') if a['AgeYears'] is not None else None
            m['commissionDate'] = a['CommissioningDate']

    cat_div_machine = defaultdict(lambda: defaultdict(Counter))
    cat_mtype_machine = defaultdict(lambda: defaultdict(Counter))
    cat_machine = defaultdict(Counter)
    for r in shortfall_records:
        cat, div, mach = r.get('Category'), r.get('Division'), r.get('Machine')
        if not cat or not mach:
            continue
        cat_machine[cat][mach] += 1
        if div in ('MYS', 'SBC', 'UBL'):
            cat_div_machine[cat][div][mach] += 1
        cat_mtype_machine[cat][ph.disp_type(ph.mtype_of(mach))][mach] += 1
    p['shortfall']['catMachine'] = {cat: sorted(ctr.items(), key=lambda x: -x[1])[:12] for cat, ctr in cat_machine.items()}
    p['shortfall']['catDivMachine'] = {
        cat: {div: sorted(ctr.items(), key=lambda x: -x[1])[:10] for div, ctr in divs.items()}
        for cat, divs in cat_div_machine.items()
    }
    p['shortfall']['catMtypeMachine'] = {
        cat: {mt: sorted(ctr.items(), key=lambda x: -x[1])[:15] for mt, ctr in types.items()}
        for cat, types in cat_mtype_machine.items()
    }

    by_type = defaultdict(lambda: dict(count=0, annualTarget=0.0, targetToDate=0.0, actualToDate=0.0))
    for m in p['progress']['machines']:
        t = m['type']
        d = by_type[t]
        d['count'] += 1
        d['annualTarget'] += (m.get('annualTarget') or 0)
        d['targetToDate'] += (m.get('targetToDate') or 0)
        d['actualToDate'] += (m.get('actualToDate') or 0)
    new_mtype_rollup = []
    for t, d in sorted(by_type.items()):
        pct = (d['actualToDate'] / d['targetToDate']) if d['targetToDate'] else 0
        new_mtype_rollup.append(dict(type=t, count=d['count'], annualTarget=round(d['annualTarget'], 1),
                                      targetToDate=round(d['targetToDate'], 1), actualToDate=round(d['actualToDate'], 1),
                                      pct=round(pct, 4),
                                      # Added 18-Nov-2026 per the user: "for
                                      # the group of machines, you also
                                      # give the proper full form of the
                                      # machine at the top" - this is the
                                      # row a machine-type group's own
                                      # page (e.g. "BCM - Progress vs
                                      # Target") is built from.
                                      fullName=ph.MTYPE_FULL_NAME.get(t)))
    by_type_secondary = defaultdict(lambda: dict(count=0, annualTarget=0.0, targetToDate=0.0, actualToDate=0.0, unit=None))
    for m in p['progress']['machines']:
        sec = m.get('secondary')
        if not sec:
            continue
        t = f"{m['type']} ({sec['unit']})"
        d = by_type_secondary[t]
        d['count'] += 1
        d['annualTarget'] += (sec.get('annualTarget') or 0)
        d['targetToDate'] += (sec.get('targetToDate') or 0)
        d['actualToDate'] += (sec.get('actualToDate') or 0)
        d['unit'] = sec.get('unit')
    for t, d in sorted(by_type_secondary.items()):
        pct = (d['actualToDate'] / d['targetToDate']) if d['targetToDate'] else 0
        new_mtype_rollup.append(dict(type=t, count=d['count'], annualTarget=round(d['annualTarget'], 1),
                                      targetToDate=round(d['targetToDate'], 1), actualToDate=round(d['actualToDate'], 1),
                                      pct=round(pct, 4), unit=d['unit'], isSecondaryMetric=True))
    if by_type_secondary:
        log(f"mtypeRollup (v3 rebuild): re-attached {len(by_type_secondary)} secondary-unit pseudo-type "
            f"row(s): {', '.join(sorted(by_type_secondary))}")
    p['progress']['mtypeRollup'] = new_mtype_rollup
    # Added 18-Nov-2026: the full canonical-type-code -> full-name table
    # itself, exposed generically (same pattern as network_map's own
    # catMeta/divColor/divName static reference tables) so any other spot
    # in the template that needs a type's full form can read it straight
    # off the payload without depending on a specific machine/rollup row
    # happening to carry it.
    p['progress']['typeFullNames'] = ph.MTYPE_FULL_NAME

    # ---- v4: Sr.DEN fuzzy attach + double-shift roster ----
    # Fixed 14-Nov-2026: lookup_srden() above is built entirely from
    # shortfall_records, which is always [] (Task #53, still open) -- so it
    # could never actually find anything before this round. The new,
    # deliberately narrower daily_progress_srden live sync (Sr.DEN only,
    # per the user's explicit choice) is checked as a second, independent
    # fallback here, keyed by machine_key_aliased -- the same real source
    # (Daily Progress) run_pipeline.py's local-file pipeline has always
    # pulled Sr.DEN from, just reached via Supabase instead of a workbook.
    daily_progress_srden_lookup = daily_progress_srden_live.get('srden') or {}
    for m in p['progress']['machines']:
        if not m.get('srden'):
            hit = lookup_srden(m['machine'])
            if hit:
                m['srden'] = hit
        if not m.get('srden'):
            hit2 = daily_progress_srden_lookup.get(ph.machine_key_aliased(ph.norm_machine(m['machine'])))
            if hit2:
                m['srden'] = hit2
    machine_idx = {ph.alnum(m['machine']): m for m in p['progress']['machines']}

    for r in ds_records:
        r['srdenKey'] = canon_ds_srden(r.get('div'), r.get('srden'))
        hit = machine_idx.get(ph.alnum(r.get('machine') or ''))
        r['machineType'] = hit['type'] if hit else None

    over12 = [r for r in ds_records if r.get('over12h')]
    by_machine = defaultdict(list)
    for r in ds_records:
        if r.get('machine'):
            by_machine[r['machine']].append(r)
    machine_rollup = []
    for mc, recs in by_machine.items():
        durations = [r['durationHours'] for r in recs if r.get('durationHours') is not None]
        machine_rollup.append(dict(machine=mc, days=len(set(r['date'] for r in recs)), shifts=len(recs),
                                    maxDurationHours=max(durations) if durations else None,
                                    over12hCount=sum(1 for r in recs if r.get('over12h')),
                                    div=next((r['div'] for r in recs if r.get('div')), None),
                                    srdenKey=next((r['srdenKey'] for r in recs if r.get('srdenKey')), None),
                                    machineType=next((r['machineType'] for r in recs if r.get('machineType')), None)))
    machine_rollup.sort(key=lambda x: -x['days'])

    srden_over12 = defaultdict(list)
    for r in over12:
        if r.get('srdenKey'):
            srden_over12[r['srdenKey']].append(r)
    srden_ds_messages = {}
    for key, recs in srden_over12.items():
        recs_sorted = sorted(recs, key=lambda r: -(r['durationHours'] or 0))
        lines = [f"*Double-Shift Alert — {key} — {as_of.strftime('%d-%b-%Y')}*",
                 f"({len(recs_sorted)} shift(s) exceeded 12 hours — staff fatigue risk)", ""]
        for r in recs_sorted[:15]:
            lines.append(f"- {r['machine']} | {r['shift']} shift on {r['date']} | on-duty {r['durationHours']}h "
                          f"(started {r.get('started_raw')}, back at siding {r.get('arrived_raw')})")
        lines += ["", "*Request:* please review shift planning/relief arrangements for the machines above.", "",
                  "— Dy.CE/TM, SWR"]
        srden_ds_messages[key] = "\n".join(lines)

    p['fleet']['doubleShift'] = dict(records=ds_records, machineRollup=machine_rollup,
                                      over12hRecords=sorted(over12, key=lambda r: -(r['durationHours'] or 0)),
                                      over12hCount=len(over12), totalShifts=len(ds_records),
                                      daysCovered=len(sorted(set(r['date'] for r in ds_records if r['date']))),
                                      srdenMessages=srden_ds_messages)

    # ---- YoY comparison ----
    # 18-Nov-2026 fix: this used to hardcode ['apr'..'sep'] on the current-
    # year side (in three separate places) while the prior-year side
    # (extract_prior_year_by_type's own month_sum) summed the FULL 12-month
    # FY -- so the "same period" comparison wasn't actually comparing the
    # same period once the live sheet had real data past September, and it
    # never caught up as the sheet kept filling in. Both sides now use the
    # same dynamically-derived "Apr through however far the Cumulative
    # Progress sheet's own ProportionateTarget actually reaches" window
    # (_elapsed_fy_months, mirroring meta.periodCovered's own logic), so
    # the comparison -- and its label -- grows with the sheet instead of
    # staying pinned to September.
    _yoy_fy_year = as_of.year if as_of.month >= 4 else as_of.year - 1
    _yoy_cum_as_of = _cum_as_of_date(cum_records, _yoy_fy_year)
    elapsed_months, yoy_period_phrase = _elapsed_fy_months(_yoy_cum_as_of, _yoy_fy_year)
    # Package B, 13-Dec-2026 (decision 4): compare the same
    # COMPLETED months on both sides. _elapsed_fy_months() above includes
    # the month the sheet's target has only just reached (e.g. December
    # when the target runs to 30 Nov), so last year's side summed Apr-Dec
    # while this year's December was still empty -- every YoY figure was
    # understated. progress_metrics.period_info() reads the sheet title
    # ('up to November-2026', 'up to 8th December-2026') and keeps only the
    # months fully covered; the old helper stays as the fallback.
    _yoy_prior_label = _yoy_current_label = None
    try:
        _cum_years = (_cached_payload(cumulative_progress) or {}).get('years') or {}
        _cur_title = (_cum_years.get(max(_cum_years)) or {}).get('title') if _cum_years else None
        _pinfo = progress_metrics.period_info(_cur_title, _yoy_cum_as_of, _yoy_fy_year)
        if _pinfo['completed']:
            elapsed_months = _pinfo['completed']
            yoy_period_phrase = _pinfo['completedLabel']
            _yoy_prior_label = progress_metrics.window_label(elapsed_months, _yoy_fy_year - 1)
            _yoy_current_label = progress_metrics.window_label(elapsed_months, _yoy_fy_year)
    except Exception as e:
        log(f"WARN: YoY completed-month window not derived ({e}) - using the previous window.")
    elapsed_months_lower = [a.lower() for a in elapsed_months]
    prior_by_type, prior_total, prior_by_machine, prior_by_type_secondary, prior_by_machine_secondary = \
        extract_prior_year_by_type(base, months=elapsed_months)
    if prior_by_type is not None:
        cur_by_type = defaultdict(float)
        cur_total = 0.0
        cur_by_type_secondary = defaultdict(float)
        cur_by_machine_secondary = {}
        for m in p['progress']['machines']:
            s = sum((m.get(k) if isinstance(m.get(k), (int, float)) else 0) for k in
                    elapsed_months_lower)
            cur_by_type[m['type']] += s
            cur_total += s
            sec = m.get('secondary')
            if sec:
                ss = sum((sec.get(k) if isinstance(sec.get(k), (int, float)) else 0) for k in
                         elapsed_months_lower)
                t = f"{m['type']} ({sec['unit']})"
                cur_by_type_secondary[t] += ss
                cur_by_machine_secondary[f"{ph.machine_key(m['machine'])}|{sec['unit']}"] = ss
        types = sorted(set(list(prior_by_type.keys()) + list(cur_by_type.keys())))
        yoy_by_type = []
        for t in types:
            pv, cv = round(prior_by_type.get(t, 0), 2), round(cur_by_type.get(t, 0), 2)
            delta = round(cv - pv, 2)
            pct = round((cv - pv) / pv * 100, 1) if pv else None
            yoy_by_type.append(dict(type=t, priorYear=pv, currentYear=cv, delta=delta, pctChange=pct))

        sec_types = sorted(set(list((prior_by_type_secondary or {}).keys()) + list(cur_by_type_secondary.keys())))
        for t in sec_types:
            pv = round((prior_by_type_secondary or {}).get(t, 0), 2)
            cv = round(cur_by_type_secondary.get(t, 0), 2)
            delta = round(cv - pv, 2)
            pct = round((cv - pv) / pv * 100, 1) if pv else None
            unit = t[t.rfind('(') + 1:-1] if '(' in t else None
            yoy_by_type.append(dict(type=t, unit=unit, isSecondaryMetric=True,
                                     priorYear=pv, currentYear=cv, delta=delta, pctChange=pct))

        yoy_by_machine = []
        if prior_by_machine is not None:
            for m in p['progress']['machines']:
                cv = sum((m.get(k) if isinstance(m.get(k), (int, float)) else 0) for k in
                         elapsed_months_lower)
                pv = prior_by_machine.get(ph.machine_key(m['machine']))
                pv = round(pv, 2) if pv is not None else 0.0
                cv = round(cv, 2)
                delta = round(cv - pv, 2)
                pct = round((cv - pv) / pv * 100, 1) if pv else None
                yoy_by_machine.append(dict(machine=m['machine'], type=m['type'], div=m['div'],
                                            priorYear=pv, currentYear=cv, delta=delta, pctChange=pct))
                sec = m.get('secondary')
                if sec:
                    key = f"{ph.machine_key(m['machine'])}|{sec['unit']}"
                    spv = (prior_by_machine_secondary or {}).get(key)
                    spv = round(spv, 2) if spv is not None else 0.0
                    scv = round(cur_by_machine_secondary.get(key, 0), 2)
                    sdelta = round(scv - spv, 2)
                    spct = round((scv - spv) / spv * 100, 1) if spv else None
                    yoy_by_machine.append(dict(machine=f"{m['machine']} ({sec['unit']})",
                                                type=f"{m['type']} ({sec['unit']})", unit=sec['unit'],
                                                isSecondaryMetric=True, baseMachine=m['machine'], div=m['div'],
                                                priorYear=spv, currentYear=scv, delta=sdelta, pctChange=spct))

        # priorPeriodLabel/currentPeriodLabel (added 18-Nov-2026): clean
        # single-year labels (e.g. "Apr–13 Nov 2025"/"Apr–13 Nov 2026") so
        # the frontend's chart headings/legends/drawer text can show the
        # dynamic window without parsing it back out of `label` -- every
        # "Apr–Sep 2025"/"Apr–Sep 2026" literal in index.html's renderYoy()
        # and its drawers gets swapped for these.
        _pl = _yoy_prior_label or f'{yoy_period_phrase} {as_of.year-1}'
        _cl = _yoy_current_label or f'{yoy_period_phrase} {as_of.year}'
        p['progress']['yoy'] = dict(
            label=f'{_pl} vs {_cl} (cumulative progress, same completed months)' if _yoy_prior_label
                  else f'{_pl} vs {_cl} (cumulative progress, same period)',
            priorPeriodLabel=_pl,
            currentPeriodLabel=_cl,
            priorTotal=round(prior_total, 2), currentTotal=round(cur_total, 2),
            totalDelta=round(cur_total - prior_total, 2),
            totalPctChange=round((cur_total - prior_total) / prior_total * 100, 1) if prior_total else None,
            byType=yoy_by_type, byMachine=yoy_by_machine)

    # ---- Package B (13-Dec-2026): progress metrics ----
    # One calculation of every progress figure (tiles, drawers, divisions,
    # Sr.DEN / Dy.CE/CN / agency messages) -- see progress_metrics.py for
    # decisions 1-9. Added under progress.metrics only; if it
    # fails, the website keeps its previous behaviour.
    _progress_sheet_checks = []
    try:
        try:
            _dps_raw = _cached_payload(daily_progress_srden)
        except Exception as e:
            log(f"WARN: daily_progress_srden not available for metrics ({e}).")
            _dps_raw = None
        _metrics = progress_metrics.build_metrics(p['progress']['machines'], _cached_payload(cumulative_progress), _dps_raw,
                                    _yoy_cum_as_of, _yoy_fy_year, as_of.strftime('%d-%b-%Y'))
        # The sheet check list goes to admins only (its own payload part,
        # 'sheetchecks', which no tab grants) -- option 9A(a).
        _progress_sheet_checks = _metrics.pop('checks', [])
        p['progress']['metrics'] = _metrics
        if _metrics.get('periodLabel'):
            p['meta']['periodCovered'] = _metrics['periodLabel']
        log(f"Progress metrics: {len(_metrics['scopes'])} scopes, {len(_metrics['messages'])} messages "
            f"({', '.join(_metrics['jurisdictionKeys'])}), period '{_metrics['periodLabel']}', "
            f"YoY {_metrics.get('yoyWindow')}, {len(_progress_sheet_checks)} sheet check(s) for admins.")
    except Exception as e:
        log(f"WARN: progress metrics not built ({e}) - the website falls back to its previous figures.")

    # ---- IOH/POH days-elapsed AND days-designated ----
    for m in p['progress']['machines']:
        if m.get('iohPohStart'):
            dt = ph.parse_ddmmyyyy(m['iohPohStart'])
            if dt:
                m['iohPohDaysElapsed'] = (datetime.datetime.combine(as_of, datetime.time()) - dt).days
                exp = ph.parse_ddmmyyyy(m.get('iohPohExpected'))
                if exp:
                    # Fixed 18-Nov-2026 per the user: "if the number of days
                    # designated is 105, you are showing it as 104" --
                    # (exp - dt).days is an EXCLUSIVE day count (just the
                    # gap between the two dates); TMM/IRTMM's "days
                    # designated" counts both the start day and the end
                    # day as whole days under IOH/POH, so it is inclusive
                    # of both endpoints -- one more than the plain
                    # subtraction (confirmed against BCM-351: 29-Sep-2026
                    # to 11-Jan-2027 is 104 days apart, but 105 designated
                    # days inclusive).
                    m['iohPohTotalSpan'] = (exp - dt).days + 1
                    m['iohPohDays'] = m['iohPohTotalSpan']

    # ---- Fleet Health - IOH/POH Schedule ----
    # Fixed 26-Nov-2026 (the user's report: every machine in the Fleet Health
    # Sr.DEN Breakdown showed "Not currently mapped", all 10 MYS current-year
    # events included even machines already marked Completed and presumably
    # back in active service). Root cause: this only ever called
    # lookup_srden(), which is built entirely from shortfall_records --
    # always [] (Task #53, still open) -- so it could never find anything.
    # The v4 fix above (14-Nov-2026, see its own comment) already added a
    # second, independent fallback to daily_progress_srden_lookup (the live
    # Daily Progress Sr.DEN sync the user set up) for progress.machines, but
    # Fleet Health's own attach_srden() was never updated to use it too --
    # this brings it in line with that same, already-working fallback.
    # This also directly satisfies the user's stated requirement that Sr.DEN
    # reflect wherever a machine is ACTUALLY working right now, not its home
    # division: daily_progress_srden_sync.gs keys each machine's Sr.DEN off
    # whichever division section it physically appears under in today's
    # Daily Progress sheet, independent of the "division" field below (which
    # stays the machine's home/parent division from the Progress 2026-2027
    # sheet) -- so a Mysuru-home machine currently working under a different
    # Sr.DEN jurisdiction will correctly show that jurisdiction here, nested
    # under its home division in bySrden.
    def attach_srden(machine_name):
        hit = lookup_srden(machine_name)
        if hit:
            return hit
        return daily_progress_srden_lookup.get(ph.machine_key_aliased(ph.norm_machine(machine_name)))

    # Fixed 26-Nov-2026 per the user's Fleet Health rebuild request: this used
    # to come from ioh_poh_letter (a Word office letter with no live sync,
    # always None -- see that function's own comment), so currentYear was
    # always empty. Replaced with current_year_progress (the "Progress
    # 2026-2027" sheet, live-synced, parsed in ioh_poh_planning.py's
    # extract_current_year_progress() -- see its own comment for the
    # Completed/Ongoing/Overdue/Upcoming classification rules). `division`
    # on each row is already the sheet's own PARENT division (what the user
    # explicitly asked this schedule be grouped by -- not wherever the
    # machine happens to be working right now); home_div is only a
    # fallback for the rare row where that column was blank.
    current_events = []
    for r in current_year_progress:
        div = r['Division'] or home_div.get(norm(r['Machine']))
        my = tuple(int(x) for x in r['MonthOfPlanning'].split('-')) if r['MonthOfPlanning'] else None
        overdue_months = None
        if r['Status'] == 'Overdue for Release' and my:
            overdue_months = (as_of.year - my[0]) * 12 + (as_of.month - my[1])
        current_events.append(dict(
            machine=r['Machine'], type=r['Kind'], status=r['Status'],
            division=div, srden=attach_srden(r['Machine']),
            location=r['PlannedAt'], month=r['MonthOfPlanningLabel'],
            monthSort=list(my) if my else [9999, 99],
            overdueMonths=overdue_months,
            arrivalDate=r['DateOfArrival'], completionDate=r['DateOfCompletion'],
            tentative=r['Tentative'], totalDays=r['TotalDays'],
            stipulatedDays=r['StipulatedDays'], term=r['Term'], remarks=r['Remarks'],
        ))
    unclassified_count = sum(1 for e in current_events if e['status'] is None)
    if unclassified_count:
        log(f"WARN: {unclassified_count} current-FY IOH/POH row(s) had neither a real "
            f"arrival/completion date nor a parseable planning month - left with status=None "
            f"(shown as 'Scheduled' by the dashboard's own fallback), check the Progress "
            f"2026-2027 sheet for that row.")

    FUTURE_FY_LABELS = ['2027-2028', '2028-2029', '2029-2030']
    future_events = []
    for r in ioh_poh_records:
        sched = r.get('Schedule') or {}
        mt = re.match(r'[A-Za-z]+', r['Machine'].replace(' ', '').replace('-', ''))
        typecode = ph.disp_type(mt.group(0).upper()) if mt else 'OTHER'
        for fy in FUTURE_FY_LABELS:
            ioh_v, _poh_v_excel = (sched.get(fy) or [None, None])
            # Fixed 26-Nov-2026 per the user ("This signed letter supersedes
            # the Excel data of the second sub-sheet of IOH/POH planning
            # related to POH... for IOH, you can use that Excel sheet data
            # that is correct"): POH future-year events now come from the
            # signed CPOH/RYP letter (cpoh_planning) below instead of this
            # sheet's own year-columns -- a machine the Excel sheet still
            # shows due for POH in some FY but the letter does NOT carry
            # is deliberately excluded (per the user: that means it's being
            # handled separately, e.g. an end-of-life rehab/upgrade, not a
            # standard POH). IOH is untouched -- she confirmed the Excel
            # sheet's own IOH schedule is the correct one.
            if ioh_v in (None, '', '-'):
                continue
            fy_a, fy_b = fy.split('-')
            future_events.append(dict(
                machine=r['Machine'], machineKey=ph.machine_key(r['Machine']),
                division=r.get('Division'), type=typecode, kind='IOH',
                fy=f"{fy_a}-{fy_b[-2:]}",
                fyRaw=fy, month=str(ioh_v), monthSort=list(parse_iohpoh_month_sort(str(ioh_v))),
                srden=attach_srden(r['Machine']),
            ))

    # POH future years: letter-sourced, per the comment above -- proposed2728
    # is the firm FY2027-28 programme, tentative2829/tentative2930 are the
    # lighter-detail provisional lists (no probable month given for those
    # two in the letter itself, so month/monthSort stay unset for them;
    # they still group correctly under their own FY).
    _CPOH_FY_SOURCES = (
        ('2027-2028', (cpoh_planning or {}).get('proposed2728') or [], 'probableSparingMonth'),
        ('2028-2029', (cpoh_planning or {}).get('tentative2829') or [], None),
        ('2029-2030', (cpoh_planning or {}).get('tentative2930') or [], None),
    )
    for fy, rows, month_field in _CPOH_FY_SOURCES:
        fy_a, fy_b = fy.split('-')
        for r in rows:
            machine = r['machine']
            mt = re.match(r'[A-Za-z]+', machine.replace(' ', '').replace('-', ''))
            typecode = ph.disp_type(mt.group(0).upper()) if mt else ph.disp_type(str(r.get('type') or '').upper()) or 'OTHER'
            month_val = r.get(month_field) if month_field else None
            future_events.append(dict(
                machine=machine, machineKey=ph.machine_key(machine),
                division=home_div.get(norm(machine)), type=typecode, kind='POH',
                fy=f"{fy_a}-{fy_b[-2:]}",
                fyRaw=fy, month=month_val,
                monthSort=list(parse_iohpoh_month_sort(month_val)) if month_val else [9999, 99],
                srden=attach_srden(machine),
            ))
    future_events.sort(key=lambda e: (e['fyRaw'], e['monthSort'], e['machine']))

    def status_counts(events, status_field='status'):
        return dict(Counter(e.get(status_field) or 'Scheduled' for e in events))

    def by_division(events):
        out = defaultdict(list)
        for e in events:
            out[e.get('division') or 'Unknown'].append(e)
        return dict(out)

    current_by_div = by_division(current_events)
    current_div_summary = []
    for d in ('SBC', 'UBL', 'MYS'):
        evs = current_by_div.get(d, [])
        current_div_summary.append(dict(
            division=d, total=len(evs),
            iohCount=sum(1 for e in evs if e.get('type') == 'IOH'),
            pohCount=sum(1 for e in evs if e.get('type') == 'POH'),
            statusCounts=status_counts(evs),
        ))
    unknown_div_events = current_by_div.get('Unknown', [])

    future_by_div = by_division(future_events)
    future_div_summary = []
    for d in ('SBC', 'UBL', 'MYS'):
        evs = future_by_div.get(d, [])
        future_div_summary.append(dict(
            division=d, total=len(evs),
            byFY={fy: sum(1 for e in evs if e['fyRaw'] == fy) for fy in FUTURE_FY_LABELS},
            iohCount=sum(1 for e in evs if e['kind'] == 'IOH'),
            pohCount=sum(1 for e in evs if e['kind'] == 'POH'),
        ))

    current_srden_summary = defaultdict(lambda: defaultdict(list))
    for e in current_events:
        d = e.get('division') or 'Unknown'
        s = e.get('srden') or f"{d} — Not currently mapped"
        current_srden_summary[d][s].append(e)
    current_srden_summary = {
        d: [dict(srden=s, events=evs, count=len(evs)) for s, evs in sorted(by_s.items())]
        for d, by_s in current_srden_summary.items()
    }

    status_overall = status_counts(current_events)
    currently_ongoing = [e for e in current_events if e.get('status') == 'Ongoing / Under Attention']

    completed_ioh_count = sum(1 for e in current_events if e.get('type') == 'IOH' and e.get('status') == 'Completed')
    completed_poh_count = sum(1 for e in current_events if e.get('type') == 'POH' and e.get('status') == 'Completed')
    completed_total = status_overall.get('Completed', 0)
    if completed_ioh_count + completed_poh_count != completed_total:
        log(f"WARN: completed IOH ({completed_ioh_count}) + completed POH ({completed_poh_count}) "
            f"!= completedCount ({completed_total}) - a current-year event has an unexpected type/status combo")

    # Indian financial year (Apr-Mar) label for `as_of`, e.g. "2026-27" --
    # used to replace the hardcoded "26-27" the old office-letter-sourced
    # fy string carried, so this stays correct on its own every April.
    _fy_start = as_of.year if as_of.month >= 4 else as_of.year - 1
    current_fy_label = f"{_fy_start}-{str(_fy_start + 1)[-2:]}"

    p['fleet']['iohPohSchedule'] = dict(
        currentYear=dict(
            source="live sync (ioh_poh_planning — Progress 2026-2027 sheet)",
            letterDate=None,
            fy=current_fy_label,
            events=current_events,
            unmappedDivisionEvents=unknown_div_events,
            byDivision=current_div_summary,
            bySrden=current_srden_summary,
            statusCounts=status_overall,
            ongoing=currently_ongoing,
            ongoingCount=len(currently_ongoing),
            completedCount=completed_total,
            completedIOHCount=completed_ioh_count,
            completedPOHCount=completed_poh_count,
            overdueCount=status_overall.get('Overdue for Release', 0),
            upcomingCount=status_overall.get('Upcoming', 0),
            totalCount=len(current_events),
        ),
        futureYears=dict(
            source="live sync (ioh_poh_planning)",
            fyLabels=FUTURE_FY_LABELS,
            events=future_events,
            byDivision=future_div_summary,
            totalCount=len(future_events),
        ),
        norms=ioh_poh_norms,
    )

    if cpoh_planning:
        for grp in ('proposed2728', 'tentative2829', 'tentative2930'):
            for ev in cpoh_planning[grp]:
                ev['division'] = home_div.get(norm(ev['machine']))
                ev['srden'] = attach_srden(ev['machine'])
        p['fleet']['cpohPlanning'] = cpoh_planning
    else:
        p['fleet']['cpohPlanning'] = None

    # IOH/POH done year by year (19-Dec-2026) -- see extract_iohpoh_yearly()
    # in sources/ioh_poh_planning.py. Optional card: if it cannot be built,
    # the refresh carries on and the website keeps the card hidden.
    try:
        iohpoh_yearly = extract_iohpoh_yearly(base, as_of)
    except Exception as e:  # noqa: BLE001 - logged, never silently dropped
        log(f"WARN: IOH/POH year-on-year figures could not be built ({e}) - that card stays hidden this refresh.")
        iohpoh_yearly = None
    p['fleet']['iohPohYearly'] = iohpoh_yearly
    if iohpoh_yearly:
        _cur = next((y for y in iohpoh_yearly['years'] if y['current']), None)
        if _cur and _cur['total'] != completed_total:
            log(f"WARN: IOH/POH year-on-year shows {_cur['total']} done for {_cur['fy']} but the "
                f"Fleet Health Completed figure is {completed_total} - check the Progress tab.")
        log("IOH/POH year on year: " + ", ".join(
            f"{y['fy']} {y['total']}" + (f" (to {y['cutoff']}; same part of earlier years shown alongside)" if y['current'] else "")
            for y in iohpoh_yearly['years']) + ".")
    else:
        log("IOH/POH year on year: no earlier year tab in the IOH/POH Planning data yet - that card stays hidden.")

    log(f"Fleet Health IOH/POH schedule: {len(current_events)} current-year events "
        f"(Progress {current_fy_label} sheet), {len(future_events)} future-year events "
        f"(27-30 workbook IOH + CPOH/RYP letter POH); completed {completed_total} "
        f"(IOH {completed_ioh_count} + POH {completed_poh_count}); "
        f"{status_overall.get('Overdue for Release', 0)} overdue for release, "
        f"{status_overall.get('Upcoming', 0)} upcoming.")

    # ---- SAMARTH Assistant answer pack (added 3-Dec-2026, Phase 1) ----
    # Built last, from the finished payload, so every answer uses exactly
    # the numbers the tabs show. Never allowed to break the refresh.
    try:
        p['assistant'] = assistant_pack.build_assistant_pack(p)
        log(f"Assistant answer pack added ({len(p['assistant']['machines'])} machines, "
            f"{len(p['assistant']['stations'])} places).")
    except Exception as e:
        log(f"WARN: assistant answer pack failed ({e}) - the chat box falls back to its basic answers.")

    # ---- Sheet check list (Package B, 13-Dec-2026; admins only) ----
    # Rows where a source sheet disagrees with itself (a % cell that does
    # not follow from its own figures, reasons that do not add up to the
    # row's total, ...). The website shows the sheet's figures as they are
    # (decision 2: the sheet's own calculation supersedes) and lists
    # these for admins so they can be corrected at source. Counts only are
    # logged -- the list itself never goes to the public Actions log.
    try:
        _sf_checks = progress_metrics.shortfall_checks((p.get('rawSources') or {}).get('shortfallReasonsRaw'))
    except Exception as e:
        log(f"WARN: shortfall sheet checks failed ({e}).")
        _sf_checks = []
    block_plan = extract_block_plan(p['progress']['machines'])
    if block_plan:
        p['blockPlan'] = block_plan
        log(f"blockPlan added to payload ({len(block_plan['machines'])} machine(s), {len(block_plan['unmatched'])} name(s) not matched).")
    failure_history = extract_failure_history(p['progress']['machines'])
    if failure_history:
        p['failureHistory'] = failure_history
        # The TMC failures travel only with the Failure History tab.
        (p.get('rawSources') or {}).pop('cumulativeFailure', None)
        filled = [m for m in failure_history['machines'] if m['filled']]
        log(f"failureHistory added to payload ({len(filled)} machine(s) with history, {sum(m['count']['all'] for m in filled if m.get('count'))} failure(s), "
            f"{len(failure_history['tmc'])} in the TMC record, {failure_history['linked']} linked, {len(failure_history['issues'])} date(s) to check).")
    p['sheetChecks'] = dict(asOf=as_of.strftime('%d-%b-%Y'), progress=_progress_sheet_checks, shortfall=_sf_checks)
    log(f"Sheet checks for admins: {len(_progress_sheet_checks)} progress, {len(_sf_checks)} shortfall.")

    _attach_data_checks(p, _progress_sheet_checks, _sf_checks)

    out_path = os.path.join(outdir, 'dashboard_payload.json')
    with open(out_path, 'w') as f:
        json.dump(p, f, default=str)
    try:
        _write_map_layers_cache(outdir)
    except Exception as e:
        log(f"WARN: could not save the map layers for later ({e}).")
    log("Saved", out_path, "size", os.path.getsize(out_path))
    return out_path


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description="SWR Track Machine Dashboard - live Supabase aggregation pipeline.")
    parser.add_argument('outdir', help="Directory to write dashboard_payload.json into.")
    parser.add_argument('--as-of', dest='as_of', default=None,
                         help="Override the as-of date (YYYY-MM-DD). Defaults to today.")
    args = parser.parse_args()
    as_of_override = datetime.date.fromisoformat(args.as_of) if args.as_of else None
    run(args.outdir, as_of=as_of_override)
