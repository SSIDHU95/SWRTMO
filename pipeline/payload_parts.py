"""Splits the built dashboard payload into per-tab "parts" (audit finding
F04, added 5-Dec-2026).

Why: until now every signed-in login downloaded the WHOLE payload (every
tab's data) and the website merely hid the tabs that login was not allowed
to see. Anyone opening the browser's developer tools could still read the
hidden tabs' data. Now push_to_supabase.py also writes each part as its
own row in the `dashboard_parts` table, tagged with the tabs it belongs
to, and a database rule (row-level security) hands a login only the rows
for the tabs ticked for it in the admin portal. Admins receive every part.

Each part: {"part": name, "tabs": [tab keys], "needs": tab key or None,
            "payload": {top-level payload keys -> data}}
  tabs  = a login receives the part if ANY of these tabs is ticked for it
          ("*" = every signed-in login).
  needs = an extra tab that must ALSO be ticked (used for the Assistant).

Shared data: Overview, Progress, Shortfall, Exceptions and Fleet Health
all draw on the same machine-level data (machine drawers, KPI tiles), so
that data travels as one "ops" part to anyone with any of those tabs.
Card-level choices inside a tab remain display-only.

Any top-level payload key this module doesn't know about goes into an
"unassigned" part that only admins receive (tabs = []), so a new block
added to the pipeline later is never leaked by accident -- add it to
PART_SPECS below when that happens.
"""

OPS_TABS = ["overview", "progress", "shortfall", "exceptions", "fleet"]

# (part name, tabs, needs, {top-level key: None for the whole block, or a
#  list of sub-keys to take from it}). A key/sub-key pair must appear in
#  at most one part.
PART_SPECS = [
    # "shortfall" is the (currently empty) Remarks-column loss log; the
    # Sr.DEN alert banner on several tabs (incl. Infrastructure) reads it,
    # so it travels with "meta" to every login.
    ("core", ["*"], None, {"meta": None, "shortfall": None}),
    ("ops", OPS_TABS, None, {
        "progress": None, "exceptions": None, "networkMap": None,
        "fleet": "__all_but_doubleShift__",
    }),
    # 21-Dec-2026: the map drawer's last 15 Daily Progress records per
    # machine -- same logins as the map, kept as its own part so the main
    # "ops" part does not grow.
    ("maphistory", OPS_TABS, None, {"mapHistory": None}),
    # 25-Dec-2026: block plan of the coming days, shown in the machine drawers.
    ("blockplan", OPS_TABS, None, {"blockPlan": None}),
    ("doubleshift", ["doubleshift"], None, {"fleet": ["doubleShift"]}),
    ("actionplan53", ["actionplan53"], None, {"actionPlan53": None}),
    ("unitcost", ["unitcost"], None, {"unitCost": None}),
    ("infra", ["infra"], None, {"infra": None, "infraMap": None}),
    ("history", ["history"], None, {"failureHistory": None}),
    ("camping", ["camping"], None, {"campingCoaches": None}),
    ("tenders", ["tenders"], None, {"tendersContracts": None}),
    ("indent", ["indent"], None, {"indentPosition": None}),
    ("raw_shortfall", ["shortfall", "livesources"], None, {"rawSources": ["shortfallReasonsRaw"]}),
    ("raw_other", ["livesources"], None, {"rawSources": "__all_but_shortfallReasonsRaw__"}),
    ("assistant", OPS_TABS, "assistant", {"assistant": None}),
    # Package B (13-Dec-2026): rows where a source sheet disagrees with
    # itself, for correcting at source. No tab grants it, so only admins
    # (who receive every part) get it.
    ("sheetchecks", [], None, {"sheetChecks": None}),
]


def _take(block, how):
    """Returns the part of `block` described by `how`, or None if empty."""
    if how is None:
        return block
    if not isinstance(block, dict):
        return None
    if isinstance(how, str) and how.startswith("__all_but_"):
        skip = how[len("__all_but_"):-2]
        out = {k: v for k, v in block.items() if k != skip}
    else:
        out = {k: block[k] for k in how if k in block}
    return out or None


def split_payload(payload):
    """List of part rows (see module docstring), in PART_SPECS order, plus
    an admins-only "unassigned" part for any unknown top-level key. Parts
    with no data this run are left out (the push deletes their old rows)."""
    parts = []
    known = set()
    for name, tabs, needs, keys in PART_SPECS:
        body = {}
        for key, how in keys.items():
            known.add(key)
            if key not in payload:
                continue
            taken = _take(payload[key], how)
            if taken is not None:
                body[key] = taken
        if body:
            parts.append({"part": name, "tabs": list(tabs), "needs": needs, "payload": body})
    extra = {k: v for k, v in payload.items() if k not in known}
    if extra:
        parts.append({"part": "unassigned", "tabs": [], "needs": None, "payload": extra})
    return parts


def merge_parts(parts):
    """Rebuilds a payload from parts (the website does the same in JS).
    Used by the tests to prove nothing is lost or duplicated."""
    out = {}
    for p in parts:
        for key, val in p["payload"].items():
            if key in out and isinstance(out[key], dict) and isinstance(val, dict):
                out[key].update(val)
            else:
                out[key] = val
    return out
