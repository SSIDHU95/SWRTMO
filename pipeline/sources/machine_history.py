"""Failure History tab: machine histories beside the TMC failure record.

Tables: `machine_history` (one block per machine: history register, and all
failures since commissioning with action and parts) and `cumulative_failure`
(one row per failure of the whole fleet, by year, with block and breakdown time).

Rules
  * The two records are NEVER added together. The TMC record counts the fleet by
    year; the history describes one machine. The same failure is only linked: same
    machine, failure date within two days, each entry used once.
  * A date typed as day-month in a US-style sheet is stored with day and month
    reversed when the day is 12 or less, and stays text when it is more. A date
    pasted from Excel is stored correctly. So, in one machine block, a date style in
    which no day is above 12 was typed (class Styles). The reading of the failure
    and repair dates that fits this, the order of the entries and the down days is
    used. If none fits, the date is shown as written and marked "check".
  * A machine block pasted twice with the same entries is counted once, and listed.
  * Repeat = the sheet itself says so. Same part = the same part number written for
    two or more failures of one machine.
"""
import calendar
import datetime as dt
import difflib
import math
import re
from collections import defaultdict

import pipeline_helpers as ph
import supabase_client

TABLE = "machine_history"
# Styles Google gives to a date typed here (07-09-2017, 07/09/2017). Used only where a
# block has too few dates of a style to tell from the days themselves.
MONTH_FIRST = re.compile(r"^(m{1,2}-d{1,2}-(yy|yyyy)|mm/dd/(yy|yyyy)|number)$", re.I)
GROUPS = {"ENGINE": "Engine", "MECHANICAL": "Mechanical", "HYDRAULIC": "Hydraulic", "PNEUMATIC": "Pneumatic", "ELECTRICAL": "Electrical",
          "TAMPING BANK": "Tamping bank", "TAMPING UNIT": "Tamping bank", "CRANE": "Crane", "SOFTWARE": "Software"}
ITEMS = [(r"\bIOH\b", "IOH"), (r"\bPOH\b", "POH"), (r"ENGINE\s+MAKE", "Engine"), (r"BATTER", "Batteries"), (r"SELF\s*START", "Self starter"), (r"ALTERNATOR", "Alternator"),
         (r"DIESEL\s*TANK", "Diesel tank cleaned"), (r"HYD.*TANK", "Hydraulic tank cleaned"), (r"AIR\s*COMP", "Air compressor"), (r"ENGINE\s+SERVICE", "Engine service engineer visit"),
         (r"SERVICE\s+ENGIN", "Machine service engineer visit"), (r"CUTTER\s*CHAIN", "Cutter chain"), (r"WEAR\s*PLATE", "Wear plates"), (r"RH\s*SIDE", "Distribution conveyor belt, RH"),
         (r"LH\s*SIDE", "Distribution conveyor belt, LH"), (r"WASTE", "Waste conveyor belt"), (r"MAIN\s*CONV", "Main conveyor belt"), (r"AXLE", "Axle or axle gear box"), (r"UNSCHED", "Other unscheduled repair")]


# The same machine written under another number in these two sheets.
SAME_MACHINE = {"DSG339": "DGS339", "RGM96": "RGM9607", "SRGMIR2004": "SRGM4"}


def key_of(name):
    s = _t(name).upper()
    # Two machines are called T-28; only the numbers after it tell them apart.
    if re.search(r"\bT\s*-?\s*28\b", s):
        return "T28908" if "908" in s else "T28403" if re.search(r"40[34]|\b0?3\b.*\b0?4\b", s) else "T28"
    # "08-475 UNIMAT-4S- <number>": the maker's model stands before the machine number.
    s = re.sub(r"^\d{2}-\d{2,3}\s*(UNIMAT)\S*(?=.*\d{4})", r"\1 ", s)
    k = ph.machine_key_aliased(s if s.startswith("UNIMAT") else name)
    return SAME_MACHINE.get(k, k)


def group_name(text):
    g = _t(text).upper()
    if not g:
        return "Not stated"
    near = difflib.get_close_matches(g, GROUPS, n=1, cutoff=0.8)
    return GROUPS[near[0]] if near else g.capitalize()


def fetch_payload():
    return supabase_client.fetch_latest_payload(TABLE)


def _t(v):
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def _blank(v):
    return bool(re.fullmatch(r"(?i)|n\.?/?a\.?|nil+|no|-+|\.+", _t(v)))


def plain_date(text):
    """First date of a text: dd.mm.yyyy, dd/mm/yy, 'APRIL 2024', '15/16.02.2022'."""
    s = _t(text)
    # A night block over two days, "10-11/09/26", "15/16-05-2026": the first day.
    r = re.search(r"(?<!\d)(\d{1,2})\s*(?:[./&-]|and)[\s-]*(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]+\s*(\d{4}|\d{2})(?!\d)", s)
    if r:
        d, e, mo, y = (int(x) for x in r.groups())
        y += 2000 if y < 100 else 0
        if 1 <= mo <= 12 and (0 < e - d <= 3 or e == 1 and d >= 28):
            try:
                return dt.date(y, mo, d) if e > d else dt.date(y, mo, 1) - dt.timedelta(days=1)
            except ValueError:
                pass
    m = re.search(r"(?<!\d)(\d{1,2})\s*[.,/_-]\s*(\d{1,2})\s*[.,/_-]+\s*(\d{4}|\d{2})(?!\d)", s)
    if m:
        d, mo, y = (int(x) for x in m.groups())
        try:
            return dt.date(y + 2000 if y < 100 else y, mo, d)
        except ValueError:
            return None
    m = re.search(r"\b([A-Za-z]{3})[a-z]*\.?[\s,-]*((?:19|20)\d{2})\b", s, re.I)
    mon = {name.lower(): i for i, name in enumerate(calendar.month_abbr) if name}
    return dt.date(int(m.group(2)), mon[m.group(1).lower()], 1) if m and m.group(1).lower() in mon else None


def _stored(cell):
    """(date, style) of a date cell; a date shown as a bare number has the style "number"."""
    s = _t(cell)
    if re.fullmatch(r"[34]\d{4}(\.0+)?", s):
        return dt.date(1899, 12, 30) + dt.timedelta(days=int(float(s))), "number"
    if "~" not in s:
        return None
    text, style = s.split("~", 1)
    d = plain_date(text)
    return (d, re.sub(r"\[[^\]]*\]", "", style.replace(chr(92), "")).strip().lower()) if d else None


class Styles:
    """How likely a date cell of one machine block is stored with day and month reversed.
    About 60 of 100 dates have a day above 12. Typed as day-month they stay text, and the
    other 40 are turned. So a style without any day above 12 was typed; in a mixed style,
    not more dates were typed than the text dates of the block account for."""

    def __init__(self, cells):
        cells = {_t(c) for c in cells}
        n = defaultdict(lambda: [0, 0])
        for d, style in {z for z in map(_stored, cells) if z and not z[1].startswith("mmm")}:
            n[style][d.day > 12] += 1
        text = [plain_date(c) for c in cells if not _stored(c) and re.fullmatch(r"\d{1,2}\s*[./-]\s*\d{1,2}\s*[./-]\s*(\d{4}|\d{2})", c)]
        text = [d.day > 12 for d in text if d]
        turned = max(0.0, 0.65 * text.count(True) - text.count(False))
        self.reversed = {}
        for style, (low, high) in sorted(n.items(), key=lambda x: x[1][1] > 0):
            if high:
                typed = min(max(0.0, low - 0.65 * high), turned + 1)
                p = typed / low if low else 0
            else:
                p = 2.5 ** low * (9 if MONTH_FIRST.match(style) or turned >= 2 else 1 / 9)
                p, typed = p / (1 + p), low
            turned = max(0.0, turned - typed)
            self.reversed[style] = min(0.98, max(0.02, p))

    def readings(self, cell):
        """[(date, cost, text, exchanged)]: as stored, and with day and month exchanged where both are possible."""
        z = _stored(cell)
        if not z:
            s = _t(cell)
            d = plain_date(s)
            return [(d, 0, s, None)] if d else []
        d, p = z[0], self.reversed.get(z[1], 0.02)
        # "Jun-24" typed for June 2024 is stored as 24 June of the year of typing, but still
        # shown as Jun-24; "Sep-22" with a year style is the first of the month.
        if z[1] == "mmm-d" or z[1] == "mmm-yy" and d.day == 1:
            d = dt.date(2000 + d.day, d.month, 1) if z[1] == "mmm-d" and d.day <= dt.date.today().year - 2000 else d
            return [(d, 0, d.strftime("%b %Y"), None)]
        if d.day > 12 or d.day == d.month:
            return [(d, 0, d.strftime("%d.%m.%Y"), None)]
        x = dt.date(d.year, d.day, d.month)
        return [(d, -math.log(1 - p), d.strftime("%d.%m.%Y"), False), (x, -math.log(p), x.strftime("%d.%m.%Y"), True)]


def tidy(text):
    """30-06-2026 -> 30.06.2026; anything more than one plain date stays as written."""
    s = _t(text)
    d = plain_date(s) if re.fullmatch(r"\d{1,2}\s*[./-]\s*\d{1,2}\s*[./-]\s*(\d{4}|\d{2})", s) else None
    return d.strftime("%d.%m.%Y") if d else s


def shown(cell, today, styles=None):
    r = min((styles or Styles([cell])).readings(cell), key=lambda x: x[1] + (20 if x[0] > today else 0), default=None)
    return tidy(r[2] if r and _stored(cell) else _t(cell).split("~")[0])


def number(v):
    s = _t(v).split("~")[0]
    m = re.match(r"(\d+(?:\.\d+)?)(?![\d.]*[./]\d)", s)
    return float(m.group(1)) if m and not re.match(r"\d+\.\d+\.\d+", s) else None


def down_time(v):
    """(days, text): "18 days" -> (18, ""); a repair of minutes or hours -> (0, "15 min")."""
    # A plain 1 in a cell with a date style reads as 31.12.1899.
    m = re.match(r"(\d\d)\.(\d\d)\.(1899|1900)~", _t(v))
    if m:
        return float((dt.date(*(int(x) for x in m.groups()[::-1])) - dt.date(1899, 12, 30)).days), ""
    s = _t(v).split("~")[0]
    m = re.match(r"(\d+)\s*(hour|hr|min)[a-z]*\.?(?:\s*(\d+)\s*min[a-z]*)?", s, re.I)
    if m:
        n, unit = int(m.group(1)), "min" if m.group(2).lower() == "min" else "h"
        return 0.0, f"{n} {unit}" + (f" {int(m.group(3))} min" if m.group(3) else "")
    return number(s), ""


def _choices(date, fixed, days, today, styles):
    """Every way to read the two dates of a failure: [(cost, date, text, repair text, gap)]."""
    n, out = number(days), []
    for a, ca, ta, xa in styles.readings(date):
        for b, cb, tb, xb in (styles.readings(fixed) or [(None, 0, _t(fixed).split("~")[0], None)]):
            gap = (b - a).days if b else 0
            # Two dates of one row and one style were typed together: one piece of evidence.
            cost = (max(ca, cb) if None not in (xa, xb) and xa == xb else ca + cb) + (20 if a > today else 0) + (20 if b and b > today else 0) + (20 if gap < 0 else 0) + (6 if gap > 120 and not (n and n > 60) else 0)
            if b and n is not None and 0 <= gap <= 120:
                cost += min(4, max(0, abs(gap - n) - 1))
            if None not in (xa, xb) and xa != xb:
                cost += 1.5
            out.append((cost, a, ta, tb, gap))
    return out


def _in_order(lists, newest_first, step=1.5):
    """The cheapest choice for every entry when entries out of order cost `step`."""
    best = [(c[0], None) for c in lists[0]]
    track = [best]
    for prev, now in zip(lists, lists[1:]):
        row = []
        for c in now:
            back = [(best[i][0] + (step if (p[1] < c[1] if newest_first else p[1] > c[1]) else 0), i) for i, p in enumerate(prev)]
            low = min(back)
            row.append((low[0] + c[0], low[1]))
        best = row
        track.append(row)
    at = min(range(len(best)), key=lambda i: best[i][0])
    total, picks = best[at][0], []
    for r in range(len(lists) - 1, -1, -1):
        picks.append(lists[r][at])
        at = track[r][at][1]
    return total, picks[::-1]


def failure_dates(rows, today, styles=None):
    """rows of one failure group, in the order of the sheet: [(date, repair, days)]
    -> [(failure date, shown text, repair text, check reason)]."""
    styles = styles or Styles([c for r in rows for c in r[:2]])
    lists = [_choices(*r, today, styles) for r in rows]
    have = [i for i, c in enumerate(lists) if c]
    pick = {i: min(lists[i], key=lambda c: c[0]) for i in have}
    if len(have) > 3:
        _, order = min((_in_order([lists[i] for i in have], way) for way in (False, True)), key=lambda x: x[0])
        steps = [(b[1] > a[1]) - (b[1] < a[1]) for a, b in zip(order, order[1:])]
        # Entries written without any order say nothing about a date.
        if max(steps.count(1), steps.count(-1)) >= 0.8 * (len(steps) - steps.count(0)):
            pick = dict(zip(have, order))
    out = []
    for i, (date, fixed, _) in enumerate(rows):
        if i not in pick:
            out.append((None, _t(date).split("~")[0], _t(fixed).split("~")[0], "" if _blank(date) else "Date cannot be read"))
            continue
        _, a, ta, tb, gap = pick[i]
        why = "Failure date is in the future" if a > today else "Year cannot be right" if a.year < 1980 else "Repaired before it failed" if gap < 0 else "Repair date is far from the failure date" if gap > 400 else ""
        out.append((None if why.startswith(("Failure", "Year")) else a, ta, tb, why))
    return out


def in_block(v):
    s = _t(v).lower()
    if re.match(r"(no|n0|nil|na|n/a)\b", s) or re.search(r"siding|shunt|movement|before|out of", s):
        return "no"
    return "yes" if re.search(r"\byes\b|block", s) else ""


def repeat_of(v):
    s = _t(v).lower()
    return bool(re.match(r"yes|rep[ea]*t", s))


def part_numbers(v):
    out = []
    for p in re.split(r"[;,\n]| {2,}", str(v or "")):
        k = re.sub(r"[^A-Z0-9]", "", p.upper())
        if len(k) >= 5 and sum(ch.isdigit() for ch in k) >= 3 and k not in out:
            out.append(k)
    return out


def item_label(name):
    s = _t(name).upper()
    return next((lab for rx, lab in ITEMS if re.search(rx, s)), _t(name).capitalize())


def tmc_records(years):
    out = []
    for y in sorted(years or {}):
        for r in years[y] or []:
            low = {re.sub(r"[^a-z]", "", str(k).lower()): v for k, v in (r or {}).items()}
            get = lambda *names: next((_t(low[n]) for n in names if _t(low.get(n))), "")
            m = get("machine")
            if not m:
                continue
            d = plain_date(get("dateoffailure"))
            cat = re.sub(r"\s*(/|&|and)\s*", " and ", get("broadcategory").title().replace(" And ", " and ").replace("Pneunmatic", "Pneumatic"))
            mins = re.match(r"\d+(\.\d+)?", get("durationminutes", "duration"))
            out.append({"year": str(y), "key": key_of(m), "machine": m, "date": d.strftime("%d.%m.%Y") if d else get("dateoffailure"), "_d": d, "cat": cat,
                        "what": get("detailsoffailure"), "action": get("actiontaken"), "days": number(get("noofdays")), "mins": float(mins.group(0)) if mins else None,
                        "place": get("placeofattended"), "block": get("blocktime"), "supplier": get("supplier")})
    return out


def build(history, tmc_years, fleet=None, today=None):
    """history may be None (table not there yet): the TMC record alone still shows."""
    today = today or dt.date.today()
    fleet = {key_of(m["machine"]): m for m in fleet or []}
    tmc = tmc_records(tmc_years)
    by_key = defaultdict(list)
    for i, r in enumerate(tmc):
        if r["_d"]:
            by_key[r["key"]].append(i)
    machines, issues, listed, seen = {}, [], {}, {}
    list_styles = Styles([src.get(f) for src in (history or {}).get("list") or [] for f in ("commissioned", "from")])
    for src in (history or {}).get("list") or []:
        k = key_of(src["machine"])
        machines.setdefault(k, {"key": k, "machine": _t(src["machine"]), "type": _t(src.get("type")), "div": _t(src.get("division")), "filled": False})
        listed[k] = src
    for k, m in fleet.items():
        machines.setdefault(k, {"key": k, "machine": m["machine"], "type": m.get("type") or "", "div": "", "filled": False})
    for r in tmc:
        machines.setdefault(r["key"], {"key": r["key"], "machine": r["machine"], "type": "", "div": "", "filled": False})
    for k, m in machines.items():
        f = fleet.get(k)
        if f:
            m.update(machine=f["machine"], type=f.get("type") or m["type"], div=next((x for x in (f.get("workingAt"), f.get("homeDiv"), f.get("div")) if x and x not in ("POH", "IOH")), m["div"]), fleetName=f["machine"], commissioned=f.get("commissionDate") or "")
        # The commissioning date and the start of the record, as the history sheet gives them.
        src = listed.get(k) or {}
        both = [x[0] for x in list_styles.readings(src.get("commissioned") or "")]
        have = plain_date(m.get("commissioned") or "")
        if both and not (have and any((have.year, have.month) == (x.year, x.month) for x in both)):
            if have and not k.startswith("T28") and min(abs((have - x).days) for x in both) > 62:
                issues.append({"machine": m["machine"], "what": f"Commissioning date differs: {shown(src['commissioned'], today, list_styles)} (history sheet), {m['commissioned']} (Machine Details)"})
            m["commissioned"] = shown(src["commissioned"], today, list_styles) if not have or k.startswith("T28") else m["commissioned"]
        since = shown(src.get("from") or "", today, list_styles)
        if plain_date(since):
            m["from"] = since

    for b in (history or {}).get("machines") or []:
        k = key_of(b["machine"])
        m = machines.setdefault(k, {"key": k, "machine": _t(b["machine"]), "type": "", "div": "", "filled": False})
        same = repr([b.get("items"), b.get("failures")])
        if m.get("failures") is not None:
            if seen.get(k) == same:
                issues.append({"machine": m["machine"], "what": f"Block is pasted twice in tab {_t(b['tab'])} with the same entries; counted once"})
                continue
            issues.append({"machine": m["machine"], "what": f"Two history blocks (second in tab {_t(b['tab'])}); both are shown together"})
        seen[k] = same
        rows = b.get("failures") or []
        styles = Styles([x[f] for x in rows for f in ("date", "fixed")] + [d for it in b.get("items") or [] for d, _ in it.get("entries") or []])
        read = {}
        for g in {x["group"] for x in rows}:
            at = [i for i, x in enumerate(rows) if x["group"] == g]
            read.update(zip(at, failure_dates([(rows[i]["date"], rows[i]["fixed"], down_time(rows[i]["days"])[0]) for i in at], today, styles)))
        reg, fl = m.setdefault("register", []), m.setdefault("failures", [])
        for it in b.get("items") or []:
            e = [[shown(d, today, styles), "" if _blank(h) else _t(h).split("~")[0].removesuffix(".0")] for d, h in it.get("entries") or [] if not (_blank(d) and _blank(h))]
            # Some machines are written newest first, others oldest first.
            e.sort(key=lambda x: plain_date(x[0]) or dt.date(1, 1, 1), reverse=True)
            lab = item_label(it["name"])
            same = next((x for x in reg if x["item"] == lab), None)
            if same:
                if e and e != same["entries"]:
                    reg.append({"item": lab + ", second entry", "entries": e})
            else:
                reg.append({"item": lab, "entries": e})
        for i, x in enumerate(rows):
            down, short = down_time(x["days"])
            d, ta, tb, why = read[i]
            born = plain_date(m.get("commissioned") or "")
            if d and born and d.year < born.year and not why:
                why = f"Failure is before commissioning ({m['commissioned']})"
            f = {"_d": d, "date": tidy(ta), "fixed": "" if _blank(tb) else tidy(tb), "group": group_name(x["group"]), "days": down, "block": in_block(x["block"]), "what": _t(x["what"]),
                 "action": "" if _blank(x["action"]) else _t(x["action"]), "part": "" if _blank(x["part"]) else _t(x["part"]), "repeat": repeat_of(x["again"]), "_p": part_numbers(x["part"])}
            if short:
                f["down"] = short
            if why:
                f["check"] = why
                issues.append({"machine": m["machine"], "what": f"{f['group']}: {why[0].lower() + why[1:]} (failed {ta or 'blank'}, repaired {tb or 'blank'})"})
            fl.append(f)
        m["filled"] = bool(fl or any(r["entries"] for r in reg))

    linked = 0
    for k, m in machines.items():
        fl = m.get("failures")
        mine = by_key.get(k, [])
        m["tmc"] = [i for i, r in enumerate(tmc) if r["key"] == k]
        if fl is None:
            continue
        pairs = sorted((abs((f["_d"] - tmc[i]["_d"]).days), n, i) for n, f in enumerate(fl) if f["_d"] for i in mine if abs((f["_d"] - tmc[i]["_d"]).days) <= 2)
        done_f, done_t = set(), set()
        for _, n, i in pairs:
            if n not in done_f and i not in done_t:
                done_f.add(n); done_t.add(i)
                fl[n]["tmc"] = i
                linked += 1
        parts = defaultdict(list)
        for n, f in enumerate(fl):
            for p in f["_p"]:
                parts[p].append(n)
        for ns in parts.values():
            if len(ns) > 1:
                for n in ns:
                    fl[n]["samePart"] = max(fl[n].get("samePart", 0), len(ns))
        fl.sort(key=lambda f: f["_d"] or dt.date(1, 1, 1), reverse=True)
        for f in fl:
            f["year"] = f["_d"].year if f["_d"] else None
            f.pop("_d"); f.pop("_p")
        m["count"] = {"all": len(fl), "block": sum(f["block"] == "yes" for f in fl), "repeat": sum(f["repeat"] for f in fl), "samePart": sum("samePart" in f for f in fl), "days": sum(f["days"] or 0 for f in fl)}
        m["last"] = next((f["date"] for f in fl if f["year"]), "")
    for r in tmc:
        r.pop("_d"); r.pop("key")
    # Empty fields are left out: the page treats a missing field as empty.
    slim = lambda rows: [{k: v for k, v in r.items() if v is not None and v is not False and v != ""} for r in rows]
    tmc = slim(tmc)
    for m in machines.values():
        if m.get("failures"):
            m["failures"] = slim(m["failures"])
    return {"asOf": today.strftime("%d.%m.%Y"), "status": (history or {}).get("status"), "machines": sorted(machines.values(), key=lambda m: (m["type"], m["machine"])), "tmc": tmc, "years": sorted({r["year"] for r in tmc}), "linked": linked, "issues": issues}
