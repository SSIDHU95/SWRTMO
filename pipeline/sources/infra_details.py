"""Facilities of the available sidings, and the sanctioned sidings and rest houses
one by one, for the station drawers of the Infrastructure Planning tab.

Tables read from the `sidings_rest_house` payload:
  availableSidingFacilities   tab "Available Siding's Facilities"
  sanctionedSidingStatus      tab "TM Sanctioned Siding Status"
  sanctionedRestHouseStatus   tab "TM Sanctioned RH Status"

Entries and remarks are passed on as written in the sheet. Nothing is worked out,
except that a TDC written inside a remark is also given on its own.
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
            out.append(dict(kind=kind, div=r.get('division'), srden=r.get('srden'), srdenKey=r.get('srdenKey'), code=code, home=locate(code)[0], at=at,
                            name=_text(r.get('stationName')), steps=[[label, r.get(k)] for label, k in steps], remark=remark, tdc=tdc(remark),
                            agency='Division' if re.fullmatch(r'(?i)di?vis+i?on', agency) else agency, loa=_text(r.get('loaIssuedOn')), asOf=r.get('asOf') or as_of))
    return out
