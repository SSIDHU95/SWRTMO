"""Progress figures in one place (Package B, 13-Dec-2026).

Every progress figure the website shows -- the Overview tile, the overall
and division drawers, the Sr.DEN / Dy.CE/CN / agency messages -- is worked
out here once, so they always agree. The website only displays them.

Decisions taken by the user (12-Dec-2026), all applied below:
  1. Tamping in Km = the Km tamping types (CSM, DTE, DUO, MPT). A tamping
     type measured in another unit (UNI in turnouts, T/O) gets its own line
     and is never added to Km. Units come from the sheet's own Unit cells.
  2. "My excel sheet calculation supersedes": each machine shows the sheet's
     own '% of Prog.' cell; where the sheet has its own total row (the fleet
     'GT- Cumulative Plain Track' row, a type block's 'Total' row) that row
     is used. Only groupings the sheet has no row for (Sr.DEN, Dy.CE/CN,
     agency, division, Working/Home) are calculated: sum of actual / sum of
     target. A blank or error % cell is shown as not assessed, never filled.
  3. No 'median of types'.
  4. Year-on-Year on the same completed months on both sides, overall and
     like-for-like, with a status for every machine that cannot be compared.
  5. Working division / jurisdiction from the Daily Progress Sr.DEN sheet;
     Home division kept as a second view.
  6. Construction (Dy.CE/CN) and other agencies (RVNL): own rows, counted in
     the division and fleet totals, each with its own message.
  7. Deputed machines (BCM-384, KRCL) count in SWR totals; in the Working
     view they are their own row, in the Home view under the home division.
  8. Period wording follows the sheet title ('up to November-2026' ->
     'Apr–Nov 2026'; 'up to 8th December-2026' -> 'Apr – 8 Dec 2026').
  9. Message formats approved 12-Dec-2026 (SAMARTH_PackageB_Message_Formats
     .pdf, option 9A(a): messages show only the sheet's figures; anything
     the sheet disagrees with itself on goes to `checks`, shown to admins).

Nothing here changes an existing payload field; everything is added under
progress.metrics.
"""
import calendar
import re
from collections import OrderedDict, defaultdict
from decimal import Decimal, ROUND_HALF_UP

import pipeline_helpers as ph

MONTHS = list(ph.MONTH_ABBR)                     # Apr .. Mar
KEYS = [m.lower() for m in MONTHS]
DIVS = ('UBL', 'SBC', 'MYS')
MONTH_NUM = {m: i for i, m in enumerate(['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'], 1)}
FY_ORDER = [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3]
UNIT_WORD = {'T/O': 'turnouts', 'R/S': 'R/S', 'Unit': 'units', 'Km': 'Km'}


# ---------------------------------------------------------------- rounding
def _decs(v):
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return 0
    if isinstance(v, int):
        return 0
    s = repr(float(v))
    if 'e' in s.lower():
        return 6
    return len(s.split('.')[1].rstrip('0')) if '.' in s else 0


def _half(p):
    return 0.5 * 10 ** (-p)


def pct_agrees(a, t, p):
    """True when the sheet's % cell matches actual / target, allowing for the
    rounding of the figures as the sheet stores them."""
    if not (isinstance(t, (int, float)) and t > 0) or not isinstance(a, (int, float)) or not isinstance(p, (int, float)):
        return True
    ha, ht = _half(_decs(a)), _half(_decs(t))
    lo, hi = (a - ha) / (t + ht), (a + ha) / max(t - ht, 1e-9)
    hp = _half(max(_decs(p), 4))
    return lo - hp - 1e-9 <= p <= hi + hp + 1e-9


def sum_agrees(cells, total):
    nums = [v for v in cells if isinstance(v, (int, float)) and not isinstance(v, bool)]
    if not nums or not isinstance(total, (int, float)):
        return True
    p = max(_decs(v) for v in nums)
    return abs(sum(nums) - total) <= len(nums) * _half(p) + _half(_decs(total)) + 1e-9


def num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def pct_text(x):
    """A % to one decimal, rounding half up from the stored digits
    (0.5045 -> 50.5%); a value below 100% is never shown as 100.0%."""
    if x is None:
        return '—'
    v = (Decimal(repr(float(x))) * 100).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)
    if v == 100 and x < 1:
        v = Decimal('99.9')
    return f"{v}%"


def fq(v, unit=''):
    if v is None:
        return '—'
    if abs(v) >= 1000:
        s = f"{v:,.0f}"
    elif abs(v - round(v)) > 1e-9:
        s = f"{v:,.1f}"
    else:
        s = f"{v:,.0f}"
    return s + (f" {unit}" if unit else '')


def pl(word, n):
    return word if n == 1 else word + 's'


def _nk(s):
    return re.sub(r'\s+', ' ', str(s or '').strip()).upper()


def _ek(name):
    """Exact-name key: the project's known name variants first
    (pipeline_helpers.MACHINE_NAME_ALIASES, e.g. 'T-28 (03&04)' is the
    Daily Progress sheet's 'T-28 (403&404)'), then letters and digits only."""
    s = ph.canon_machine_alias(str(name or '').strip())
    s = ph.canon_machine_alias(re.sub(r'\s+', ' ', s))
    return ph.alnum(s)


# ---------------------------------------------------------------- period
def parse_title_end(title):
    """'... up to November-2026' -> (11, None, 2026); '... up to 8th
    December-2026' -> (12, 8, 2026); None if the title has no such date."""
    m = re.search(r'up\s*to\s*(?:(\d{1,2})\s*(?:st|nd|rd|th)?\s*[\s\-.]?\s*)?([A-Za-z]{3,9})[\s\-.,]*(\d{4})', str(title or ''), re.I)
    if not m:
        return None
    mon = MONTH_NUM.get(m.group(2)[:3].title())
    if not mon:
        return None
    return mon, (int(m.group(1)) if m.group(1) else None), int(m.group(3))


def period_info(cur_title, cum_as_of, fy_start):
    """-> dict(label, completed=[month abbrs], completedLabel) for the
    current FY. The label follows the sheet title (decision 8); the YoY
    window is the months fully covered (decision 4)."""
    end = parse_title_end(cur_title)
    if end is None and cum_as_of is not None:
        if cum_as_of.day == 1:
            prev = cum_as_of.month - 1 or 12
            end = (prev, None, cum_as_of.year if cum_as_of.month != 1 else cum_as_of.year - 1)
        else:
            end = (cum_as_of.month, cum_as_of.day, cum_as_of.year)
    if end is None:
        return dict(label=f"{fy_start}-{str(fy_start + 1)[-2:]}", completed=[], completedLabel=None, endYear=None)
    mon, day, year = end
    idx = FY_ORDER.index(mon)
    last_day = calendar.monthrange(year, mon)[1]
    partial = day is not None and day < last_day
    completed = MONTHS[:idx] if partial else MONTHS[:idx + 1]
    # Never more months than the sheet's own pro-rata target covers (a hand-
    # typed title such as 'up to December-2026' early in December must not
    # bring back the extra-month error decision 4 fixed).
    if cum_as_of is not None:
        fy_of_date = cum_as_of.year if cum_as_of.month >= 4 else cum_as_of.year - 1
        if fy_of_date == fy_start:
            by_target = MONTHS[:FY_ORDER.index(cum_as_of.month)]
            if len(by_target) < len(completed):
                completed = by_target
    abbr = MONTHS[idx]
    if partial:
        label = f"Apr – {day} {abbr} {year}" if mon >= 4 else f"Apr {fy_start} – {day} {abbr} {year}"
    else:
        label = f"Apr–{abbr} {year}" if mon >= 4 else f"Apr {fy_start}–{abbr} {year}"
    return dict(label=label, completed=completed,
                completedLabel=(f"{completed[0]}–{completed[-1]}" if completed else None), endYear=year)


def window_label(months, fy_start):
    """['Apr'..'Nov'], 2025 -> 'Apr–Nov 2025'; a window into Jan-Mar ->
    'Apr 2025–Jan 2026'."""
    if not months:
        return None
    last = months[-1]
    if MONTHS.index(last) <= 8:
        return f"{months[0]}–{last} {fy_start}"
    return f"{months[0]} {fy_start}–{last} {fy_start + 1}"


# ---------------------------------------------------------------- placement
def _agency_label(text):
    t = re.sub(r'\s+', '', str(text)).upper()
    if '/CN/' in t or t.startswith('DYCE/CN') or t.startswith('DY.CE/CN'):
        return 'Construction', re.sub(r'^DY\.?CE', 'Dy.CE', re.sub(r'\s+', '', str(text)), flags=re.I)
    return 'Other agency', str(text).strip()


def build_placements(machines, dps_payload):
    """Daily Progress Sr.DEN sheet -> {machine name: placement}. Exact name
    first (keeps the two T-28s apart), then a unique alias-aware key."""
    rows = (dps_payload or {}).get('machines') or []
    by_exact, by_key = {}, defaultdict(list)
    for r in rows:
        if not r.get('machine'):
            continue
        by_exact[_ek(r['machine'])] = r
        by_key[ph.machine_key_aliased(ph.norm_machine(r['machine']))].append(r)
    out = {}
    for m in machines:
        name = m['machine']
        r = by_exact.get(_ek(name))
        if r is None:
            hits = by_key.get(ph.machine_key_aliased(ph.norm_machine(name))) or []
            r = hits[0] if len(hits) == 1 else None
        status = str(m.get('status') or '')
        if r is not None and r.get('srDen'):
            key = ph.canon_srden(r.get('division'), r.get('srDen'))
            if key:
                out[name] = dict(kind='Sr.DEN', key=key, div=r.get('division'))
            else:
                kind, label = _agency_label(r['srDen'])
                out[name] = dict(kind=kind, key=label, div=r.get('division') if r.get('division') in DIVS else None)
        elif status.startswith('Deputed'):
            out[name] = dict(kind='Deputed', key=status.split('-', 1)[-1] or 'outside SWR', div=None)
        elif r is not None and r.get('division') in DIVS:
            out[name] = dict(kind='Division only', key=None, div=r.get('division'))
        elif m.get('workingAt') in DIVS:
            out[name] = dict(kind='Division only', key=None, div=m.get('workingAt'))
        else:
            out[name] = dict(kind='Not placed', key=None, div=None)
    return out


# ---------------------------------------------------------------- sheet rows
def _sheet_rows(cum_payload):
    years = (cum_payload or {}).get('years') or {}
    keys = sorted(years)
    cur = years.get(keys[-1]) if keys else None
    prior = years.get(keys[0]) if len(keys) > 1 else None
    return keys, cur, prior


def _row_index(rows):
    """{alnum(name): [machine rows]} and {alnum(SecondaryOf): secondary row}."""
    mach, sec = defaultdict(list), {}
    for r in rows or []:
        if r.get('RowType') == 'machine' and r.get('Machine'):
            mach[_ek(r['Machine'])].append(r)
        elif r.get('RowType') == 'secondary' and r.get('SecondaryOf'):
            sec[_ek(r['SecondaryOf'])] = r
    return mach, sec


def sheet_total_blocks(rows):
    """The sheet's own total rows, each tied to the machine types of the block
    above it: [{label, unit, types, a, t, p, plainTrack}]."""
    out, block, closed = [], [], False
    for r in rows or []:
        rt = r.get('RowType')
        if rt == 'machine' and r.get('Machine'):
            if closed:
                block, closed = [], False
            block.append(r)
        elif rt == 'total':
            label = str(r.get('Sl. No') or '').strip()
            mu = re.search(r'\(([^)]+)\)', label)
            unit = ph.norm_unit(mu.group(1)) if mu else None
            grand = bool(re.search(r'\bGT\b|GT-|grand|plain\s*track|tamping-cumulative', label, re.I))
            types = sorted({ph.disp_type(ph.mtype_of(str(x['Machine']).strip())) for x in block}) if not grand else []
            out.append(dict(label=label, unit=unit, types=types, grand=grand,
                            plainTrack=bool(re.search(r'plain\s*track', label, re.I)),
                            a=num(r.get('Actual prog.')), t=num(r.get('Target')), p=num(r.get('% of Prog.'))))
            closed = True
    return out


# ---------------------------------------------------------------- per machine
def _state(t, a, pct, raw_t, raw_p):
    if isinstance(raw_t, str) and raw_t.strip().startswith('#'):
        return f"sheet shows {raw_t.strip()} in target"
    if t is None:
        return 'target blank'
    if t == 0:
        return 'no target to date'
    if a is None:
        return 'progress not entered'
    if pct is None:
        if isinstance(raw_p, str) and raw_p.strip().startswith('#'):
            return f"sheet shows {raw_p.strip()} in %"
        return '% blank in sheet'
    return 'assessed'


def machine_measures(m, cur_mach, cur_sec):
    """Main measure + any second measure (BCM T/O) as separate entries."""
    key = _ek(m['machine'])
    rows = cur_mach.get(key) or []
    raw = rows[0] if len(rows) == 1 else {}
    out = []
    a, t, p = num(m.get('actualToDate')), num(m.get('targetToDate')), num(m.get('pct'))
    out.append(dict(machine=m['machine'], label=m['machine'], type=m['type'], unit=ph.norm_unit(m.get('unit')), main=True,
                    a=a, t=t, sheet=p, months=[m.get(k) for k in KEYS],
                    state=_state(t, a, p, raw.get('Target'), raw.get('% of Prog.'))))
    s = m.get('secondary')
    if s:
        sraw = cur_sec.get(key) or {}
        sp = num(sraw.get('% of Prog.'))
        sa, st = num(s.get('actualToDate')), num(s.get('targetToDate'))
        out.append(dict(machine=m['machine'], label=f"{m['machine']} ({s['unit']})", type=m['type'], unit=ph.norm_unit(s.get('unit')),
                        main=False, a=sa, t=st, sheet=sp, months=[s.get(k) for k in KEYS],
                        state=_state(st, sa, sp, sraw.get('Target'), sraw.get('% of Prog.'))))
    for r in out:
        ok = r['state'] == 'assessed'
        r['shown'] = r['sheet'] if ok else None
        r['onTarget'] = (r['shown'] >= 1) if ok else None
        r['calc'] = (r['a'] / r['t']) if (ok and r['t']) else None
        r['pctMismatch'] = ok and not pct_agrees(r['a'], r['t'], r['sheet'])
        r['sumMismatch'] = ok and not sum_agrees(r['months'], r['a'])
    return out


# ---------------------------------------------------------------- YoY
def _prior_lookup(prior_rows):
    exact, by_key, by_alias = defaultdict(list), defaultdict(list), defaultdict(list)
    for r in prior_rows or []:
        if r.get('RowType') == 'machine' and r.get('Machine'):
            nm = str(r['Machine']).strip()
            exact[_ek(nm)].append(r)
            by_key[ph.machine_key(nm)].append(r)
            by_alias[ph.machine_key_aliased(nm)].append(r)

    def find(name):
        for idx, k in ((exact, _ek(name)), (by_key, ph.machine_key(name)),
                       (by_alias, ph.machine_key_aliased(name))):
            hits = idx.get(k) or []
            if len(hits) == 1:
                return hits[0]
            if len(hits) > 1:
                return None
        return None
    return find


def _wsum(r, window):
    vals = [r.get(k) for k in window]
    nums = [v for v in vals if num(v) is not None]
    return (sum(nums) if nums else None), [v for v in vals if isinstance(v, str)]


def machine_yoy(m, window, cur_mach, prior_find):
    cur_rows = cur_mach.get(_ek(m['machine'])) or []
    cur = cur_rows[0] if len(cur_rows) == 1 else None
    c = sum(v for v in (m.get(k.lower()) for k in window) if num(v) is not None) if window else None
    if c is not None and not any(num(m.get(k.lower())) is not None for k in window):
        c = None
    ctxt = _wsum(cur, window)[1] if cur else []
    unit = ph.norm_unit(m.get('unit'))
    pr = prior_find(m['machine'])
    base = dict(machine=m['machine'], type=m['type'], unit=unit, cur=c, prior=None, priorUnit=None)
    if any('NEW M/C' in str(t).upper() for t in ctxt):
        return dict(base, status='new this year per sheet note')
    if pr is None:
        return dict(base, status='name not found last year')
    p, _ = _wsum(pr, window)
    notes = ' '.join(str(v) for v in pr.values() if isinstance(v, str)).upper()
    punit = ph.norm_unit(pr.get('Unit'))
    if ('COMMISSIONED' in notes or 'NEW M/C' in notes) and p in (None, 0):
        status = "not in service in last year's period"
    elif punit != unit:
        status = 'measure changed'
    elif not (num(pr.get('Target')) and pr.get('Target') > 0):
        status = 'no target last year'
    elif p is None:
        status = 'no last-year figure'
    else:
        status = 'comparable'
    return dict(base, status=status, prior=p, priorUnit=punit)


OVERALL_STATUSES = ('comparable', "not in service in last year's period", 'new this year per sheet note')


def yoy_group(yrows):
    comp = [r for r in yrows if r['status'] == 'comparable']
    lfl = (sum(r['prior'] for r in comp), sum(r['cur'] or 0 for r in comp), len(comp))
    ov = [r for r in yrows if r['status'] in OVERALL_STATUSES]
    overall = (sum(r['prior'] or 0 for r in ov), sum(r['cur'] or 0 for r in ov))
    return dict(lfl=lfl, overall=overall)


# ---------------------------------------------------------------- scopes
class Builder:
    def __init__(self, machines, cum_payload, dps_payload, cum_as_of, fy_start, data_as_on):
        self.machines = machines
        keys, cur, prior = _sheet_rows(cum_payload)
        self.cur_rows = (cur or {}).get('rows') or []
        self.prior_rows = (prior or {}).get('rows') or []
        self.period = period_info((cur or {}).get('title'), cum_as_of, fy_start)
        self.fy_start = fy_start
        self.data_as_on = data_as_on
        self.dps_as_of = (dps_payload or {}).get('asOfDate')
        cur_mach, cur_sec = _row_index(self.cur_rows)
        self.cur_mach = cur_mach
        self.place = build_placements(machines, dps_payload)
        self.meas = {m['machine']: machine_measures(m, cur_mach, cur_sec) for m in machines}
        prior_units = defaultdict(set)
        for r in self.prior_rows:
            if r.get('RowType') == 'machine' and r.get('Machine'):
                prior_units[ph.disp_type(ph.mtype_of(str(r['Machine']).strip()))].add(ph.norm_unit(r.get('Unit')))
        self.prior_units = prior_units
        find = _prior_lookup(self.prior_rows)
        win = self.period['completed']
        self.yoy = {m['machine']: machine_yoy(m, win, cur_mach, find) for m in machines}
        self.blocks = sheet_total_blocks(self.cur_rows)
        self.checks = []

    def measure_changed(self, typ, unit):
        pu = self.prior_units.get(typ)
        return bool(pu) and unit not in pu

    # ---- one group of machines
    def stats(self, ms, use_sheet_totals=False):
        G = {}
        for g in ('Tamping', 'Non-Tamping'):
            gm = [m for m in ms if m.get('tamping') == g]
            types = OrderedDict()
            for m in gm:
                for r in self.meas[m['machine']]:
                    if r['state'] != 'assessed':
                        continue
                    d = types.setdefault((r['type'], r['unit']), dict(type=r['type'], unit=r['unit'], main=r['main'], a=0.0, t=0.0, n=0, rows=[]))
                    d['a'] += r['a']; d['t'] += r['t']; d['n'] += 1; d['rows'].append(r)
            for d in types.values():
                d['p'] = d['a'] / d['t'] if d['t'] else None
                d['fromSheet'] = False
                if d['n'] == 1 and d['rows'][0]['shown'] is not None:
                    d['p'] = d['rows'][0]['shown']; d['fromSheet'] = True
                if use_sheet_totals:
                    self._sheet_override(d, [m for m in gm if m['type'] == d['type']])
                d['on'] = d['p'] is not None and d['p'] >= 1
                d['changed'] = self.measure_changed(d['type'], d['unit'])
            mains = [d for d in types.values() if d['main']]
            phys = [m for m in gm if self.meas[m['machine']][0]['state'] == 'assessed']
            G[g] = dict(machines=len(gm), types=types, typesN=len(mains), typesOn=sum(1 for d in mains if d['on']),
                        machinesN=len(phys), machinesOn=sum(1 for m in phys if self.meas[m['machine']][0]['onTarget']))
            if g == 'Tamping':
                comb = [d for d in mains if d['unit'] == 'Km' and not d['changed']]
                a = sum(d['a'] for d in comb); t = sum(d['t'] for d in comb)
                km = dict(a=a, t=t, p=(a / t if t else None), types=sorted(d['type'] for d in comb), fromSheet=False)
                if use_sheet_totals and comb:
                    gt = [b for b in self.blocks if b['plainTrack']]
                    kt = set(km['types'])
                    rows = [self.meas[m['machine']][0] for m in gm if m['type'] in kt]
                    a_all = sum(r['a'] for r in rows if r['a'] is not None)
                    if len(gt) == 1 and gt[0]['p'] is not None and gt[0]['a'] is not None and abs(gt[0]['a'] - a_all) <= 0.5 + 0.01 * len(rows):
                        km.update(a=gt[0]['a'], t=gt[0]['t'], p=gt[0]['p'], fromSheet=True, sheetLabel=gt[0]['label'])
                    elif gt:
                        self.checks.append(f"Progress — '{gt[0]['label']}' row: Actual {fq(gt[0]['a'])} does not equal the sum of the "
                                           f"{', '.join(km['types'])} machine rows ({fq(a_all)}); the website uses the machine rows.")
                G[g]['km'] = km
                G[g]['separate'] = [d for d in mains if d not in comb]
        return G

    def _sheet_override(self, d, type_machines):
        """Fleet only: use the sheet's own block total row for a type when the
        block is exactly that type and its actual matches the machine rows."""
        unit_rows = [b for b in self.blocks if not b['grand'] and b['types'] == [d['type']]]
        if d['main']:
            cand = [b for b in unit_rows if b['unit'] in (None, d['unit'])]
            if len(cand) > 1:
                cand = [b for b in cand if b['unit'] == d['unit']]
        else:
            cand = [b for b in unit_rows if b['unit'] == d['unit']]
        if len(cand) != 1 or cand[0]['p'] is None or cand[0]['a'] is None:
            return
        b = cand[0]
        rows = [r for m in type_machines for r in self.meas[m['machine']] if r['main'] == d['main'] and r['unit'] == d['unit']]
        all_a = sum(r['a'] for r in rows if r['a'] is not None)
        if abs(b['a'] - all_a) <= 0.5 + 0.01 * len(rows):
            d.update(a=b['a'], t=b['t'], p=b['p'], fromSheet=True)
        else:
            self.checks.append(f"Progress — '{b['label']}' row for {d['type']}: Actual {fq(b['a'])} does not equal the sum of its machine rows "
                               f"({fq(all_a)}); the website uses the machine rows.")

    # ---- JSON for the website
    def scope_json(self, label, kind, ms, use_sheet_totals=False):
        G = self.stats(ms, use_sheet_totals)
        T, N = G['Tamping'], G['Non-Tamping']

        def tl(d):
            return dict(type=d['type'], unit=d['unit'], a=round(d['a'], 3), t=round(d['t'], 3), p=d['p'], pText=pct_text(d['p']),
                        on=d['on'], fromSheet=d['fromSheet'], main=d['main'])
        below = sorted([r for m in ms for r in self.meas[m['machine']] if r['state'] == 'assessed' and not r['onTarget']],
                       key=lambda r: r['shown'])
        na = OrderedDict()
        for m in ms:
            for r in self.meas[m['machine']]:
                if r['state'] != 'assessed':
                    na.setdefault(r['state'], []).append(r['label'])
        km = T.get('km') or {}
        return dict(
            label=label, kind=kind, machines=[m['machine'] for m in ms], machineCount=len(ms), statusText=status_split(ms),
            tamping=dict(km=dict(km, pText=pct_text(km.get('p'))) if km.get('t') else None,
                         separate=[tl(d) for d in T.get('separate', [])], types=[tl(d) for d in T['types'].values()],
                         typesOn=T['typesOn'], typesN=T['typesN'], machinesOn=T['machinesOn'], machinesN=T['machinesN']),
            nonTamping=dict(types=[tl(d) for d in N['types'].values()], typesOn=N['typesOn'], typesN=N['typesN'],
                            machinesOn=N['machinesOn'], machinesN=N['machinesN']),
            below=[dict(label=r['label'], machine=r['machine'], unit=r['unit'], a=r['a'], t=r['t'], p=r['shown'], pText=pct_text(r['shown']))
                   for r in below],
            notAssessed=[dict(state=k, machines=v) for k, v in na.items()],
            yoy=self.yoy_json(ms, T),
        ), G

    def yoy_json(self, ms, T):
        win = self.period['completed']
        if not win:
            return None
        km_types = set((T.get('km') or {}).get('types') or [])
        out = dict(window=f"{win[0]}–{win[-1]}", lines=[], ntDown=[], ntUp=[], notCompared=[])

        def line(label, rows, unit):
            g = yoy_group(rows)
            p0, c0, n0 = g['lfl']; po, co = g['overall']
            if not po:
                return None
            if abs(po - p0) < 1e-6 and abs(co - c0) < 1e-6:
                return dict(label=label, unit=unit, prior=p0, cur=c0, pct=(c0 - p0) / p0 * 100, lfl=None, n=n0)
            return dict(label=label, unit=unit, prior=po, cur=co, pct=(co - po) / po * 100,
                        lfl=dict(prior=p0, cur=c0, pct=((c0 - p0) / p0 * 100) if p0 else None, n=n0), n=n0)
        l1 = line('Tamping Km', [self.yoy[m['machine']] for m in ms if m['type'] in km_types], 'Km')
        if l1:
            out['lines'].append(l1)
        for d in T.get('separate', []):
            rows = [self.yoy[m['machine']] for m in ms if m['type'] == d['type'] and m.get('tamping') == 'Tamping']
            lx = line(f"{d['type']} {UNIT_WORD.get(d['unit'], d['unit'])}", rows, d['unit'])
            if lx:
                out['lines'].append(lx)
        tt = defaultdict(lambda: [0.0, 0.0])
        for m in ms:
            r = self.yoy[m['machine']]
            if m.get('tamping') == 'Non-Tamping' and r['status'] == 'comparable' and r['prior']:
                d = tt[(r['type'], r['unit'])]; d[0] += r['prior']; d[1] += r['cur'] or 0
        out['ntDown'] = sorted([[k[0], (v[1] - v[0]) / v[0] * 100] for k, v in tt.items() if v[1] < v[0]], key=lambda x: x[1])
        out['ntUp'] = sorted({k[0] for k, v in tt.items() if v[1] >= v[0]})
        out['ntAny'] = bool(tt)
        for m in ms:
            r = self.yoy[m['machine']]
            if r['status'] != 'comparable' and (r['cur'] or r['prior']):
                st = r['status'] if r['status'] != 'measure changed' else f"unit changed {r['priorUnit']} → {r['unit']}"
                out['notCompared'].append(dict(machine=r['machine'], status=st))
        return out


def status_split(ms):
    from collections import Counter
    def lab(m):
        s = str(m.get('status') or '')
        if s == 'Active':
            return 'working'
        if s in ('IOH', 'POH'):
            return 'under ' + s
        return s.lower()
    c = Counter(lab(m) for m in ms)
    if ms and c.get('working') == len(ms):
        return 'all working'
    parts = [f"{c['working']} working"] if c.get('working') else []
    parts += [f"{v} {k}" for k, v in c.items() if k != 'working']
    return ', '.join(parts)


# ---------------------------------------------------------------- messages
def progress_message(title, S, period_label, data_as_on, max_list=5):
    L = [f"*Progress vs Target — {title}*", f"Cumulative {period_label}, against pro-rata target | data as on {data_as_on}",
         f"Machines: {S['machineCount']} ({S['statusText']})", '']
    T, N = S['tamping'], S['nonTamping']
    if T['typesN']:
        L.append('*Tamping*')
        km = T['km']
        if km:
            short = km['t'] - km['a']
            gap = f"short by {fq(short, 'Km')}" if short > 0 else f"ahead by {fq(-short, 'Km')}"
            L.append(f"Km ({', '.join(km['types'])}): {fq(km['a'])} of {fq(km['t'], 'Km')} = {km['pText']} ({gap})")
        for d in T['separate']:
            short = d['t'] - d['a']
            gap = f"short by {fq(short, d['unit'])}" if short > 0 else f"ahead by {fq(-short, d['unit'])}"
            word = UNIT_WORD.get(d['unit'], d['unit'])
            L.append(f"{d['type']} ({word}): {fq(d['a'])} of {fq(d['t'], d['unit'])} = {d['pText']} ({gap})")
        L.append(f"On target: {T['typesOn']} of {T['typesN']} {pl('type', T['typesN'])} | {T['machinesOn']} of {T['machinesN']} {pl('machine', T['machinesN'])}")
        L.append('')
    if N['typesN']:
        L.append('*Non-tamping* (each type in its own unit)')
        byt = OrderedDict()
        for d in sorted(N['types'], key=lambda d: (d['type'], not d['main'])):
            byt.setdefault(d['type'], []).append(d)
        for typ, ds in byt.items():
            L.append(f"{typ}: " + ' | '.join(f"{fq(d['a'])} of {fq(d['t'], d['unit'])} = {d['pText']}" for d in ds))
        L.append(f"On target: {N['typesOn']} of {N['typesN']} {pl('type', N['typesN'])} | {N['machinesOn']} of {N['machinesN']} {pl('machine', N['machinesN'])}")
        L.append('')
    rows = S['below']
    if rows:
        L.append(f"*Below pro-rata target* (lowest first{'' if len(rows) <= max_list else f'; {max_list} of {len(rows)} entries'})")
        for i, r in enumerate(rows[:max_list], 1):
            L.append(f"{i}. {r['label']} — {r['pText']} ({fq(r['a'])} of {fq(r['t'], r['unit'])})")
        if len(rows) > max_list:
            L.append(f"+{len(rows) - max_list} more — full list in SAMARTH")
        L.append('')
    if S['notAssessed']:
        L.append('*Not assessed*: ' + '; '.join(f"{x['state']} — {', '.join(x['machines'])}" for x in S['notAssessed']))
        L.append('')
    Y = S['yoy']
    if Y:
        L.append(f"*Year-on-Year* (machines now here; {Y['window']} last year vs this year)")
        for ln in Y['lines']:
            u = ln['unit']
            if ln['lfl'] is None:
                L.append(f"{ln['label']}: {fq(ln['prior'])} → {fq(ln['cur'])} {u} ({ln['pct']:+.1f}%)" + (f", all {ln['n']} machines comparable" if ln['n'] > 1 else ''))
            else:
                lf = ln['lfl']
                lfl = f"{fq(lf['prior'])} → {fq(lf['cur'])} {u} ({lf['pct']:+.1f}%) like-for-like ({lf['n']} {pl('machine', lf['n'])})" if lf['pct'] is not None else 'no like-for-like machines'
                L.append(f"{ln['label']}: {fq(ln['prior'])} → {fq(ln['cur'])} {u} ({ln['pct']:+.1f}%) overall; {lfl}")
        if Y['ntAny']:
            L.append('Non-tamping: ' + ('down — ' + ', '.join(f"{t} {p:+.1f}%" for t, p in Y['ntDown']) if Y['ntDown'] else 'none down')
                     + (f" | up — {', '.join(Y['ntUp'])}" if Y['ntUp'] else ''))
        if Y['notCompared']:
            L.append('Not compared: ' + '; '.join(f"{r['machine']} ({r['status']})" for r in Y['notCompared']))
        L.append('')
    L.append("*Request:* please review progress with the machines listed above to close the gap against pro-rata target.")
    L.append('')
    L.append('— Dy.CE/TM, SWR')
    return '\n'.join(L)


# ---------------------------------------------------------------- entry point
SR_ORDER = {'UBL': 0, 'SBC': 1, 'MYS': 2}


def build_metrics(machines, cum_payload, dps_payload, cum_as_of, fy_start, data_as_on):
    B = Builder(machines, cum_payload, dps_payload, cum_as_of, fy_start, data_as_on)
    scopes, messages = OrderedDict(), OrderedDict()
    fleet, _ = B.scope_json('SWR fleet', 'fleet', machines, use_sheet_totals=True)
    scopes['fleet'] = fleet
    for d in DIVS:
        scopes[f'W:{d}'], _ = B.scope_json(d, 'division-working', [m for m in machines if B.place[m['machine']]['div'] == d])
    others = OrderedDict()
    for m in machines:
        pl_ = B.place[m['machine']]
        if pl_['div'] is None:
            lab = f"Deputed — {pl_['key']}" if pl_['kind'] == 'Deputed' else 'Not placed'
            others.setdefault(lab, []).append(m)
    for lab, ms in others.items():
        scopes[f'W:{lab}'], _ = B.scope_json(lab, 'division-working-other', ms)
    for d in DIVS:
        scopes[f'H:{d}'], _ = B.scope_json(d, 'division-home', [m for m in machines if m.get('homeDiv') == d])
    rest = [m for m in machines if m.get('homeDiv') not in DIVS]
    if rest:
        scopes['H:Other'], _ = B.scope_json('Home division not recorded', 'division-home-other', rest)
    # jurisdictions: Sr.DEN keys in UBL/SBC/MYS order, then Construction, then other agencies
    jur = OrderedDict()
    for m in machines:
        pl_ = B.place[m['machine']]
        if pl_['kind'] in ('Sr.DEN', 'Construction', 'Other agency'):
            jur.setdefault((pl_['kind'], pl_['key']), []).append(m)
    kind_rank = {'Sr.DEN': 0, 'Construction': 1, 'Other agency': 2}
    order = sorted(jur, key=lambda k: (kind_rank[k[0]], SR_ORDER.get(str(k[1]).split()[0], 9), str(k[1])))
    for kind, key in order:
        S, _ = B.scope_json(key, kind, jur[(kind, key)])
        scopes[key] = S
        messages[key] = progress_message(key, S, B.period['label'], data_as_on)
    for m in machines:
        for r in B.meas[m['machine']]:
            if r['pctMismatch']:
                B.checks.append(f"Progress — {r['label']}: '% of Prog.' shows {pct_text(r['sheet'])}; Actual {fq(r['a'])} of Target "
                                f"{fq(r['t'], r['unit'])} = {pct_text(r['calc'])}")
            if r['sumMismatch']:
                B.checks.append(f"Progress — {r['label']}: the monthly entries do not add up to 'Actual prog.' ({fq(r['a'])})")
            if r['state'].startswith('sheet shows'):
                B.checks.append(f"Progress — {r['label']}: {r['state']}")
    mach = OrderedDict()
    for m in machines:
        ms_ = B.meas[m['machine']]
        mach[m['machine']] = dict(
            placement=B.place[m['machine']],
            measures=[dict(label=r['label'], unit=r['unit'], main=r['main'], a=r['a'], t=r['t'], p=r['shown'], pText=pct_text(r['shown']),
                           state=r['state'], onTarget=r['onTarget']) for r in ms_],
            yoy=B.yoy[m['machine']])
    return dict(
        version=1, periodLabel=B.period['label'], yoyMonths=B.period['completed'],
        yoyWindow=B.period['completedLabel'], fyStart=fy_start, dataAsOn=data_as_on, jurisdictionAsOf=B.dps_as_of,
        machines=mach, scopes=scopes, messages=messages,
        jurisdictionKeys=list(messages.keys()), checks=B.checks)


# ---------------------------------------------------------------- shortfall sheet checks
SF_MSIDE = ['IOH/ POH', 'Under Repair', 'Sch. Maintenance', 'M/c Staff account', 'Shift change']
SF_DSIDE = ['Block not given', 'Block Not Planned', 'Bad weather', 'M/c Shifting', 'Depot work', 'TXR Examination', 'Others']


def _hget(r, name):
    """Header lookup tolerant of spacing/case differences in the sheet's labels."""
    if name in r:
        return r[name]
    want = re.sub(r'[^a-z%]', '', name.lower())
    for k, v in r.items():
        if re.sub(r'[^a-z%]', '', str(k).lower()) == want:
            return v
    return None


def shortfall_checks(raw):
    """Rows of the Shortfall Reasons 'Machine wise short fall' table whose own
    figures disagree (option 9A(a): the messages show only the sheet's
    figures; these go to the admin-only check list). Division sub-rows (a
    machine that worked in more than one division) are named by machine and
    division."""
    out = []
    mws = (raw or {}).get('machineWiseShortfall') or {}
    for slot in ('tamping', 'nonTamping'):
        block = mws.get(slot) or {}
        name = None
        for r in block.get('rows') or []:
            if r.get('rowType') == 'total':
                av = num(_hget(r, '%ge machine availability'))
                if av is not None and av > 1:
                    out.append(f"Shortfall — '{r.get('group') or ''} Total' row: '% machine availability' shows {av * 100:.1f}%")
                name = None
                continue
            if r.get('rowType') != 'machine':
                continue
            nm = _hget(r, 'Machine Type & No.')
            if nm:
                name = str(nm).strip()
            where = (name or '?') + ('' if nm else f" ({_hget(r, 'Div')} row)")
            ms_ = sum(num(_hget(r, k)) or 0 for k in SF_MSIDE); mt = num(_hget(r, 'Total down Days'))
            ds_ = sum(num(_hget(r, k)) or 0 for k in SF_DSIDE); dt = num(_hget(r, 'Div down days'))
            if mt is None or abs(ms_ - mt) >= 0.5:
                out.append(f"Shortfall — {where}: machine-side reasons add up to {fq(ms_)} d; 'Total down Days' shows {'blank' if mt is None else fq(mt)}")
            if dt is None or abs(ds_ - dt) >= 0.5:
                out.append(f"Shortfall — {where}: division-side reasons add up to {fq(ds_)} d; 'Div down days' shows {'blank' if dt is None else fq(dt)}")
            A, M, G = num(_hget(r, 'Total days')), num(_hget(r, 'M/c made available')), num(_hget(r, 'Block Granted'))
            pa, pu = num(_hget(r, '%ge machine availability')), num(_hget(r, '%ge machine utilisation'))
            if A is not None and M is not None and M > A:
                out.append(f"Shortfall — {where}: 'M/c made available' {fq(M)} is more than 'Total days' {fq(A)}")
            if A and M is not None and pa is not None and abs(M / A - pa) > 0.006:
                out.append(f"Shortfall — {where}: '% machine availability' shows {pa * 100:.0f}%; M/c made available ÷ Total days gives {M / A * 100:.1f}%")
            if M and G is not None and pu is not None and abs(G / M - pu) > 0.006:
                out.append(f"Shortfall — {where}: '% machine utilisation' shows {pu * 100:.0f}%; Block Granted ÷ M/c made available gives {G / M * 100:.1f}%")
            tdd = num(_hget(r, 'Total Down Days'))
            if A is not None and tdd is not None and tdd > A:
                out.append(f"Shortfall — {where}: 'Total Down Days' {fq(tdd)} is more than 'Total days' {fq(A)}")
    return out
