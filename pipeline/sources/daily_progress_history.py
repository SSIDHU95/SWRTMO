"""Daily Progress history for the map's machine drawer (added 21-Dec-2026).

Source: the `daily_progress_history` table, one row per Daily Progress tab
(tab_date, tab_name, payload), filled by daily_progress_history_sync.gs
from the Google Sheet, which stays the master copy of every day. The
payload of each row has the same shape daily_progress_sync.gs sends to
`daily_positions` ({asOfDate, machines: [...]}), so the same reader
(daily_positions.extract_positions) is used for every day.

Output (payload key `mapHistory`, its own part for the same tabs as the
map): {"days": [newest .. oldest dates read], "machines": {name: [record,
...]}} -- for each machine its last MAX_RECORDS working records (days on
which it appears in that day's tab), newest first. A day a machine does
not appear in is simply not listed: never filled in from another day, never
shown as zero progress. Each record carries that day's own figures as
recorded, plus where that day's worked km lies on the survey line
(sources/work_stretch.py), when it can be placed.
"""
import datetime

import supabase_client
from . import daily_positions
from . import work_stretch

TABLE = "daily_progress_history"
MAX_RECORDS = 15
LOOKBACK_DAYS = 75          # enough calendar days to find 15 working records
KEEP_FIELDS = daily_positions.DETAIL_FIELDS + ['stabledAt', 'designModeProgressForMonth']


def fetch_rows(today=None):
    today = today or datetime.date.today()
    since = (today - datetime.timedelta(days=LOOKBACK_DAYS)).isoformat()
    return supabase_client.fetch_rows(TABLE, select="tab_date,payload",
                                      params=f"&tab_date=gte.{since}", order="tab_date.desc")


def build_history(rows, chain_index=None, st_chain=None, new_lines=None):
    """rows: [{"tab_date": "2026-12-20", "payload": {...}}, ...] (any order)."""
    days = []
    per_machine = {}
    for row in sorted(rows or [], key=lambda r: str(r.get('tab_date') or ''), reverse=True):
        payload = row.get('payload') or {}
        date = payload.get('asOfDate') or row.get('tab_date')
        if not date:
            continue
        days.append(date)
        for m in (daily_positions.extract_positions(payload).get('positions') or {}).values():
            name = m.get('machine')
            if not name:
                continue
            recs = per_machine.setdefault(name, [])
            if len(recs) >= MAX_RECORDS or any(r['date'] == date for r in recs):
                continue
            rec = {'date': date, 'div': m.get('div')}
            for f in KEEP_FIELDS:
                if m.get(f) is not None:
                    rec[f] = m[f]
            if chain_index and st_chain:
                w = work_stretch.locate_work(rec, chain_index, st_chain, new_lines)
                if w.get('kind') == 'section':
                    w['pts'] = [[[round(p[0], 5), round(p[1], 5)] for p in line] for line in w['pts']]
                rec['work'] = w
            recs.append(rec)
    return {'days': days, 'machines': per_machine}
