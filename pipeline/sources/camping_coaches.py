"""Camping Coaches tab: joins the coach list and the monthly inspections.

Tables (one row each, daily sync): `camping_coaches` (coach rows of the UBL,
SBC and MYS tabs, summary blocks, condemnation list, machine-wise requirement)
and `camping_inspections` (deficiencies, attention and imprest, month by month).

Rules
  * A coach is counted once. The same coach can carry an old and a new number,
    so rows are joined when ANY of their numbers match; letters, leading zeros
    and the letter O typed for zero are ignored.
  * Pending: TXR = no TXR done date in the sheet; IOH / POH = due date passed on
    the sheet's own "as on" date. A due month is taken to its last day.
  * Dates are never corrected. A date that cannot be right (due before done, or
    the gap far from the 2-year / 4-year cycle) is marked "check" and is left
    out of the pending counts.
  * A coach is placed on the map only from its Location code, its machine's
    present station, or the place written in its remarks. Otherwise unplaced.
  * Imprest: "Yes No" means recouped Yes, distributed No. A missing answer is "blank"
    (shown as Not filled), never Yes or No.
"""
import calendar
import datetime as dt
import math
import re

import pipeline_helpers as ph
import supabase_client
from sources import new_lines

TABLE = "camping_coaches"
INSPECTION_TABLE = "camping_inspections"
DIVS = ["UBL", "SBC", "MYS"]
FY_MONTHS = ["Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan", "Feb", "Mar"]
CYCLE_MONTHS = {"poh": 48, "ioh": 24}
# Workshop codes written in the sheet that share a station with a mapped code.
WORKSHOP_STATION = {"UBLS": "UBL", "MYSS": "MYS"}
_RANK = {"found": 0, "none": 0, "work": 0, "notinsp": 1, "away": 2, "blank": 3}
_MON = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}


def fetch_payload():
    return supabase_client.fetch_latest_payload(TABLE)


def _txt(v):
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def coach_keys(text):
    """All numbers of a coach cell: '93243 (930088)' -> ['93243', '930088']."""
    s = re.sub(r"(?<![A-Z])[A-Z]*O+(?=\d)", lambda m: m.group(0).replace("O", "0"), _txt(text).upper())
    out = []
    for n in re.findall(r"\d{4,7}", re.sub(r"\.0$", "", s)):
        k = n.lstrip("0")
        if k and k not in out:
            out.append(k)
    return out


def machine_join_key(text):
    s = _txt(text).upper()
    m = re.search(r"\bT\s*-?\s*28\b\D*(\d{3})", s)      # two T-28 sets differ only inside the brackets
    return f"T28/{m.group(1)}" if m else ph.machine_key_aliased(re.split(r"\s*,\s*\d", s)[0])


def machine_of(text):
    """(machine now, earlier machine): 'Old coach of DGS-410' -> (None, 'DGS-410')."""
    s = _txt(text)
    if re.search(r"\b(old|released)\b", s, re.I):
        s = re.sub(r"(?i)\b(old|released)\b|\bcoach\b|\bof\b|@.*$|\(\s*\)", " ", re.sub(r"(?i)\(\s*old\s*\)", " ", s))
        return None, _txt(s) or None
    return s or None, None


def parse_date(text):
    """(first day, last day) covered by a date as typed, or None."""
    s = _txt(text)
    m = re.search(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2})(?!\d)", s)
    if m:
        d, mo, y = (int(x) for x in m.groups())
        y += 2000 if y < 100 else 0
        try:
            a = dt.date(y, mo, d)
        except ValueError:
            return None
        return (a, a) if d != 1 else (a, dt.date(y, mo, calendar.monthrange(y, mo)[1]))
    m = re.search(r"([A-Za-z]{3})[A-Za-z]*\s*[.\- ]*\s*(\d{4}|\d{2})(?!\d)", s)
    if m and m.group(1).lower() in _MON:
        mo, y = _MON[m.group(1).lower()], int(m.group(2))
        y += 2000 if y < 100 else 0
        return dt.date(y, mo, 1), dt.date(y, mo, calendar.monthrange(y, mo)[1])
    return None


def _months(a, b):
    return (b.year - a.year) * 12 + b.month - a.month


def overhaul(row, kind, as_on, progress):
    """Done / due / position of one overhaul. state: overdue, soon, ok, check, none."""
    done_t, due_t = _txt(row.get(kind + "Done")), _txt(row.get(kind + "Due"))
    done, due = parse_date(done_t), parse_date(due_t)
    out = {"done": done_t if done else "", "due": due_t if due else "", "state": "none"}
    if done and due:
        gap = _months(done[0], due[0])
        if gap < 12 or gap > CYCLE_MONTHS[kind] + 12:
            out.update(state="check", why="Done and due dates do not agree")
            return out
    if done and done[0] > as_on:
        out.update(state="check", why="Done date is after the sheet date")
        return out
    if not due:
        return out
    # A cell typed "Jan-29" is stored as 29 January of the year of typing.
    if (kind + "Due") in (row.get("dateCells") or []) and due[0].day > 1 and due[0].year <= as_on.year and not done:
        out.update(state="check", why="Due date may have been changed by the sheet")
        return out
    said = [parse_date(t) for k, t in progress if re.search(kind, k, re.I) and re.search(r"done|complet", t, re.I)]
    if any(d and d[0] > due[1] for d in said):
        out.update(state="check", why="Done after the due date shown; next due date not updated")
        return out
    if due[1] < as_on:
        out.update(state="overdue", months=_months(due[0], as_on))
    else:
        out["state"] = "soon" if _months(as_on, due[0]) <= 3 else "ok"
    return out


def txr_of(progress):
    dates, seen = [], False
    for k, t in progress:
        if re.search(r"txr", k, re.I):
            seen = True
        elif k:
            seen = seen and re.search(r"remark|renewal", k, re.I) is not None
        if seen and not re.search(r"\bdue\b", t, re.I):
            d = parse_date(t)
            if d:
                dates.append(d[0])
    dates = sorted(set(dates))
    return {"done": dates[-1].strftime("%d.%m.%Y") if dates else "", "all": [d.strftime("%d.%m.%Y") for d in dates], "state": "ok" if dates else "overdue"}


def _yes_no(t):
    f = re.findall(r"\b(yes|no|partly|partial)\b", _txt(t).lower())
    return f


def month_entry(x):
    """One month of one coach. kind: found, work, none, notinsp, away, blank."""
    f, att = _txt(x.get("found")), _txt(x.get("attention"))
    low = f.lower()
    if re.fullmatch(r"[-=.]*", low):
        # Only the attention column filled: the work is shown, not counted as a deficiency.
        kind = "work" if not re.fullmatch(r"[-=.]*|nil\.?|not (insp|att).*", att.lower()) else "blank"
    elif re.fullmatch(r"nil\.?|found satis.*|no def.*", low):
        kind = "none"
    elif re.search(r"not insp|not attended due|proceed for|visit", low):
        kind = "notinsp"
    elif re.search(r"^moved|coach is at|\bpoh\b|\bioh\b|coach is planned|coach shift|working in|inspected the coach in|condem", low):
        kind = "away"
    else:
        kind = "found"
    out = {"kind": kind, "found": f, "attention": att}
    pair = _yes_no(x.get("imprest"))
    rec, dis = _yes_no(x.get("recouped")), _yes_no(x.get("distributed"))
    if not rec and not dis:                 # one cell, two answers in the order of its heading
        rec, dis = pair[:1], pair[1:2]
    if kind in ("found", "work") or "yes" in (rec + dis):
        out["recouped"], out["distributed"] = (rec or ["blank"])[0], (dis or ["blank"])[0]
        out["imprest"] = ("done" if (out["recouped"], out["distributed"]) == ("yes", "yes") else
                          "blank" if (out["recouped"], out["distributed"]) == ("blank", "blank") else "pending")
    if kind != "found":
        return out
    res = _yes_no(x.get("resolved"))
    a = att.lower()
    if res:
        out["resolved"] = {"yes": "yes", "no": "no"}.get(res[0], "partly")
    elif re.fullmatch(r"[-=.]*", a):
        out["resolved"] = "blank"
    elif re.fullmatch(r"nil\.?|not att.*", a):
        out["resolved"] = "no"
    elif re.search(r"will be|to be att|waiting|await|planned|informed|l[ae]tter|submit", a):
        out["resolved"] = "planned"
    else:
        out["resolved"] = "attended"
    return out


def simplify(pts, tol=0.0012):
    """Fewer points for the same line (Douglas-Peucker), for logins without the other maps."""
    if len(pts) < 3:
        return pts
    keep, stack = {0, len(pts) - 1}, [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (y1, x1), (y2, x2) = pts[a][:2], pts[b][:2]
        n = math.hypot(x2 - x1, y2 - y1)
        best, at = 0, None
        for i in range(a + 1, b):
            y, x = pts[i][:2]
            d = abs((x2 - x1) * (y1 - y) - (x1 - x) * (y2 - y1)) / n if n else math.hypot(x - x1, y - y1)
            if d > best:
                best, at = d, i
        if at is not None and best > tol:
            keep.add(at)
            stack += [(a, at), (at, b)]
    return [pts[i] for i in sorted(keep)]


def _stations(network_map):
    nm = network_map or {}
    st = nm.get("stations") or {}
    placed = list(st.values()) if isinstance(st, dict) else st
    codes = {s["code"]: s for s in nm.get("allStations") or [] if s.get("code")}
    machines = {}
    for s in placed:
        codes.setdefault(s.get("code"), s)
        for m in s.get("machines") or []:
            machines.setdefault(machine_join_key(m.get("machine")), (m.get("machine"), s))
    for code, s in new_lines.places(nm.get("newLines")).items():      # lines under construction
        codes.setdefault(code, s)
    return codes, machines


def _place(text, codes):
    """First station code of the text that is on the map, and the code as written."""
    first, whole = None, re.sub(r"^AT ", "", _txt(text).upper())
    if len(whole) > 5 and whole in codes:              # a station written with its full name
        return whole, codes[whole]
    for tok in re.findall(r"[A-Z]{2,5}", _txt(text).upper()):
        if tok in ("NIL", "WITH", "THE"):
            continue
        first = first or tok
        c = WORKSHOP_STATION.get(tok, tok)
        if c in codes:
            return tok, codes[c]
    return first, None


def build(coaches, inspections, network_map=None, today=None):
    codes, on_map = _stations(network_map)
    divisions = {d["division"]: d for d in coaches["divisions"]}
    as_ons = [parse_date(d.get("asOf")) for d in divisions.values() if d.get("asOf")]
    today = today or dt.date.today()
    # Missing or mistyped (well in the future) "as on" date: the day of the refresh is used.
    as_on = max((a[0] for a in as_ons if a and a[0] <= today + dt.timedelta(days=31)), default=today)

    condemned = []
    for r in (coaches.get("condemned") or {}).get("rows") or []:
        ks = coach_keys(r.get("coach"))
        condemned.append({**{k: _txt(r.get(k)) for k in ("div", "coach", "built", "declared", "location", "status")}, "keys": ks})
    cond_by_key = {k: c for c in condemned for k in c["keys"]}

    out, by_key, issues = [], {}, []
    for div in DIVS:
        for row in (divisions.get(div) or {}).get("rows") or []:
            keys = coach_keys(row.get("coach"))
            twin = next((by_key[k] for k in keys if k in by_key), None)
            if twin is not None:
                twin["also"].append({"div": div, "slNo": row.get("slNo"), "machine": _txt(row.get("machine")), "poh": _txt(row.get("pohDue")), "ioh": _txt(row.get("iohDue"))})
                for k in keys:
                    by_key.setdefault(k, twin)
                    if k not in twin["keys"]:
                        twin["keys"].append(k)
                continue
            prog = [(_txt(k), _txt(t)) for k, t in row.get("progress") or []]
            joined = " ; ".join(t for _, t in prog)
            now, was = machine_of(row.get("machine"))
            c = {"id": f"{div}-{row.get('slNo')}-{keys[0] if keys else _txt(row.get('coach'))}", "coach": _txt(row.get("coach")), "keys": keys, "div": div, "slNo": row.get("slNo"),
                 "built": _txt(row.get("built")), "machine": now, "oldMachine": was, "also": [],
                 "poh": overhaul(row, "poh", as_on, prog), "ioh": overhaul(row, "ioh", as_on, prog), "txr": txr_of(prog),
                 "notes": [t for k, t in prog if not re.fullmatch(r"(?i)(done|completed)?\s*(on|om)?\s*[\d./-]+", t)]}
            pos_text = _txt(row.get("position"))
            shown = pos_text or joined
            if re.search(r"condem", shown, re.I):
                c["position"] = "condemn"
            elif re.search(r"under\s+(poh|ioh)|inside workshop|in workshop|workshop", shown, re.I):
                c["position"] = "workshop"
            elif pos_text:
                c["position"] = "machine" if re.search(r"with machine", pos_text, re.I) else "spare"
            else:
                c["position"] = "machine" if now and re.search(r"with machine", _txt(row.get("location")), re.I) else ("unknown" if now else "spare")
            loc = _txt(row.get("location"))
            station = how = written = None
            if loc and not re.search(r"with machine", loc, re.I):
                written, station = _place(loc, codes)
                how = "Location column"
            elif c["position"] == "machine" and now:
                hit = on_map.get(machine_join_key(now))
                if hit:
                    station, how, written = hit[1], "Station of its machine", hit[1].get("code")
            if station is None and not written:
                m = re.search(r"\bat\s+([A-Z]{2,5})\b", joined, re.I) or re.search(r"@\s*([A-Z]{2,5})\b", joined + " " + _txt(row.get("machine")))
                cd = next((cond_by_key[k] for k in keys if k in cond_by_key), None)
                if m and m.group(1).upper() not in ("MYS", "UBL", "SBC", "DIV"):
                    written, station = _place(m.group(1), codes)
                    how = "Remark in the sheet"
                elif cd and cd["location"]:
                    written, station = _place(cd["location"], codes)
                    how = "Condemnation list"
            if now:
                hit = on_map.get(machine_join_key(now))
                c["machineOnMap"] = hit[0] if hit else None
            c["place"] = written or ""
            if station:
                c.update(station=station["code"], stationName=station.get("name") or "", lat=station["lat"], lon=station["lon"], how=how)
                if station.get("approx") or station.get("kind") == "new_line" and station.get("confidence") == "approximate":
                    c["approxPlace"] = True
            out.append(c)
            for k in keys:
                by_key.setdefault(k, c)

    # ---- monthly inspections ----
    months, unmatched = [], []
    for d in (inspections or {}).get("divisions") or []:
        for m in d.get("months") or []:
            if m not in months:
                months.append(m)
        for row in d.get("rows") or []:
            keys = coach_keys(row.get("coach"))
            hist = {m: month_entry(x) for m, x in (row.get("months") or {}).items()}
            c = next((by_key[k] for k in keys if k in by_key), None)
            if c is None:
                unmatched.append({"div": d["division"], "coach": _txt(row.get("coach")), "machine": _txt(row.get("machine")), "history": hist})
            elif "history" in c:
                # The coach moved between divisions, so two blocks carry it. For each month an
                # actual inspection wins over "moved" or blank; its own division wins a tie.
                own, differ = d["division"] == c["div"], []
                for m, x in hist.items():
                    old = c["history"].get(m)
                    a, b = _RANK[old["kind"]] if old else 9, _RANK[x["kind"]]
                    if a == b == 0:
                        differ.append(m)
                        c.setdefault("otherHistory", []).append({"month": m, "div": c["inspDiv"], **old} if own else {"month": m, "div": d["division"], **x})
                    if b < a or (b == a and own):
                        c["history"][m] = x
                issues.append({"coach": c["coach"], "div": c["div"], "what": f"Written twice in the inspection sheet ({c['inspDiv']} and {d['division']})" + (", with different entries for " + ", ".join(differ) if differ else "")})
                c["inspDiv"] = d["division"] if own else c["inspDiv"]
            else:
                c["history"], c["inspDiv"] = hist, d["division"]
    months.sort(key=lambda m: FY_MONTHS.index(m) if m in FY_MONTHS else 99)

    monthly = []
    everyone = [(c["inspDiv"], c["history"]) for c in out if "history" in c] + [(u["div"], u["history"]) for u in unmatched]
    for m in months:
        for div in DIVS:
            e = [h[m] for dv, h in everyone if dv == div and m in h]
            found = [x for x in e if x["kind"] == "found"]
            monthly.append({"month": m, "div": div, "inspected": len(found) + sum(x["kind"] == "none" for x in e), "found": len(found),
                            "attended": sum(x["resolved"] in ("attended", "yes") for x in found),
                            "imprest": {k: sum(x.get("imprest") == k for x in e) for k in ("pending", "done", "blank")}})
    for c in out:
        h = c.get("history") or {}
        last = next((m for m in reversed(months) if h.get(m, {}).get("kind") in ("found", "none")), None)
        c["lastInspected"] = last
        c["imprestPending"] = [m for m in months if h.get(m, {}).get("imprest") == "pending"]
        c["deficient"] = bool(last and h[last]["kind"] == "found" and h[last]["resolved"] != "yes")

    # ---- points to check in the sheets ----
    for c in out:
        for a in c["also"]:
            issues.append({"coach": c["coach"], "div": c["div"], "what": f"Also written in the {a['div']} list, serial {a['slNo']}"})
        for k in ("poh", "ioh"):
            if c[k]["state"] == "check":
                issues.append({"coach": c["coach"], "div": c["div"], "what": f"{k.upper()}: {c[k]['why']} (done {c[k]['done'] or 'blank'}, due {c[k]['due'] or 'blank'})"})
        if c["position"] == "unknown":
            issues.append({"coach": c["coach"], "div": c["div"], "what": "Location is blank"})
        if "history" not in c:
            issues.append({"coach": c["coach"], "div": c["div"], "what": "Not found in the inspection sheet"})
    for u in unmatched:
        issues.append({"coach": u["coach"], "div": u["div"], "what": "In the inspection sheet, but not in the coach lists"})
    both = {}
    for c in out:
        if c["machine"] and c["position"] != "condemn":
            both.setdefault(machine_join_key(c["machine"]), []).append(c)
    for cs in both.values():
        if len(cs) > 1:
            issues.append({"coach": ", ".join(c["coach"] for c in cs), "div": cs[0]["div"], "what": f"Two coaches are written against {cs[0]['machine']}"})
    for c in condemned:
        c["inList"] = any(k in by_key for k in c.pop("keys"))
    for c in out:
        c.pop("keys")
    tracks = {d: [{"pts": simplify(s["pts"]), "dbl": bool(s.get("dbl"))} for s in segs if s.get("pts")] for d, segs in ((network_map or {}).get("tracksByDiv") or {}).items()}
    return {"asOf": as_on.strftime("%d.%m.%Y"), "coaches": out, "months": months, "monthly": monthly, "inspectionOnly": unmatched,
            "condemned": {"asOf": (coaches.get("condemned") or {}).get("asOf"), "rows": condemned}, "requirement": coaches.get("requirement"),
            "sheetSummary": coaches.get("summaries") or [], "issues": issues, "tracksByDiv": tracks, "divColor": (network_map or {}).get("divColor") or {},
            "newLines": new_lines.light((network_map or {}).get("newLines"), simplify)}
