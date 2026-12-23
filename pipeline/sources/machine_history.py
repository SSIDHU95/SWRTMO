"""Failure History tab: machine histories beside the TMC failure record.

Tables: `machine_history` (one block per machine: history register, and all
failures since commissioning with action and parts) and `cumulative_failure`
(one row per failure of the whole fleet, by year, with block and breakdown time).

Rules
  * The two records are NEVER added together. The TMC record counts the fleet by
    year; the history describes one machine. The same failure is only linked: same
    machine, failure date within two days, each entry used once.
  * A date typed with dashes in a US-style sheet is stored with day and month
    reversed, a date pasted from Excel is not. The reading of the failure and
    repair dates that fits the order, the down days and the cell format is used.
    If none fits, the date is shown as written and marked "check".
  * Repeat = the sheet itself says so. Same part = the same part number written for
    two or more failures of one machine.
"""
import calendar
import datetime as dt
import re
from collections import defaultdict

import pipeline_helpers as ph
import supabase_client

TABLE = "machine_history"
# Styles Google gives to a date typed here (07-09-2017, 07/09/2017). The ordinary default
# style, m/d/yyyy, belongs to dates pasted from Excel, which are stored correctly.
MONTH_FIRST = re.compile(r"^(m{1,2}-d{1,2}-yyyy|mm/dd/yyyy)$", re.I)
GROUPS = {"ENGINE": "Engine", "MECHANICAL": "Mechanical", "HYDRAULIC": "Hydraulic", "PNEUMATIC": "Pneumatic", "ELECTRICAL": "Electrical"}
ITEMS = [(r"\bIOH\b", "IOH"), (r"\bPOH\b", "POH"), (r"ENGINE\s+MAKE", "Engine"), (r"BATTER", "Batteries"), (r"SELF\s*START", "Self starter"), (r"ALTERNATOR", "Alternator"),
         (r"DIESEL\s*TANK", "Diesel tank cleaned"), (r"HYD.*TANK", "Hydraulic tank cleaned"), (r"AIR\s*COMP", "Air compressor"), (r"ENGINE\s+SERVICE", "Engine service engineer visit"),
         (r"SERVICE\s+ENGIN", "Machine service engineer visit"), (r"CUTTER\s*CHAIN", "Cutter chain"), (r"WEAR\s*PLATE", "Wear plates"), (r"RH\s*SIDE", "Distribution conveyor belt, RH"),
         (r"LH\s*SIDE", "Distribution conveyor belt, LH"), (r"WASTE", "Waste conveyor belt"), (r"MAIN\s*CONV", "Main conveyor belt"), (r"AXLE", "Axle or axle gear box"), (r"UNSCHED", "Other unscheduled repair")]


# The same machine written under another number in these two sheets.
SAME_MACHINE = {"DSG339": "DGS339", "RGM96": "RGM9607", "SRGMIR2004": "SRGM4"}


def key_of(name):
    k = ph.machine_key_aliased(name)
    return SAME_MACHINE.get(k, k)


def fetch_payload():
    return supabase_client.fetch_latest_payload(TABLE)


def _t(v):
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def _blank(v):
    return bool(re.fullmatch(r"(?i)|n\.?/?a\.?|nil+|no|-+|\.+", _t(v)))


def plain_date(text):
    """First date of a text: dd.mm.yyyy, dd/mm/yy, 'APRIL 2024', '15/16.02.2022'."""
    s = _t(text)
    m = re.search(r"(?<!\d)(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]+\s*(\d{4}|\d{2})(?!\d)", s)
    r = re.search(r"(?<!\d)(\d{1,2})\s*[/&-]\s*\d{1,2}\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{4})(?!\d)", s)
    m = r or m
    if m:
        d, mo, y = (int(x) for x in m.groups())
        try:
            return dt.date(y + 2000 if y < 100 else y, mo, d)
        except ValueError:
            return None
    m = re.search(r"\b([A-Za-z]{3})[a-z]*\.?[\s,-]*((?:19|20)\d{2})\b", s, re.I)
    mon = {name.lower(): i for i, name in enumerate(calendar.month_abbr) if name}
    return dt.date(int(m.group(2)), mon[m.group(1).lower()], 1) if m and m.group(1).lower() in mon else None


def _readings(cell):
    """[(date, cost, text)]: the date as stored, and day/month exchanged where both are possible."""
    s = _t(cell)
    if "~" not in s:
        d = plain_date(s)
        return [(d, 0, s)] if d else []
    text, fmt = s.split("~", 1)
    d = plain_date(text)
    if not d:
        return []
    typed = bool(MONTH_FIRST.match(fmt.strip()))
    out = [(d, 1 if typed and d.day <= 12 else 0, text)]
    if d.day <= 12 and d.day != d.month:
        x = dt.date(d.year, d.day, d.month)
        out.append((x, 0 if typed else 2, x.strftime("%d.%m.%Y")))
    return out


def tidy(text):
    """30-06-2026 -> 30.06.2026; anything more than one plain date stays as written."""
    s = _t(text)
    d = plain_date(s) if re.fullmatch(r"\d{1,2}\s*[./-]\s*\d{1,2}\s*[./-]\s*(\d{4}|\d{2})", s) else None
    return d.strftime("%d.%m.%Y") if d else s


def shown(cell, today):
    r = min(_readings(cell), key=lambda x: x[1] + (20 if x[0] > today else 0), default=None)
    return tidy(r[2] if r and "~" in _t(cell) else _t(cell).split("~")[0])


def number(v):
    s = _t(v).split("~")[0]
    m = re.match(r"(\d+(?:\.\d+)?)(?![\d.]*[./]\d)", s)
    return float(m.group(1)) if m and not re.match(r"\d+\.\d+\.\d+", s) else None


def failure_dates(date, fixed, days, today):
    """(failure date, shown text, repair text, check reason)."""
    A, B, n = _readings(date), _readings(fixed), number(days)
    if not A:
        return None, _t(date).split("~")[0], _t(fixed).split("~")[0], "" if _blank(date) else "Date cannot be read"
    best = None
    for a, ca, ta in A:
        for b, cb, tb in (B or [(None, 0, _t(fixed).split("~")[0])]):
            gap = (b - a).days if b else 0
            cost = ca + cb + (20 if a > today else 0) + (20 if b and b > today else 0) + (20 if gap < 0 else 0) + (6 if gap > 120 and not (n and n > 60) else 0)
            if b and n is not None and 0 <= gap <= 120:
                cost += min(4, max(0, abs(gap - n) - 1))
            if best is None or cost < best[0]:
                best = (cost, a, ta, tb, gap)
    _, a, ta, tb, gap = best
    why = "Failure date is in the future" if a > today else "Year cannot be right" if a.year < 1980 else "Repaired before it failed" if gap < 0 else "Repair date is far from the failure date" if gap > 400 else ""
    return (None if why.startswith(("Failure", "Year")) else a), ta, tb, why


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
    machines, issues = {}, []
    for src in (history or {}).get("list") or []:
        k = key_of(src["machine"])
        machines.setdefault(k, {"key": k, "machine": _t(src["machine"]), "type": _t(src.get("type")), "div": _t(src.get("division")), "filled": False})
    for k, m in fleet.items():
        machines.setdefault(k, {"key": k, "machine": m["machine"], "type": m.get("type") or "", "div": "", "filled": False})
    for r in tmc:
        machines.setdefault(r["key"], {"key": r["key"], "machine": r["machine"], "type": "", "div": "", "filled": False})
    for k, m in machines.items():
        f = fleet.get(k)
        if f:
            m.update(machine=f["machine"], type=f.get("type") or m["type"], div=next((x for x in (f.get("workingAt"), f.get("homeDiv"), f.get("div")) if x and x not in ("POH", "IOH")), m["div"]), fleetName=f["machine"], commissioned=f.get("commissionDate") or "")

    for b in (history or {}).get("machines") or []:
        k = key_of(b["machine"])
        m = machines.setdefault(k, {"key": k, "machine": _t(b["machine"]), "type": "", "div": "", "filled": False})
        if m.get("failures") is not None:
            issues.append({"machine": m["machine"], "what": f"Two history blocks (second in tab {b['tab']}); both are shown together"})
        reg, fl = m.setdefault("register", []), m.setdefault("failures", [])
        for it in b.get("items") or []:
            e = [[shown(d, today), "" if _blank(h) else _t(h).split("~")[0].removesuffix(".0")] for d, h in it.get("entries") or [] if not (_blank(d) and _blank(h))]
            # Some machines are written newest first, others oldest first.
            e.sort(key=lambda x: plain_date(x[0]) or dt.date(1, 1, 1), reverse=True)
            lab = item_label(it["name"])
            same = next((x for x in reg if x["item"] == lab), None)
            if same:
                if e and e != same["entries"]:
                    reg.append({"item": lab + ", second entry", "entries": e})
            else:
                reg.append({"item": lab, "entries": e})
        for x in b.get("failures") or []:
            d, ta, tb, why = failure_dates(x["date"], x["fixed"], x["days"], today)
            born = plain_date(m.get("commissioned") or "")
            if d and born and d.year < born.year and not why:
                why = f"Failure is before commissioning ({m['commissioned']})"
            g = _t(x["group"]).upper()
            f = {"_d": d, "date": tidy(ta), "fixed": "" if _blank(tb) else tidy(tb), "group": GROUPS.get(g, g.capitalize() or "Not stated"), "days": number(x["days"]), "block": in_block(x["block"]), "what": _t(x["what"]),
                 "action": "" if _blank(x["action"]) else _t(x["action"]), "part": "" if _blank(x["part"]) else _t(x["part"]), "repeat": repeat_of(x["again"]), "_p": part_numbers(x["part"])}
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
        if not fl:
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
    return {"asOf": today.strftime("%d.%m.%Y"), "machines": sorted(machines.values(), key=lambda m: (m["type"], m["machine"])), "tmc": tmc, "years": sorted({r["year"] for r in tmc}), "linked": linked, "issues": issues}
