"""Answer pack for the SAMARTH Assistant (chat box). Added 3-Dec-2026,
Phase 1.

The Assistant on the website does not calculate anything itself and does
not use AI. Every answer is prepared here, in Python, from the same
payload the tabs are drawn from, so the Assistant can never disagree with
a tile or a table. The website only matches the question to the right
prepared answer (see the "Answer pack" block in index.html).

Phase 1 covers: where a machine is (Overview map), Progress vs Target,
Fleet Health (IOH/POH), Exceptions & Downtime, and a morning brief.

Every answer carries `tab`: the website shows it only if that person may
see that tab (admin-portal permissions).

Pure function of the payload; standard library only.
"""
import datetime
import re

import pipeline_helpers as ph

MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
TOP = 10            # lines shown in a list answer before "see full list"
DIV_SHORT = {'UBL': 'Hubballi', 'SBC': 'Bengaluru', 'MYS': 'Mysuru'}


# ---------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------
def key(name):
    """Same machine key on both sides (Python and the website's JS copy):
    'DUO-57434', 'duo 57434', 'DUO57434' -> 'DUO57434'; 'BRM 33' and 'PBR-33'
    -> 'PBR33'."""
    return ph.machine_key_aliased(ph.norm_machine(name) or '')


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _fmt(x):
    x = _num(x)
    if x is None:
        return '-'
    if abs(x) >= 100:
        return f"{x:,.0f}"
    return f"{x:,.1f}".rstrip('0').rstrip('.')


def _pct(p):
    p = _num(p)
    return '-' if p is None else f"{round(p * 100)}%"


def _loc(s):
    s = _short(s, 60)
    return re.sub(r'^at\s+', '', s, flags=re.I)


def _div(d):
    return DIV_SHORT.get(d, d or '-')


def _cat(m):
    """'tamping' / 'nontamping' from whichever field the source carries."""
    c = (m.get('cat') or m.get('tamping') or '').lower().replace('-', '').replace(' ', '')
    return 'tamping' if c == 'tamping' else 'nontamping'


def _cat_word(c):
    return 'tamping' if c == 'tamping' else 'non-tamping'


def _as_of_date(payload):
    s = (payload.get('meta') or {}).get('asOf') or ''
    for fmt in ('%d-%b-%Y', '%d.%m.%Y', '%Y-%m-%d'):
        try:
            return datetime.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return datetime.date.today()


def _month_label(d, add=0):
    y, m = d.year, d.month + add
    while m > 12:
        y, m = y + 1, m - 12
    return f"{MONTHS[m - 1]}-{str(y)[2:]}"


def _short(s, n=220):
    s = re.sub(r'\s+', ' ', str(s or '')).strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'


def _list_text(head, lines, total=None):
    out = head
    shown = lines[:TOP]
    if shown:
        out += '\n' + '\n'.join('• ' + x for x in shown)
    more = (total if total is not None else len(lines)) - len(shown)
    if more > 0:
        out += f"\n…and {more} more."
    return out


# ---------------------------------------------------------------------
# the pack
# ---------------------------------------------------------------------
def build_assistant_pack(payload):
    p = payload or {}
    meta = p.get('meta') or {}
    prog = p.get('progress') or {}
    fleet = p.get('fleet') or {}
    exc = p.get('exceptions') or {}
    nm = p.get('networkMap') or {}
    sched = ((fleet.get('iohPohSchedule') or {}).get('currentYear') or {})
    events = sched.get('events') or []
    today = _as_of_date(p)
    period = meta.get('periodCovered') or 'this financial year'
    map_date = nm.get('asOfDate') or meta.get('asOf')
    exc_day = exc.get('latestDayLabel') or meta.get('asOf')

    machines = {}   # key -> record

    # Package B (13-Dec-2026): when the pipeline has built progress.metrics,
    # the Assistant quotes the same figures as the website -- the sheet's own
    # % for each machine (the user's decision: "my excel sheet calculation
    # supersedes"), Tamping in Km with UNI in turnouts kept apart, and
    # jurisdictions from the Daily Progress sheet (incl. Dy.CE/CN, agencies).
    mx = prog.get('metrics') or {}
    mx_mach = mx.get('machines') or {}

    def _mx_main(m):
        e = mx_mach.get(m.get('machine'))
        if not e or not e.get('measures'):
            return None
        return e['measures'][0]

    def rec(name, kind_hint=None):
        k = key(name)
        if not k:
            return None
        r = machines.setdefault(k, dict(name=name, parts={}))
        return r

    # --- progress (the canonical machine list) ---
    for m in prog.get('machines') or []:
        r = rec(m.get('machine'))
        if r is None:
            continue
        r['name'] = m.get('machine')
        _pl = (mx_mach.get(m.get('machine')) or {}).get('placement') or {}
        r.update(type=ph.disp_type(m.get('type') or ''), typeName=m.get('typeFullName') or m.get('type'),
                 cat=_cat(m), div=m.get('div'), srden=(_pl.get('key') if _pl.get('kind') in ('Sr.DEN', 'Construction', 'Other agency') else None) if mx_mach else m.get('srden'))
        unit = m.get('unit') or ''
        _mm = _mx_main(m)
        if _mm is not None and _mm.get('state') != 'assessed':
            txt = (f"{period}: {_fmt(_mm.get('a'))} of {_fmt(_mm.get('t'))} {unit} target to date "
                   f"(not assessed: {_mm.get('state')}). Annual target {_fmt(m.get('annualTarget'))} {unit}.")
        elif _mm is not None:
            txt = (f"{period}: {_fmt(_mm.get('a'))} of {_fmt(_mm.get('t'))} {unit} "
                   f"target to date ({_mm.get('pText')}). Annual target {_fmt(m.get('annualTarget'))} {unit}.")
        elif _num(m.get('targetToDate')):
            a, t = _num(m.get('actualToDate')), _num(m.get('targetToDate'))
            pc = (a / t) if a is not None else _num(m.get('pct'))
            txt = (f"{period}: {_fmt(a)} of {_fmt(t)} {unit} "
                   f"target to date ({_pct(pc)}). Annual target {_fmt(m.get('annualTarget'))} {unit}.")
        else:
            txt = f"No progress target recorded for {period}. Status: {m.get('status') or '-'}."
        if m.get('status') and m.get('status') != 'Active':
            txt += f" Current status: {m.get('status')}."
        r['parts']['prog'] = dict(text=txt, tab='progress')

    # --- today's position (Overview map) ---
    stations = {}
    for code, st in (nm.get('stations') or {}).items():
        lines, nt, nn = [], 0, 0
        for m in st.get('machines') or []:
            c = _cat(m)
            nt, nn = nt + (c == 'tamping'), nn + (c != 'tamping')
            lines.append(f"{m.get('machine')} ({_cat_word(c)})")
            r = rec(m.get('machine'))
            if r is None:
                continue
            r.setdefault('type', ph.disp_type(m.get('type') or ''))
            r.setdefault('cat', c)
            r.setdefault('div', m.get('div'))
            bits = [f"At {code} ({_div(st.get('div'))} Division)"]
            if m.get('srDen'):
                bits.append(f"Sr.DEN/{m['srDen']}")
            txt = ', '.join(bits) + f", as on {map_date}."
            if m.get('block'):
                txt += f" Block: {_short(m['block'], 80)}."
            if m.get('workDone'):
                txt += f" Work: {_short(m['workDone'], 120)}."
            r['parts']['loc'] = dict(text=txt, tab='overview', station=code)
        head = (f"{code} ({_div(st.get('div'))} Division), as on {map_date}: {len(lines)} machine(s)"
                f" ({nt} tamping, {nn} non-tamping).")
        stations[code] = dict(text=_list_text(head, lines), tab='overview', station=code)
    for m in nm.get('unmatched') or []:
        r = rec(m.get('machine'))
        if r is None or 'loc' in r['parts']:
            continue
        where = m.get('stabledAt') or 'not given'
        r['parts']['loc'] = dict(text=f"Stabled at {where} as on {map_date} (this place is not on the map).",
                                 tab='overview')

    # --- exceptions (today's open exceptions) ---
    exc_rows = []
    for e in exc.get('latest') or []:
        r = rec(e.get('Machine'))
        days = e.get('DaysUnder')
        label = e.get('CategoryLabel') or e.get('Category') or 'Exception'
        txt = f"{label}"
        if e.get('UnderSince'):
            txt += f" since {e['UnderSince']}"
        if isinstance(days, (int, float)):
            txt += f" ({int(days)} days)"
        if e.get('Location'):
            txt += f" at {_loc(e['Location'])}"
        txt += f", as on {exc_day}."
        if e.get('Tentative'):
            txt += f" Expected back: {e['Tentative']}."
        if e.get('Remarks'):
            txt += f" Remarks: {_short(e['Remarks'], 260)}"
        if r is not None:
            r['parts']['exc'] = dict(text=txt, tab='exceptions')
            r.setdefault('div', e.get('Division'))
        exc_rows.append(dict(name=e.get('Machine'), label=label, days=days if isinstance(days, (int, float)) else None,
                             div=e.get('Division'), cat=e.get('Category') or '', type=e.get('Type'),
                             since=e.get('UnderSince'), loc=e.get('Location')))

    # --- fleet health (IOH/POH) ---
    for ev in events:
        r = rec(ev.get('machine'))
        if r is None:
            continue
        txt = f"{ev.get('type')} planned {ev.get('month')} - {ev.get('status')}"
        if ev.get('location'):
            txt += f" at {ev['location']}"
        if ev.get('overdueMonths'):
            txt += f", {ev['overdueMonths']} month(s) overdue for release"
        if ev.get('completionDate'):
            txt += f", completed {ev['completionDate']}"
            if ev.get('totalDays') and ev.get('stipulatedDays'):
                txt += f" in {ev['totalDays']} days (norm {ev['stipulatedDays']})"
        txt += '.'
        if ev.get('remarks'):
            txt += f" {_short(ev['remarks'], 120)}"
        old = r['parts'].get('fleet')
        r['parts']['fleet'] = dict(text=(old['text'] + '\n' + txt) if old else txt, tab='fleet')
    for o in fleet.get('iohPohOverdue') or []:
        r = rec(o.get('machine'))
        if r is None:
            continue
        bits = []
        if o.get('overdueIOHMonths') is not None:
            bits.append(f"IOH overdue by {_fmt(-o['overdueIOHMonths'])} months (last IOH {o.get('lastIOHDate') or '-'})")
        if o.get('overduePOHMonths') is not None:
            bits.append(f"POH overdue by {_fmt(-o['overduePOHMonths'])} months (last POH {o.get('lastPOHDate') or '-'})")
        txt = 'As per norms: ' + '; '.join(bits) + '.'
        old = r['parts'].get('fleet')
        r['parts']['fleet'] = dict(text=(old['text'] + '\n' + txt) if old else txt, tab='fleet')

    # --- index for matching (full key, and number-only) ---
    by_number = {}
    for k in machines:
        mt = re.match(r'[A-Z]+(\d+)$', k)
        if mt:
            by_number.setdefault(mt.group(1), []).append(k)

    lists = {}
    # % worked out from the sheet's own actual / target-to-date figures (the
    # sheet's % column is occasionally wrong, e.g. 0% for 341 of 309 Km)
    for m in prog.get('machines') or []:
        a, t = _num(m.get('actualToDate')), _num(m.get('targetToDate'))
        _mm = _mx_main(m)
        if _mm is not None:
            m['_pct'] = _mm.get('p') if _mm.get('state') == 'assessed' else None
        else:
            m['_pct'] = (a / t) if (a is not None and t) else _num(m.get('pct'))
    active = [m for m in prog.get('machines') or []
              if m.get('status') == 'Active' and m.get('_pct') is not None and _num(m.get('targetToDate'))]

    def prog_line(m):
        return (f"{m['machine']} ({m.get('srden') or _div(m.get('div'))}): {_pct(m['_pct'])} "
                f"({_fmt(m.get('actualToDate'))} of {_fmt(m.get('targetToDate'))} {m.get('unit') or ''})")

    behind = sorted([m for m in active if m['_pct'] < 1], key=lambda m: m['_pct'])
    lists['behind'] = dict(tab='progress', text=_list_text(
        f"{len(behind)} of {len(active)} active machines are behind their target to date ({period}). Furthest behind:",
        [prog_line(m) for m in behind]))
    ahead = sorted([m for m in active if m['_pct'] >= 1], key=lambda m: -m['_pct'])
    lists['ahead'] = dict(tab='progress', text=_list_text(
        f"{len(ahead)} of {len(active)} active machines are at or ahead of their target to date ({period}). Furthest ahead:",
        [prog_line(m) for m in ahead]))

    scopes = mx.get('scopes') or {}

    def _scope_line(name, sc):
        bits = []
        km = (sc.get('tamping') or {}).get('km')
        if km:
            bits.append(f"Tamping {km.get('pText')} of target in Km ({', '.join(km.get('types') or [])})")
        for d in (sc.get('tamping') or {}).get('separate') or []:
            bits.append(f"{d['type']} {d.get('pText')} in {d['unit']}")
        nt = sc.get('nonTamping') or {}
        if nt.get('typesN'):
            bits.append(f"non-tamping {nt.get('typesOn')} of {nt.get('typesN')} types on target")
        return f"{name}: " + ('; '.join(bits) or 'no assessed targets') + f" ({sc.get('machineCount')} machines)"
    if scopes:
        div_lines = [_scope_line(k[2:], v) for k, v in scopes.items() if k.startswith('W:')]
        lists['divProgress'] = dict(tab='progress', text=_list_text(
            f"Division-wise progress, by the division each machine is working in ({period}):", div_lines))
    else:
        div_lines = [f"{_div(r.get('div'))}: {_pct(r.get('pct'))} of target to date ({r.get('count')} machines)"
                     for r in sorted(prog.get('divRollup') or [], key=lambda r: -(_num(r.get('pct')) or 0))]
        lists['divProgress'] = dict(tab='progress', text=_list_text(f"Division-wise progress ({period}):", div_lines))

    tr = prog.get('tampingRollup')
    t_lines = []
    if isinstance(tr, list):
        for r in tr:
            nm_ = r.get('tamping') or r.get('group') or r.get('key') or '-'
            t_lines.append(f"{nm_}: {_pct(r.get('pct'))} of target to date ({r.get('count')} machines)")
    elif isinstance(tr, dict):
        for nm_, r in tr.items():
            if isinstance(r, dict):
                t_lines.append(f"{nm_}: {_pct(r.get('pct'))} of target to date ({r.get('count')} machines)")
    fl = scopes.get('fleet')
    if fl:
        t_lines = []
        km = (fl.get('tamping') or {}).get('km')
        if km:
            t_lines.append(f"Tamping in Km ({', '.join(km.get('types') or [])}): {km.get('pText')} "
                           f"({_fmt(km.get('a'))} of {_fmt(km.get('t'))} Km)")
        for d in (fl.get('tamping') or {}).get('separate') or []:
            t_lines.append(f"{d['type']} ({d['unit']}, kept separate from Km): {d.get('pText')} ({_fmt(d.get('a'))} of {_fmt(d.get('t'))} {d['unit']})")
        nt = fl.get('nonTamping') or {}
        if nt.get('typesN'):
            t_lines.append(f"Non-tamping: {nt.get('typesOn')} of {nt.get('typesN')} types on target, "
                           f"{nt.get('machinesOn')} of {nt.get('machinesN')} machines (each type in its own unit)")
    if not t_lines:
        for c in ('tamping', 'nontamping'):
            grp = [m for m in active if _cat(m) == c]
            if grp:
                nb = sum(1 for m in grp if m['_pct'] < 1)
                t_lines.append(f"{_cat_word(c).capitalize()}: {len(grp)} active machines, {nb} behind target")
    lists['tampingProgress'] = dict(tab='progress', text=_list_text(f"Tamping vs non-tamping progress ({period}):", t_lines))

    # Sr.DEN groups (progress machines carry e.g. "UBL Sr.DEN/W")
    srden = {}
    if mx.get('jurisdictionKeys'):
        by_name = {m.get('machine'): m for m in prog.get('machines') or []}
        for s_ in mx['jurisdictionKeys']:
            srden[s_] = [by_name[n] for n in (scopes.get(s_) or {}).get('machines') or [] if n in by_name]
    else:
        for m in prog.get('machines') or []:
            s = m.get('srden')
            if s:
                srden.setdefault(s, []).append(m)
    srden_out = {}
    for s, ms in sorted(srden.items()):
        act = [m for m in ms if m in active]
        nb = sum(1 for m in act if m['_pct'] < 1)
        lines = [prog_line(m) if m in active else f"{m['machine']}: {m.get('status')}" for m in
                 sorted(ms, key=lambda m: (m.get('_pct') if m.get('_pct') is not None else 9))]
        srden_out[s] = dict(tab='progress', text=_list_text(
            f"{s}: {len(ms)} machine(s), {nb} of {len(act)} active behind target ({period}).", lines))

    # IOH/POH lists
    over_rel = [e for e in events if e.get('status') == 'Overdue for Release']
    over_rel.sort(key=lambda e: -(e.get('overdueMonths') or 0))
    lists['overdueRelease'] = dict(tab='fleet', text=_list_text(
        f"{len(over_rel)} machine(s) are overdue for release from IOH/POH this year:",
        [f"{e['machine']} ({e.get('type')}, {e.get('srden') or _div(e.get('division'))}): planned {e.get('month')}"
         + (f", {e['overdueMonths']} month(s) overdue" if e.get('overdueMonths') else '')
         + (f" - {_short(e['remarks'], 70)}" if e.get('remarks') else '') for e in over_rel]))
    this_m, next_m = _month_label(today), _month_label(today, 1)
    due = [e for e in events if e.get('month') in (this_m, next_m) and e.get('status') != 'Completed']
    lists['iohDue'] = dict(tab='fleet', text=_list_text(
        f"IOH/POH planned for {this_m} and {next_m} (not yet completed): {len(due)}",
        [f"{e['machine']} ({e.get('type')}, {e.get('month')}): {e.get('status')}"
         + (f" at {e['location']}" if e.get('location') else '') for e in due]))
    under = [r for r in exc_rows if r.get('type') == 'iohpoh']
    under.sort(key=lambda r: -(r['days'] or 0))
    lists['underIoh'] = dict(tab='exceptions', text=_list_text(
        f"{len(under)} machine(s) are under IOH/POH as on {exc_day}:",
        [f"{r['name']} ({_div(r.get('div'))}): since {r.get('since') or '-'}"
         + (f" ({int(r['days'])} days)" if r['days'] is not None else '') + (f" at {_loc(r['loc'])}" if r.get('loc') else '')
         for r in under]))
    od = fleet.get('iohPohOverdue') or []
    lists['overdueNorms'] = dict(tab='fleet', text=_list_text(
        f"{len(od)} machine(s) are overdue for IOH/POH as per norms:",
        [f"{o['machine']} ({_div(o.get('division'))}): "
         + '; '.join(([f"IOH {_fmt(-o['overdueIOHMonths'])} months"] if o.get('overdueIOHMonths') is not None else [])
                     + ([f"POH {_fmt(-o['overduePOHMonths'])} months"] if o.get('overduePOHMonths') is not None else []))
         for o in od]))

    # exceptions lists
    long_rows = sorted([r for r in exc_rows if r['days'] is not None], key=lambda r: -r['days'])
    not_working = [dict(days=int(r['days']), line=f"{r['name']} ({_div(r.get('div'))}): {r['label']}, {int(r['days'])} days")
                   for r in long_rows]
    cats = exc.get('latestCatCounts') or {}
    lists['excByCat'] = dict(tab='exceptions', text=_list_text(
        f"Open exceptions as on {exc_day}: {sum(cats.values())}",
        [f"{k}: {v}" for k, v in sorted(cats.items(), key=lambda kv: -kv[1])]))
    brk = [r for r in exc_rows if 'fail' in (r.get('cat') or '').lower() or 'break' in (r.get('cat') or '').lower()]
    lists['breakdowns'] = dict(tab='exceptions', text=_list_text(
        f"Machine failures / breakdowns reported as on {exc_day}: {len(brk)}",
        [f"{r['name']} ({_div(r.get('div'))}): {_short(r.get('cat'), 60)}" + (f" at {_loc(r['loc'])}" if r.get('loc') else '')
         for r in brk]))

    # counts by division (today's map)
    counts = {}
    for st in (nm.get('stations') or {}).values():
        for m in st.get('machines') or []:
            d = m.get('div') or st.get('div')
            c = counts.setdefault(d, dict(tamping=0, nontamping=0))
            c[_cat(m)] += 1
    for m in nm.get('unmatched') or []:
        c = counts.setdefault(m.get('div'), dict(tamping=0, nontamping=0))
        c[_cat(m)] += 1
    count_out = {d: dict(tab='overview', text=f"{_div(d)} Division, as on {map_date}: {v['tamping'] + v['nontamping']} machines "
                                              f"({v['tamping']} tamping, {v['nontamping']} non-tamping).")
                 for d, v in counts.items() if d}
    tot_t = sum(v['tamping'] for v in counts.values())
    tot_n = sum(v['nontamping'] for v in counts.values())
    count_out['ALL'] = dict(tab='overview', text=_list_text(
        f"All divisions, as on {map_date}: {tot_t + tot_n} machines ({tot_t} tamping, {tot_n} non-tamping).",
        [f"{_div(d)}: {v['tamping'] + v['nontamping']} ({v['tamping']} tamping, {v['nontamping']} non-tamping)"
         for d, v in sorted(counts.items(), key=lambda kv: str(kv[0])) if d]))

    # machines by type
    by_type = {}
    for k, r in machines.items():
        t = r.get('type')
        if t:
            by_type.setdefault(t, []).append(r)
    types_out = {}
    for t, rs in sorted(by_type.items()):
        lines = []
        for r in sorted(rs, key=lambda r: r['name'] or ''):
            loc = r['parts'].get('loc', {}).get('station')
            lines.append(f"{r['name']} ({_div(r.get('div'))})" + (f" at {loc}" if loc else ''))
        cat = _cat_word(rs[0].get('cat'))
        types_out[t] = dict(tab='overview', text=_list_text(
            f"{t} ({(prog.get('typeFullNames') or {}).get(t) or t}, {cat}): {len(rs)} machine(s)", lines))

    # morning brief
    statuses = meta.get('statusCounts') or {}
    brief = [f"SAMARTH morning brief - {meta.get('asOf') or today.strftime('%d-%b-%Y')}"]
    brief.append(f"Fleet: {meta.get('fleetSize') or len(prog.get('machines') or [])} machines"
                 + (f" ({', '.join(f'{k} {v}' for k, v in statuses.items())})" if statuses else '') + '.')
    if div_lines:
        brief.append(f"Progress vs target ({period}): " + '; '.join(div_lines) + '.')
    brief.append(f"Behind target: {len(behind)} of {len(active)} active machines"
                 + (f" (furthest behind {behind[0]['machine']} at {_pct(behind[0]['_pct'])})" if behind else '') + '.')
    nw7 = [x for x in not_working if x['days'] > 7]
    brief.append(f"Not working for more than 7 days: {len(nw7)}"
                 + (f" (longest {long_rows[0]['name']}, {int(long_rows[0]['days'])} days)" if long_rows else '') + '.')
    brief.append(f"IOH/POH: {len(over_rel)} overdue for release, {len(due)} planned for {this_m}/{next_m}, "
                 f"{len(od)} overdue as per norms.")
    if brk:
        brief.append(f"Failures reported on {exc_day}: {len(brk)} ("
                     + ', '.join(r['name'] for r in brk[:3]) + ('…' if len(brk) > 3 else '') + ').')

    for m in prog.get('machines') or []:      # leave the payload as we found it
        m.pop('_pct', None)

    out_machines = {k: dict(name=r['name'], type=r.get('type'), cat=r.get('cat'), div=r.get('div'),
                            srden=r.get('srden'), parts=r['parts'])
                    for k, r in machines.items() if r['parts']}
    return dict(
        version=1,
        asOf=meta.get('asOf'),
        machines=out_machines,
        byNumber={n: [k for k in ks if k in out_machines] for n, ks in by_number.items()},
        stations=stations,
        lists=lists,
        notWorking=dict(tab='exceptions', asOf=exc_day, rows=not_working),
        srden=srden_out,
        counts=count_out,
        types=types_out,
        brief=dict(tab='overview', text='\n'.join(brief)),
        aliases=dict(ph.MACHINE_PREFIX_ALIASES),
    )
