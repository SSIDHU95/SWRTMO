"""Data checks for the admin portal (added 19-Dec-2026).

Until now the website worked out its data checks itself and showed them on
the dashboard to every login ("BEING VERIFIED" flags, review notes beside
the Sr.DEN drafts, "How the sheet's rows are counted", "Left off this map",
"Not mapped yet", ...). From 19-Dec-2026 they are shown on the admin
portal's Data checks page only. This module works out the same checks
here, from the finished payload, and they travel in the admin-only
`sheetChecks` part (payload_parts.py: no tab grants it, so only admins
receive it). The rows and figures on the dashboard are unchanged; only the
doubts about them moved.

The checks follow the website's own rules exactly (index.html, Dec-2026):
  * Shortfall Reasons sheet -- sfrawBuildEntities / sfrawSideChecks: a
    machine's rows (one per division it worked in) are added up; its
    machine-side reasons must add up to its 'Total down Days' and its
    division-side reasons to its 'Div down days' (whole days).
  * Matching sheet names to SAMARTH's machine list -- sfrawMatchProgress
    (exact / alias / leading-zero key, then a bare name only when one
    machine has that prefix, then the last digit run only when unique;
    ambiguous names are left unmatched, never guessed).
  * Row count card -- SFRAW.recon.
  * Cumulative Progress sheet -- dqMachineNotes (chPctAgrees /
    chSumAgrees; the same rounding rule as progress_metrics.pct_agrees /
    sum_agrees).
  * Map and infrastructure lists -- networkMap.unmatched,
    infraMap.unmappedStations, infraMap.sheetIssues, as built.

Nothing here changes a figure, hides a row or edits a sheet. Each group
carries a state: 'ok' (worked out; its list may be empty), 'not_built'
(the data it reads was not produced on this refresh, e.g. no map today)
or 'error' (this check failed; the message says why) -- so the admin page
never shows "nothing to check" when the check did not run.
"""
import math
import re

GROUP_ORDER = ('progress', 'shortfall', 'recon', 'map', 'infra')

# Shortfall Reasons sheet columns, as index.html reads them.
TMO_CATS = [('iohPoh', 'IOH/ POH'), ('underRepair', 'Under Repair'), ('schMaint', 'Sch. Maintenance'),
            ('staffAccount', 'M/c Staff account'), ('shiftChange', 'Shift change')]
DIV_CATS = [('blockNotGiven', 'Block not given'), ('blockNotPlanned', 'Block Not Planned'),
            ('badWeather', 'Bad weather'), ('mcShifting', 'M/c Shifting'), ('depotWork', 'Depot work'),
            ('txrExam', 'TXR Examination'), ('others', 'Others')]
NAME_COLS = ('Machine Type & No.', 'Machine No.', 'Machine Type and No.')
JUR_KINDS = ('Sr.DEN', 'Construction', 'Other agency')
TAMPING_TYPES = {'CSM', 'DTE', 'DUO', 'MPT', 'UNI', 'UNIMAT', 'PCT', 'PCTM'}
FY_KEYS = ('apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec', 'jan', 'feb', 'mar')
MONTH_NAMES = {'january', 'february', 'march', 'april', 'may', 'june', 'july', 'august',
               'september', 'october', 'november', 'december'}
# Machine-type spellings that mean the same family (matching only), in the
# website's order -- the first prefix that fits is used.
ALIASES = [('SBCM', 'FRM'), ('BRM', 'PBR'), ('PCTM', 'UNI'), ('PCT', 'UNI'), ('UNIMATE', 'UNI'),
           ('UNIMAT', 'UNI'), ('PQRS', 'SQRS'), ('DUOMATIC', 'DUO'), ('DUOMAT', 'DUO')]
MAP_REASON = {'no_code': "no station code in today's remark",
              'station_not_found': 'code not found in the RDPS survey, a known depot, or a web-geocoded match'}


# ---------------------------------------------------------------- helpers
def _isnum(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _n(v):
    return v if _isnum(v) else 0


def _jsround(x):
    """JavaScript Math.round (halves go up)."""
    return math.floor(x + 0.5)


def _decs(v):
    """Decimal places as JavaScript's String(v) writes the number."""
    if not _isnum(v) or isinstance(v, int) or float(v).is_integer():
        return 0
    if abs(v) < 1e-6:
        return 6                      # JavaScript writes these with an exponent
    s = repr(float(v))
    if 'e' in s:                      # Python uses an exponent below 1e-4; JavaScript does not
        mant, ex = s.split('e')
        frac = mant.split('.')[1] if '.' in mant else ''
        return len(frac) - int(ex)
    return len(s.split('.')[1])


def _half(p):
    return 0.5 * 10 ** (-p)


def sum_agrees(cells, total):
    """index.html chSumAgrees -> (agree, sum rounded to 3 places or None)."""
    nums = [v for v in cells if _isnum(v)]
    if not nums or not _isnum(total):
        return True, None
    p = max(_decs(v) for v in nums)
    s = sum(nums)
    tol = len(nums) * _half(p) + _half(_decs(total)) + 1e-9
    return abs(s - total) <= tol, _jsround(s * 1000) / 1000


def pct_agrees(actual, target, sheet_pct):
    """index.html chPctAgrees."""
    if not (_isnum(target) and target > 0) or not _isnum(actual) or not _isnum(sheet_pct):
        return True
    ha, ht = _half(_decs(actual)), _half(_decs(target))
    lo, hi = (actual - ha) / (target + ht), (actual + ha) / max(target - ht, 1e-9)
    hp = _half(max(_decs(sheet_pct), 4))
    return lo - hp - 1e-9 <= sheet_pct <= hi + hp + 1e-9


def fmt_num(v):
    """A figure as the website writes it (en-IN grouping, up to 3 decimals)."""
    if not _isnum(v):
        return '—'
    r = round(abs(v) + 0.0, 3)
    whole, _, frac = f"{r:.3f}".partition('.')
    frac = frac.rstrip('0')
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ','.join(groups + [tail])
    return ('-' if v < 0 and r else '') + whole + ('.' + frac if frac else '')


def fmt_pct(x):
    return f"{(x or 0) * 100:.1f}%"


# ------------------------------------------------- name matching (sfrawMatchProgress)
def _strip_paren(s):
    return re.sub(r'\([^)]*\)', '', str(s or ''))


def _norm(s):
    return re.sub(r'[^A-Z0-9]+', '', _strip_paren(s).upper().replace('&', ' AND '))


def _dezero(s):
    return re.sub(r'(?<![0-9])0+(?=[0-9])', '', s)


def _alias_prefix(s):
    if re.match(r'^U\d', s):
        return 'UNI' + s[1:]
    for pref, to in ALIASES:
        if s.startswith(pref):
            return to + s[len(pref):]
    return s


def _candidate_keys(raw):
    n = _norm(raw)
    out = []
    for k in (n, _dezero(n), _alias_prefix(n), _dezero(_alias_prefix(n))):
        if k not in out:
            out.append(k)
    return out


def _prefix_of(key):
    m = re.match(r'^([A-Z]+)', key)
    return m.group(1) if m else key


def _last_digit_run(name):
    runs = re.findall(r'\d+', str(name or ''))
    return re.sub(r'^0+(?=\d)', '', runs[-1]) if runs else ''


class _Matcher:
    def __init__(self, machines):
        self.index, self.by_prefix = {}, {}
        for pm in machines:
            for k in _candidate_keys(pm.get('machine')):
                self.index.setdefault(k, []).append(pm)
            self.by_prefix.setdefault(_prefix_of(_norm(pm.get('machine'))), []).append(pm)

    def match(self, name):
        for k in _candidate_keys(name):
            hits = self.index.get(k)
            if hits and len(hits) == 1:
                return hits[0]
            if hits and len(hits) > 1:
                return None          # ambiguous -- never guessed
        pre = _prefix_of(_alias_prefix(_norm(name)))
        digits = re.findall(r'\d+', str(name or ''))
        same = self.by_prefix.get(pre) or []
        if not digits and len(same) == 1:
            return same[0]
        if digits:
            last = re.sub(r'^0+(?=\d)', '', digits[-1])
            cands = [pm for pm in same if last and _last_digit_run(pm.get('machine')) == last]
            if len(cands) == 1:
                return cands[0]
        return None


# ------------------------------------------------- Shortfall Reasons sheet
def shortfall_entities(rows):
    """index.html sfrawBuildEntities (the fields the checks need): one entry
    per machine; a named row starts a machine, following unnamed machine
    rows are its other division stints (added in), a total row closes it."""
    out, cur = [], None
    for row in rows or []:
        if row.get('rowType') == 'total':
            cur = None
            continue
        if row.get('rowType') != 'machine':
            continue
        nm = next((row.get(c) for c in NAME_COLS if row.get(c)), None)
        if nm:
            cur = dict(name=str(nm).strip(), type=row.get('group') or 'UNKNOWN', noType=not row.get('group'),
                       divisions=[], rowsN=0, divDownDays=0, divBlank=False, sheetTmoTotal=0,
                       hasSheetTmoTotal=False, **{k: 0 for k, _ in TMO_CATS + DIV_CATS})
            out.append(cur)
        if cur is None:
            continue
        if row.get('Div'):
            d = str(row['Div']).strip()
            if d not in cur['divisions']:
                cur['divisions'].append(d)
        cur['rowsN'] += 1
        if not _isnum(row.get('Div down days')):
            cur['divBlank'] = True
        cur['divDownDays'] += _n(row.get('Div down days'))
        if _isnum(row.get('Total down Days')):
            cur['sheetTmoTotal'] += row['Total down Days']
            cur['hasSheetTmoTotal'] = True
        for k, col in TMO_CATS + DIV_CATS:
            cur[k] += _n(row.get(col))
    for e in out:
        e['tmoSum'] = sum(e[k] for k, _ in TMO_CATS)
        e['divSum'] = sum(e[k] for k, _ in DIV_CATS)
        e['tmoOk'] = (not e['hasSheetTmoTotal']) or _jsround(e['tmoSum']) == _jsround(e['sheetTmoTotal'])
        e['divOk'] = _jsround(e['divSum']) == _jsround(e['divDownDays'])
        e['checkSheet'] = (not e['noType']) and (not e['tmoOk'] or not e['divOk'])
    return out


def side_checks(e):
    """index.html sfrawSideChecks."""
    out = []
    if e['noType']:
        return out
    if not e['tmoOk']:
        out.append(dict(side='tmo', label='Machine-side', col='Total down Days', sum=e['tmoSum'],
                        total=e['sheetTmoTotal'], blank=not e['hasSheetTmoTotal']))
    if not e['divOk']:
        out.append(dict(side='div', label='Division-side', col='Div down days', sum=e['divSum'],
                        total=e['divDownDays'], blank=bool(e['divBlank'])))
    return out


def invalid_dates(text):
    """index.html srdenInvalidDates: dd/mm/yyyy (or dd.mm.yyyy) that do not exist."""
    import datetime
    out = []
    for m in re.finditer(r'(\d{1,2})[/.](\d{1,2})[/.](\d{4})', str(text or '')):
        d, mo, yr = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            datetime.date(yr, mo, d)
        except ValueError:
            out.append(m.group(0))
    return out


def _metrics(payload):
    m = ((payload.get('progress') or {}).get('metrics')) or {}
    return m if m.get('version') else None


def _jur_sort(keys, order):
    def k(a):
        i = order.index(a) if a in order else 99
        return (i, a.lower(), a)
    return sorted(keys, key=k)


def _shortfall_groups(payload):
    sr = ((payload.get('rawSources') or {}).get('shortfallReasonsRaw'))
    if not sr:
        return dict(state='not_built', note='The Shortfall Reasons sheet was not read on this refresh.'), \
            dict(state='not_built', note='The Shortfall Reasons sheet was not read on this refresh.')
    mws = sr.get('machineWiseShortfall') or {}
    ents = shortfall_entities((mws.get('tamping') or {}).get('rows')) + \
        shortfall_entities((mws.get('nonTamping') or {}).get('rows'))
    X = _metrics(payload)
    xm = (X or {}).get('machines') or {}
    order = (X or {}).get('jurisdictionKeys') or []
    matcher = _Matcher((payload.get('progress') or {}).get('machines') or [])
    unmatched = []
    for e in ents:
        pm = matcher.match(e['name'])
        pl = (xm.get(pm['machine']) or {}).get('placement') if (pm and X) else None
        tamp_by_type = 'Tamping' if str(e['type']).upper() in TAMPING_TYPES else 'Non-Tamping'
        if pm:
            e['matchedMachine'] = pm['machine']
            e['place'] = pl
            e['srden'] = (pl.get('key') if pl.get('kind') in JUR_KINDS else None) if pl else (pm.get('srden') or None)
            e['tampingGroup'] = pm.get('tamping') or tamp_by_type
        else:
            e['matchedMachine'] = e['place'] = e['srden'] = None
            e['tampingGroup'] = tamp_by_type
            unmatched.append(e['name'])

    # Rows whose reasons don't add up (the dashboard's "BEING VERIFIED" rows).
    machines = []
    for e in ents:
        if not e['checkSheet']:
            continue
        for c in side_checks(e):
            machines.append(dict(machine=e['matchedMachine'] or e['name'], sheetName=e['name'], type=e['type'],
                                 divisions=e['divisions'], jurisdiction=e['srden'], side=c['side'],
                                 label=c['label'], column=c['col'], sum=_jsround(c['sum']),
                                 total=None if c['blank'] else _jsround(c['total']), blank=c['blank']))
    no_type = [dict(name=e['name'], divisions=e['divisions']) for e in ents if e['noType']]
    typed = [e for e in ents if not e['noType']]
    tamping = [e for e in typed if e['tampingGroup'] == 'Tamping']
    non_tamping = [e for e in typed if e['tampingGroup'] != 'Tamping']
    coverage = None
    if typed and not non_tamping:
        coverage = 'Covers tamping machines only: the Shortfall Reasons sheet has no non-tamping machines in it.'
    elif typed and not tamping:
        coverage = 'Covers non-tamping machines only: the Shortfall Reasons sheet has no tamping machines in it.'
    period = (sr.get('divisionAvailability') or {}).get('period') or ''
    months = [n for n in unmatched if str(n).strip().lower() in MONTH_NAMES]
    shortfall = dict(state='ok', period=period, machines=machines, noType=no_type, coverage=coverage,
                     invalidDates=invalid_dates(period), monthRows=months)

    rows = sum(1 for k in ('tamping', 'nonTamping') for r in ((mws.get(k) or {}).get('rows') or [])
               if r.get('rowType') == 'machine')
    by_jur = {}
    for e in ents:
        if e['srden']:
            by_jur[e['srden']] = by_jur.get(e['srden'], 0) + 1

    def why(e):
        p = e['place']
        if not p:
            return 'no jurisdiction'
        if p.get('kind') == 'Deputed':
            return 'deputed — ' + str(p.get('key'))
        if p.get('kind') == 'Not placed':
            return 'not in the Daily Progress sheet'
        return 'no Sr.DEN in the Daily Progress sheet'
    recon = dict(state='ok', rows=rows, machines=len(ents), matched=len(ents) - len(unmatched),
                 unmatched=unmatched, inMessages=sum(1 for e in ents if e['srden']),
                 byJur=[[k, by_jur[k]] for k in _jur_sort(by_jur, order)],
                 notInMessages=[[e['matchedMachine'], why(e)] for e in ents if e['matchedMachine'] and not e['srden']])
    return shortfall, recon


# ------------------------------------------------- Cumulative Progress sheet
def machine_notes(m):
    """index.html dqMachineNotes -> [{kind, line, unit, ...figures}]."""
    out = []
    u = m.get('unit') or ''
    if not pct_agrees(m.get('actualToDate'), m.get('targetToDate'), m.get('pct')):
        out.append(dict(kind='pct', line='main', unit=u, pct=m.get('pct'), actual=m.get('actualToDate'),
                        target=m.get('targetToDate')))
    ok, s = sum_agrees([m.get(k) for k in FY_KEYS], m.get('actualToDate'))
    if not ok:
        out.append(dict(kind='sum', line='main', unit=u, monthSum=s, actual=m.get('actualToDate')))
    sec = m.get('secondary')
    if sec:
        su = sec.get('unit') or ''
        if not pct_agrees(sec.get('actualToDate'), sec.get('targetToDate'), sec.get('pct')):
            out.append(dict(kind='pct', line='secondary', unit=su, pct=sec.get('pct'),
                            actual=sec.get('actualToDate'), target=sec.get('targetToDate')))
        ok2, s2 = sum_agrees([sec.get(k) for k in FY_KEYS], sec.get('actualToDate'))
        if not ok2:
            out.append(dict(kind='sum', line='secondary', unit=su, monthSum=s2, actual=sec.get('actualToDate')))
    return out


def note_text(n):
    u = (' ' + n['unit']) if n.get('unit') else ''
    where = "the same row's" if n['line'] == 'main' else f"its {n['unit']} line's"
    if n['kind'] == 'pct':
        return (f"% of progress {fmt_pct(n['pct'])} does not agree with {where} Actual "
                f"({fmt_num(n['actual'])}{u}) and Target to date ({fmt_num(n['target'])}{u})")
    return (f"month entries add up to {fmt_num(n['monthSum'])}{u}, but the cumulative "
            f"{'Actual ' if n['line'] == 'main' else ''}column shows {fmt_num(n['actual'])}{u}")


def _progress_group(payload, sheet_lines):
    prog = payload.get('progress') or {}
    if not prog.get('machines'):
        return dict(state='not_built', note='Progress figures were not built on this refresh.',
                    sheetLines=sheet_lines or [])
    X = _metrics(payload)
    xm = (X or {}).get('machines') or {}
    items = []
    for m in prog['machines']:
        notes = machine_notes(m)
        if not notes:
            continue
        pl = (xm.get(m.get('machine')) or {}).get('placement') or {}
        jur = pl.get('key') if pl.get('kind') in JUR_KINDS else (None if X else m.get('srden'))
        for n in notes:
            items.append(dict(n, machine=m.get('machine'), type=m.get('type'), jurisdiction=jur, text=note_text(n)))
    return dict(state='ok', sheetLines=sheet_lines or [], machines=items)


# ------------------------------------------------- map and infrastructure
def _map_group(payload):
    nm = payload.get('networkMap')
    if not isinstance(nm, dict):
        return dict(state='not_built', note="The machine map was not built on this refresh, so today's positions were not checked.")
    items = []
    for u in nm.get('unmatched') or []:
        st = u.get('stabledAt') if u.get('stabledAt') is not None else u.get('stabled_at')
        items.append(dict(machine=u.get('machine'), type=u.get('typeName') or u.get('type'), div=u.get('div'),
                          block=u.get('block'), stabledAt=st, reason=u.get('reason'),
                          reasonText=MAP_REASON.get(u.get('reason'), u.get('reason'))))
    return dict(state='ok', asOf=nm.get('asOfDate'), unplaced=items)


def _infra_group(payload):
    im = payload.get('infraMap')
    if not isinstance(im, dict):
        return dict(state='not_built', note='The infrastructure map was not built on this refresh.')
    un = []
    for r in im.get('unmappedStations') or []:
        un.append(dict(station=r.get('station'), division=r.get('division'), srden=r.get('srdenRaw'),
                       section=r.get('section'), hasSiding=bool(r.get('hasSiding')),
                       sidingStatus=r.get('sidingStatus'), hasRH=bool(r.get('hasRH')), rhStatus=r.get('rhStatus')))
    issues = [dict(division=x.get('division'), srden=x.get('srden'), section=x.get('section'),
                   text=str(x.get('text') or '')[:140]) for x in (im.get('sheetIssues') or [])]
    return dict(state='ok', asOf=im.get('asOf'), unmapped=un, sheetIssues=issues)


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception as e:      # one failed check never stops the others or the refresh
        return dict(state='error', note=f'{type(e).__name__}: {str(e)[:200]}')


def build(payload, progress_sheet_lines=None, shortfall_sheet_lines=None):
    """-> {'groups': {key: group}, 'counts': {key: n}} for p['sheetChecks'].
    progress_sheet_lines / shortfall_sheet_lines are the sheet's own total
    and row checks (progress_metrics), listed with their groups."""
    try:
        shortfall, recon = _shortfall_groups(payload)
    except Exception as e:
        shortfall = recon = dict(state='error', note=f'{type(e).__name__}: {str(e)[:200]}')
    shortfall = dict(shortfall, sheetLines=list(shortfall_sheet_lines or []))
    groups = dict(progress=_safe(_progress_group, payload, list(progress_sheet_lines or [])),
                  shortfall=shortfall, recon=recon, map=_safe(_map_group, payload), infra=_safe(_infra_group, payload))
    return dict(groups=groups, counts={k: count(groups[k]) for k in GROUP_ORDER})


def count(g):
    """Items to look at in one group (None when the check did not run)."""
    if not isinstance(g, dict) or g.get('state') != 'ok':
        return None
    lists = ('sheetLines', 'machines', 'noType', 'invalidDates', 'monthRows', 'unmatched',
             'notInMessages', 'unplaced', 'unmapped', 'sheetIssues')
    n = sum(len(g[k]) for k in lists if isinstance(g.get(k), list))
    return n + (1 if g.get('coverage') else 0)


# ------------------------------------------------- sheet sync status
# Every table below is pushed by its Apps Script once a day (confirmed from
# the refresh log of 19-Dec-2026: each table's updated_at was within the
# last day, at its own trigger time -- about 06:10, 09:30-10:00, 21:30 and
# 00:00-00:40 IST). updated_at is when the script last pushed, not when the
# sheet was last edited. The admin page marks a table late when its last
# push is more than everyDays x 24 + 2 hours before the refresh (26 hours
# for a daily table: a day's trigger fires somewhere in its hour, so a
# normal table is never older than about 25 hours; a missed day is). None =
# never marked late. hq_summary is synced but not read by the website
# (aggregate.py docstring).
NOT_READ_BY_WEBSITE = {'hq_summary'}
SOURCES = [
    ('daily_positions', 'Daily Progress (machine positions)', 1),
    ('daily_progress_srden', 'Daily Progress (Sr.DEN jurisdictions)', 1),
    ('exception_reports', 'Exception Sheet', 1),
    ('double_shift_roster', 'Double Shift', 1),
    ('monthly_machine', 'Monthly Machine', 1),
    ('indent_position', 'Indent Position', 1),
    ('cumulative_failure', 'Cumulative Failure history', 1),
    ('hq_summary', 'Summary for HQ', 1),
    ('tenders_contracts', 'Tenders and Contracts', 1),
    ('cumulative_progress', 'Cumulative Progress', 1),
    ('sidings_rest_house', 'SWR Sidings and Rest House', 1),
    ('shortfall_reasons', 'Shortfall Reasons', 1),
    ('ioh_poh_planning', 'IOH/POH Planning', 1),
    ('action_plan_53', '53 Point TM Action Plan', 1),
    ('unit_cost', 'Unit Cost', 1),
    ('swr_machine_details', 'SWR Machine Details', 1),
    ('depot_locations', 'Depots', 1),
    ('machine_history', 'Machine History and Failures', 1),
    ('block_planning', 'Machine Block Planning', 1),
    ('rdps_stations', 'Stations of the RDPS sheets (sent only after a change)', None),
    ('camping_coaches', 'Camping Coaches (TXR, IOH, POH)', 1),
    ('camping_inspections', 'Camping Coaches (monthly inspections)', 1),
]


def source_status(times, survey, built_at, failed=None):
    """times: {table: updated_at text} for the tables read on this refresh;
    failed: {table: why} for tables this refresh tried and could not read
    (an error, or no rows). survey: the map survey source
    (aggregate._survey()), or None. Each row's state: 'read', 'failed',
    'not_used' (synced but not read by the website) or 'not_read' (not
    reached on this refresh)."""
    times, failed = times or {}, failed or {}
    rows = []
    for table, label, every in SOURCES:
        if table in times:
            state = 'read'
        elif table in failed:
            state = 'failed'
        elif table in NOT_READ_BY_WEBSITE:
            state = 'not_used'
        else:
            state = 'not_read'
        rows.append(dict(table=table, label=label, everyDays=every, updatedAt=times.get(table),
                         read=state == 'read', state=state, why=failed.get(table)))
    sv = None
    if survey:
        sv = dict(source=survey.get('source'), rowCount=survey.get('rowCount'), savedAt=survey.get('builtAt'))
    return dict(builtAt=built_at, tables=rows, survey=sv)
