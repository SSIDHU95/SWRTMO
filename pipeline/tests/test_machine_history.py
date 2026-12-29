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
        return mh.failure_dates([(a, b, n)], TODAY)[0]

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

    def test_a_style_without_a_day_above_12_was_typed(self):
        # Typed 05-03-2024 is stored as 3 May; typed 25-03-2024 stays text.
        cells = ["03.05.2024~m/d/yyyy", "04.06.2024~m/d/yyyy", "08.07.2024~m/d/yyyy", "25-03-2024", "17-06-2024", "28-07-2024", "19-08-2024"]
        self.assertGreater(mh.Styles(cells).reversed["m/d/yyyy"], 0.9)
        # The same days, but the style also holds days above 12: pasted, stored correctly.
        cells = ["03.05.2024~mm-dd-yy", "04.06.2024~mm-dd-yy", "25.03.2024~mm-dd-yy", "17.06.2024~mm-dd-yy", "28.07.2024~mm-dd-yy", "19.08.2024~mm-dd-yy"]
        self.assertLess(mh.Styles(cells).reversed["mm-dd-yy"], 0.1)

    def test_order_of_the_entries_decides(self):
        rows = [(d, d, "0") for d in ("25.02.2026~x", "04.03.2026~x", "03.04.2026~x", "08.05.2026~x", "21.08.2026~x")]
        self.assertEqual([x[0].month for x in mh.failure_dates(rows, TODAY)], [2, 3, 4, 5, 8])

    def test_a_date_shown_as_a_number(self):
        z = mh.Styles(["45328", "45510", "25-03-2024", "17-06-2024", "28-07-2024"])
        self.assertEqual(z.readings("45328")[1][0], dt.date(2024, 6, 2))
        self.assertGreater(z.reversed["number"], 0.9)

    def test_month_only(self):
        self.assertEqual(self.read("24.06.2026~mmm-d")[:2], (dt.date(2024, 6, 1), "Jun 2024"))
        self.assertEqual(self.read("01.09.2022~mmm-yy")[1], "Sep 2022")

    def test_night_over_two_days(self):
        for t, d in (("10-11/09/26", (2026, 9, 10)), ("18/19/07/26", (2026, 7, 18)), ("26/-27/12/2024", (2024, 12, 26)), ("30/01-08-2026", (2026, 7, 31)), ("19 and 20.06.24", (2024, 6, 19))):
            self.assertEqual(mh.plain_date(t), dt.date(*d), t)

    def test_before_commissioning_is_marked(self):
        self.assertIn("before commissioning", one(hist([fail("20.06.2009")]))[1]["failures"][0]["check"])


class Records(unittest.TestCase):
    def test_same_failure_is_linked_once_and_never_added(self):
        r, m = one(hist([fail("10.03.2026"), fail("11.03.2026")]), tmc(("BCM 990", "11.03.2026", "20"), ("DUO 9901", "11.03.2026", "")))
        self.assertEqual((r["linked"], m["count"]["all"], len(r["tmc"])), (1, 2, 2))
        self.assertEqual([f.get("tmc") for f in m["failures"]], [0, None])

    def test_two_machines_of_the_same_name(self):
        self.assertEqual({mh.key_of(n) for n in ("T-28 (03&04)", "T-28 (403&404)", "T-28 (403 & 404)")}, {"T28403"})
        self.assertEqual({mh.key_of(n) for n in ("T-28 (908A&B)", "T-28 908A&B", "T-28(908A &B)")}, {"T28908"})
        self.assertEqual(mh.key_of("08-475 UNIMAT-4S- 9917"), mh.key_of("UNI-9917"))

    def test_block_pasted_twice_counts_once(self):
        h = hist([fail("10.03.2026")])
        h["machines"].append(h["machines"][0])
        r, m = one(h)
        self.assertEqual(m["count"]["all"], 1)
        self.assertIn("pasted twice", r["issues"][0]["what"])

    def test_a_machine_without_failures_has_counts(self):
        self.assertEqual(one(hist(items=[{"name": "LAST IOH DETAILS", "entries": [["01.11.2011", "4705.0"]]}]))[1]["count"]["all"], 0)

    def test_minutes_and_hours_are_not_days(self):
        for t, w in (("15min", (0, "15 min")), ("2hr 30mins", (0, "2 h 30 min")), ("01 Hour", (0, "1 h")), ("18 days", (18, "")), ("1day", (1, "")), ("3", (3, ""))):
            self.assertEqual(mh.down_time(t), w, t)

    def test_group_spelling(self):
        for t, w in (("HYDARULIC", "Hydraulic"), ("ELECRICAL", "Electrical"), ("PNEUMAIC", "Pneumatic"), ("TAMPING UNIT", "Tamping bank"), ("CRANE", "Crane"), ("", "Not stated")):
            self.assertEqual(mh.group_name(t), w, t)

    def test_start_of_the_record_and_month_table(self):
        h = hist([fail("10.03.2026")])
        h["list"] = [{"machine": "BCM 990", "type": "BCM", "division": "UBL", "commissioned": "15-05-2015", "from": "20-06-2016"}]
        h["status"] = {"columns": [], "rows": [], "total": None}
        r, m = one(h)
        self.assertEqual((m["from"], r["issues"], r["status"]), ("20.06.2016", [], h["status"]))
        h["list"][0]["commissioned"] = "15-05-2012"
        self.assertIn("Commissioning date differs", one(h)[0]["issues"][0]["what"])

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
