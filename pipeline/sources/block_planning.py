"""Block plan of the machines monitored by the Railway Board (Machine Block Planning sheet).

Table `block_planning` (one payload): {from, machines: [{tab, machine, division,
section, days: [{date, plan, done, asPlan}]}]}.

The plan, the progress and the "executed as per RBP" entry are passed on exactly as
written in the sheet; nothing is worked out from them. A machine is matched to the
fleet by its number, and a name that matches no machine is listed, not guessed.
"""
import re

import supabase_client
from sources.machine_history import key_of

TABLE = 'block_planning'


def fetch_payload():
    return supabase_client.fetch_latest_payload(TABLE)


def _iso(text):
    m = re.fullmatch(r'(\d{2})\.(\d{2})\.(\d{4})', str(text or '').strip())
    return f'{m.group(3)}-{m.group(2)}-{m.group(1)}' if m else None


def _line(text):
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def _cell(text):
    """Lines as written; a lone dash means the cell was left empty."""
    s = '\n'.join(x for x in (_line(p) for p in str(text or '').split('\n')) if x)
    return '' if re.fullmatch(r'[-–.]+', s) else s


def build(payload, fleet):
    names = {}
    for m in fleet or []:
        names.setdefault(key_of(m['machine']), []).append(m['machine'])
    machines, unmatched = {}, []
    for src in (payload or {}).get('machines') or []:
        hit = names.get(key_of(src.get('machine') or '')) or []
        if len(hit) != 1:
            unmatched.append(_line(src.get('machine')))
            continue
        days = []
        for d in src.get('days') or []:
            iso = _iso(d.get('date'))
            row = {'d': iso, 'plan': _cell(d.get('plan')), 'done': _cell(d.get('done')), 'as': _line(d.get('asPlan')).upper()}
            if iso and (row['plan'] or row['done'] or row['as']):
                days.append({k: v for k, v in row.items() if v})
        have = machines.setdefault(hit[0], {'section': '', 'days': []})
        have['section'] = have['section'] or _line(src.get('section'))
        seen = {d['d'] for d in have['days']}
        have['days'] = sorted(have['days'] + [d for d in days if d['d'] not in seen], key=lambda d: d['d'])
    if not machines:
        return None
    return {'machines': machines, 'unmatched': unmatched}
