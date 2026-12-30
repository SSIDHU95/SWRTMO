"""Facilities of the available sidings, and the sanctioned sidings and rest houses
one by one, for the station drawers of the Infrastructure Planning tab.

Tables read from the `sidings_rest_house` payload:
  availableSidingFacilities   tab "Available Siding's Facilities"
  sanctionedSidingStatus      tab "TM Sanctioned Siding Status"
  sanctionedRestHouseStatus   tab "TM Sanctioned RH Status"

Entries and remarks are passed on as written in the sheet. Two things are worked out:
a TDC written inside a remark is also given on its own, and each work gets one position:
  finishing   main work done (sidings: track and S&T both Y; rest houses: civil work Y)
  progress    the remark says work is going on or part of it is done
  start       agency fixed, work not begun
  tender      estimate sanctioned or vetted, no agency yet
  estimate    estimate not ready
  none        nothing filled that shows the position
The Y/N columns are used first; the remark decides only between "start" and "progress".
A work that is handed over has no position and is not listed on the map of works.
"""
import re

SIDING_STEPS = [('ESP', 'esp'), ('SIP', 'sip'), ('CRS sanction', 'crs'), ('Detailed estimate', 'estimateVetted'), ('Agency', 'agencyAvailable'),
                ('Track work', 'trackWorksCompleted'), ('S&T work', 'sntWorksCompleted')]
REST_HOUSE_STEPS = [('Estimate', 'estimate'), ('Agency', 'agencyAvailable'), ('Civil work', 'civil'), ('Electrical work', 'electrical'),
                    ('Water and sanitation', 'water'), ('Furniture', 'furniture'), ('Handed over', 'handedOver')]
FACILITIES = [('power', '3-phase electric supply'), ('road', 'Approach road'), ('water', 'Water facility'), ('path', 'Pathway'),
              ('restHouse', 'Rest house'), ('ramp', 'Ramp')]
_TDC = re.compile(r'\bT\.?D\.?C\.?(?![A-Za-z])\s*(?:is\b|for\b[^:;,\n]*:)?\s*[:.=\-\u2013]*\s*([^,;)\n]*\d[^,;)\n]*)', re.I)
_SHIFTED = re.compile(r'\bshifted\s+to\s+([A-Z]{2,5})\b')


def _text(v):
    return re.sub(r'\s+', ' ', str(v if v is not None else '')).strip()


def _remark(v):
    s = str(v if v is not None else '').strip()
    return '' if s in ('None', '-') else s


_GOING_ON = re.compile(r'(?:in|under)\s+(?:progress|process)', re.I)
# Papers, not work on the ground ("ESP under process", "estimate under process").
_PAPER = re.compile(r'\b(?:esp|sip|gad|drawings?|plans?|estimates?|tenders?|proposals?|approvals?|vetting)\b', re.I)
_BEGUN = re.compile(r'\bwork\s+(?:has\s+been\s+|is\s+)?started\b|\b(?:casted|commissioned|laid)\b|\bwork\s+(?:has\s+been\s+|is\s+)?completed\b|'
                    r'\b(?:laying|fixing|linking)\b[^.]*\bpending\b', re.I)
_CRS_LEFT = re.compile(r'\bcrs\b[^.,;]*(?:under\s+(?:process|progress)|to\s+be\s+(?:sanctioned|obtained)|await)', re.I)
_STOPPED = re.compile(r'\b(?:agency|contract)\b[^.;]*\bterminat', re.I)



def under_way(remark):
    """True if the remark says work on the ground is going on or partly done."""
    for part in re.split(r'[.;\n]|,(?!\d)', _text(remark)):
        if _CRS_LEFT.search(part) or _BEGUN.search(part):
            return True
        if _GOING_ON.search(part) and not _PAPER.search(part):
            return True
    return False


def siding_position(r):
    if r.get('trackWorksCompleted') and r.get('sntWorksCompleted'):
        return 'finishing'
    if under_way(r.get('remark')):
        return 'progress'
    if r.get('agencyAvailable') or re.search(r'\bLOA\s+issued', _text(r.get('remark')), re.I):
        return 'start'
    if r.get('estimateVetted'):
        return 'tender'
    known = [r.get(k) for _, k in SIDING_STEPS]
    return 'estimate' if any(v is not None for v in known) else 'none'


def rest_house_position(r):
    if r.get('civil'):
        return 'finishing'
    if under_way(r.get('status')):
        return 'progress'
    if r.get('agencyAvailable'):
        return 'start'
    if r.get('estimate'):
        return 'tender'
    known = [r.get(k) for _, k in REST_HOUSE_STEPS]
    return 'estimate' if any(v is not None for v in known) else 'none'


def tdc(remark):
    """The target date written in a remark ("work under progress,TDC: Feb-27"), or None."""
    m = _TDC.search(str(remark or ''))
    return m.group(1).strip(' .') or None if m else None


def tone(v):
    """good, bad or part for an entry such as "Yes", "No" or "Single phase available"."""
    s = _text(v).lower()
    if not s:
        return None
    if re.fullmatch(r'(?:y|yes|available(?: ?\(\d+ connections?\))?)\.?', s):
        return 'good'
    return 'bad' if re.match(r'(?:n|no|na|nil|not available)\b(?! ?t adequate)', s) and 'adequate' not in s else 'part'


def build_facilities(rows, locate):
    out = []
    for r in rows or []:
        code = _text(r.get('station'))
        if not code:
            continue
        out.append(dict(div=r.get('division'), code=code, at=locate(code)[0], srden=r.get('srden'), srdenKey=r.get('srdenKey'), section=r.get('section'),
                        km=r.get('km'), lengthM=r.get('lengthM'), tm=bool(r.get('tm')), rgm=bool(r.get('rgm')), asOf=r.get('asOf'),
                        items=[[label, r.get(k), tone(r.get(k))] for k, label in FACILITIES]))
    return out


def build_works(siding_rows, rest_rows, locate, as_of=None):
    """`locate(code)` gives (station code on the map, found or not). A work whose remark
    says it was shifted to another station is shown at that station as well."""
    out = []
    for kind, rows, steps in (('siding', siding_rows, SIDING_STEPS), ('rh', rest_rows, REST_HOUSE_STEPS)):
        for r in rows or []:
            code = _text(r.get('station'))
            if not code:
                continue
            remark, at = _remark(r.get('remark') if kind == 'siding' else r.get('status')), locate(code)[0]
            moved = _SHIFTED.search(remark)
            if moved and locate(moved.group(1))[1]:
                at = locate(moved.group(1))[0]
            agency = _text(r.get('executingAgency'))
            position = None if r.get('handedOver') else siding_position(r) if kind == 'siding' else rest_house_position(r)
            out.append(dict(kind=kind, pos=position, held='Agency terminated' if _STOPPED.search(remark) else None,
                            div=r.get('division'), srden=r.get('srden'), srdenKey=r.get('srdenKey'), code=code, home=locate(code)[0], at=at,
                            name=_text(r.get('stationName')), steps=[[label, r.get(k)] for label, k in steps], remark=remark, tdc=tdc(remark),
                            agency='Division' if re.fullmatch(r'(?i)di?vis+i?on', agency) else agency, loa=_text(r.get('loaIssuedOn')), asOf=r.get('asOf') or as_of))
    return out
