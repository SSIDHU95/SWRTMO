"""Failure History adapter. All machines, dates, parts and texts are invented."""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import payload_parts
from sources import machine_history as mh

TODAY = dt.date(2026, 12, 20)
FLEET = [{"machine": "BCM-990", "type": "BCM", "div": "UBL", "homeDiv": "UBL", "workingAt": "POH", "commissionDate": "01.05.2015"}, {"machine": "DUO-9901", "type": "DUO", "div": "SBC", "workingAt": "SBC"}]


def fail(date, **k):
    x = {"group": "ENGINE", "date": date, "fixed": "", "days": "", "block": "No", "what": "belt broken", "action": "", "part": "", "again": "", "remarks": ""}
    x.update(k)
    return x


def hist(failures=(), items=()):
    return {"list": [], "machines": [{"tab": "T", "machine": "BCM 990", "commissioned": "", "items": list(items), "failures": list(failures)}]}


def tmc(*rows):
    return {"2026": [{"Machine": m, "Date of Failure": d, "Broad Category": "MECHANICAL", "Details of Failure": "x", "Duration (Minutes)": n} for m, d, n in rows]}


def one(h, t=None):
    r = mh.build(h, t or {}, FLEET, TODAY)
    return r, next(m for m in r["machines"] if m["machine"] == "BCM-990")


class Dates(unittest.TestCase):
    def read(self, a, b="", n=""):
        return mh.failure_dates(a, b, n, TODAY)

    def test_typed_in_a_us_style_sheet_is_turned_round(self):
        self.assertEqual(self.read("11.01.2017~mm-dd-yyyy", "11.02.2017~mm-dd-yyyy", "1")[0], dt.date(2017, 11, 1))

    def test_pasted_date_is_kept(self):
        for style in ("mm-dd-yy", "M/d/yyyy", "m/d/yyyy", "dd/mm/yyyy", "General", ""):
            self.assertEqual(self.read(f"05.03.2024~{style}", f"07.03.2024~{style}", "2")[0], dt.date(2024, 3, 5), style)

    def test_order_with_the_repair_date_decides(self):
        self.assertEqual(self.read("10.05.2020~mm-dd-yy", "05.10.2020", "1")[0], dt.date(2020, 10, 5))

    def test_wrong_dates_are_marked_not_corrected(self):
        d, text, fixed, why = self.read("27.08.2024", "28.07.2024", "2")
        self.assertEqual((text, fixed, why), ("27.08.2024", "28.07.2024", "Repaired before it failed"))
        self.assertIn("cannot be read", self.read("13-0602026")[3])

    def test_two_days_and_month_names(self):
        self.assertEqual(mh.plain_date("15/16.02.2022"), dt.date(2022, 2, 15))
        self.assertEqual(mh.plain_date("09/10-03-2019"), dt.date(2019, 3, 9))
        self.assertEqual(mh.plain_date("07-08/04/2025"), dt.date(2025, 4, 7))
        self.assertEqual(mh.plain_date("10-03-2019"), dt.date(2019, 3, 10))
        self.assertEqual(mh.plain_date("APRIL 2024 one replaced"), dt.date(2024, 4, 1))
        self.assertIsNone(mh.plain_date("During POH"))

    def test_before_commissioning_is_marked(self):
        self.assertIn("before commissioning", one(hist([fail("20.06.2009")]))[1]["failures"][0]["check"])


class Records(unittest.TestCase):
    def test_same_failure_is_linked_once_and_never_added(self):
        r, m = one(hist([fail("10.03.2026"), fail("11.03.2026")]), tmc(("BCM 990", "11.03.2026", "20"), ("DUO 9901", "11.03.2026", "")))
        self.assertEqual((r["linked"], m["count"]["all"], len(r["tmc"])), (1, 2, 2))
        self.assertEqual([f.get("tmc") for f in m["failures"]], [0, None])

    def test_far_dates_are_not_linked(self):
        self.assertEqual(one(hist([fail("10.03.2026")]), tmc(("BCM 990", "14.03.2026", "")))[0]["linked"], 0)

    def test_block_and_repeat(self):
        for t, w in (("Yes", "yes"), ("under block", "yes"), ("N0", "no"), ("No (at siding)", "no"), ("m/c movement", "no"), ("", "")):
            self.assertEqual(mh.in_block(t), w, t)
        for t, w in (("yes(16/7/2010)", True), ("Repetative", True), ("no(20/5/24)", False), ("", False)):
            self.assertEqual(mh.repeat_of(t), w, t)

    def test_register_is_newest_first(self):
        m = one(hist(items=[{"name": "LAST IOH DETAILS", "entries": [["01.11.2011", "4705.0"], ["06.02.2024", "14395.0"]]}, {"name": "LAST SELF STARTER REPLACED", "entries": [["N.A", ""]]}]))[1]
        self.assertEqual(m["register"][0], {"item": "IOH", "entries": [["06.02.2024", "14395"], ["01.11.2011", "4705"]]})
        self.assertEqual(m["register"][1]["entries"], [])

    def test_division_is_never_poh(self):
        self.assertEqual(one(hist([fail("10.03.2026")]))[1]["div"], "UBL")

    def test_tmc_alone_still_works(self):
        r = mh.build(None, tmc(("BCM 990", "11.03.2026", "20")), FLEET, TODAY)
        self.assertEqual((len(r["tmc"]), sum(m["filled"] for m in r["machines"])), (1, 0))

    def test_only_ticked_logins_get_the_part(self):
        parts = payload_parts.split_payload({"meta": {}, "failureHistory": {"machines": []}})
        self.assertEqual([p["tabs"] for p in parts if "failureHistory" in p["payload"]], [["history"]])


if __name__ == "__main__":
    unittest.main()
