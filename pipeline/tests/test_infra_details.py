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


if __name__ == '__main__':
    unittest.main()
