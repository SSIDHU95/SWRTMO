"""Facilities of available sidings and details of sanctioned works. Names and figures are invented."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from sources import infra_details as d

PLACES = {'AAA', 'BBB'}


def locate(code):
    return {'OLD': 'AAA'}.get(code, code), {'OLD': 'AAA'}.get(code, code) in PLACES


class Facilities(unittest.TestCase):
    def test_entries_stay_as_written(self):
        f = d.build_facilities([dict(division='UBL', station='OLD', lengthM=210, tm=True, power='LOA is Available', road='Yes', water='No( Pipe laid)', ramp=None)], locate)[0]
        self.assertEqual((f['code'], f['at'], f['lengthM'], f['tm'], f['rgm']), ('OLD', 'AAA', 210, True, False))
        self.assertEqual(f['items'][0], ['3-phase electric supply', 'LOA is Available', 'part'])
        self.assertEqual([i[2] for i in f['items']], ['part', 'good', 'bad', None, None, None])

    def test_tone(self):
        for text, want in (('Yes', 'good'), ('Available (2 connections)', 'good'), ('No', 'bad'), ('Not adequate', 'part'),
                           ('Single phase available', 'part'), ('LOA is Available', 'part'), ('', None), (None, None)):
            self.assertEqual(d.tone(text), want, text)

    def test_missing_table(self):
        self.assertEqual(d.build_facilities(None, locate), [])
        self.assertEqual(d.build_works(None, None, locate), [])


class Works(unittest.TestCase):
    def test_tdc_only_when_written(self):
        for text, want in (('work under progress,TDC: Feb-27', 'Feb-27'), ('Drawing under approval (TDC 15.11.2026), then estimate', '15.11.2026'),
                           ('T.D.C - 31.03.2027.', '31.03.2027'), ('Tender called on 25.11.26', None), ('TDC to be fixed', None), (None, None)):
            self.assertEqual(d.tdc(text), want, text)

    def test_steps_remark_and_blank(self):
        w = d.build_works([dict(division='MYS', station='AAA', esp=True, sip=False, crs=None, remark=' Two lines\nof text ', executingAgency='DIvision')], [], locate, '01.01.2027')[0]
        self.assertEqual(w['steps'][:3], [['ESP', True], ['SIP', False], ['CRS sanction', None]])
        self.assertEqual((w['remark'], w['agency'], w['asOf'], w['tdc']), ('Two lines\nof text', 'Division', '01.01.2027', None))

    def test_shifted_work_is_known_at_both_stations(self):
        w = d.build_works([], [dict(division='UBL', station='AAA', status='Work of AAA shifted to BBB. Started.'), dict(division='UBL', station='AAA', status='shifted to ZZZ'), dict(division='UBL', station='AAA', status='-')], locate)
        self.assertEqual([(x['home'], x['at']) for x in w], [('AAA', 'BBB'), ('AAA', 'AAA'), ('AAA', 'AAA')])
        self.assertEqual(w[2]['remark'], '')


def siding(remark="", **k):
    x = {"division": "UBL", "srden": "East", "srdenKey": "UBL Sr.DEN/E", "station": "XYZ", "esp": False, "sip": False, "crs": False, "estimateVetted": True,
         "agencyAvailable": False, "trackWorksCompleted": False, "sntWorksCompleted": False, "remark": remark}
    x.update(k)
    return x


def rest(status="", **k):
    x = {"division": "SBC", "srden": "Sr.DEN/W", "station": "PQR", "estimate": True, "agencyAvailable": False, "civil": False, "electrical": False,
         "water": False, "furniture": False, "handedOver": False, "status": status}
    x.update(k)
    return x


class WorkPosition(unittest.TestCase):
    def test_siding(self):
        for want, r in (("estimate", siding(estimateVetted=False)), ("tender", siding("tender to be called")), ("start", siding("LOA issued on 01.01.2026, work yet to be start", agencyAvailable=True)),
                        ("start", siding("LOA issued on 01.01.2026")), ("progress", siding("work under progress", agencyAvailable=True)), ("progress", siding("CRS sanction under process")),
                        ("finishing", siding("40m extension work under progress.", trackWorksCompleted=True, sntWorksCompleted=True))):
            self.assertEqual(d.siding_position(r), want, r["remark"])

    def test_paper_work_is_not_work_on_the_ground(self):
        for t in ("ESP under process", "detailed estimate under preparation", "ESP approved, drawing under progress", "Track work not started.", "after yard remodeling work will be started", "work yet to start"):
            self.assertFalse(d.under_way(t), t)
        for t in ("Slab has been casted.", "Foundation work is in progress.", "80 m length has been commissioned", "Earth work under process", "Plinth work completed."):
            self.assertTrue(d.under_way(t), t)

    def test_rest_house(self):
        for want, r in (("finishing", rest("water supply required", civil=True)), ("progress", rest("Slab work under process.", agencyAvailable=True)), ("start", rest("Work yet to start", agencyAvailable=True)),
                        ("tender", rest("Tender has been called.")), ("estimate", rest(estimate=False)), ("none", rest("To be done by others", **{k: None for _, k in d.REST_HOUSE_STEPS}))):
            self.assertEqual(d.rest_house_position(r), want, r["status"])


class WorkPositionInList(unittest.TestCase):
    def build(self, h):
        return d.build_works((), h, lambda c: (c, True), "23.12.2026")

    def test_handed_over_has_no_position(self):
        self.assertIsNone(self.build([rest(handedOver=True)])[0]["pos"])

    def test_agency_terminated_is_marked(self):
        w = self.build([rest("Agency terminated due to delay", agencyAvailable=True), rest()])
        self.assertEqual([x["held"] for x in w], ["Agency terminated", None])


if __name__ == '__main__':
    unittest.main()
