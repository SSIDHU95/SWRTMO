"""Camping Coaches adapter. All coach numbers, machines and dates are invented."""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import payload_parts
from sources import camping_coaches as cc

AS_ON = dt.date(2026, 12, 12)


def row(sl, coach, machine, **k):
    base = {"slNo": sl, "coach": coach, "machine": machine, "built": "2001", "location": "With machine",
            "pohDone": "", "pohDue": "", "iohDone": "", "iohDue": "", "progress": [], "dateCells": []}
    base.update(k)
    return base


def coaches(ubl=(), sbc=(), mys=(), condemned=()):
    return {"divisions": [{"division": d, "asOf": "12.12.2026", "rows": list(r)} for d, r in (("UBL", ubl), ("SBC", sbc), ("MYS", mys))],
            "condemned": {"asOf": "01.12.2026", "rows": list(condemned)}, "requirement": None, "summaries": []}


def inspections(**k):
    return {"divisions": [{"division": d, "months": ["Oct", "Nov"], "rows": k.get(d, [])} for d in ("SBC", "UBL", "MYS")]}


NM = {"stations": {"AAA": {"code": "AAA", "name": "Alpha", "div": "UBL", "lat": 15.0, "lon": 75.0, "machines": [{"machine": "DUO 9901"}, {"machine": "T-28 (111 & 112)"}]},
                   "BBB": {"code": "BBB", "name": "Beta", "div": "MYS", "lat": 13.0, "lon": 76.0, "machines": [{"machine": "T-28 (222 & 223)"}]}},
      "allStations": [{"code": "UBL", "name": "Hub", "div": "UBL", "lat": 15.3, "lon": 75.1}],
      "tracksByDiv": {"UBL": [{"pts": [[15, 75], [15, 75.5], [15, 76]], "dbl": True}]}, "divColor": {"UBL": "#111"}}


class Keys(unittest.TestCase):
    def test_letters_zeros_and_two_numbers(self):
        self.assertEqual(cc.coach_keys("XT 099001"), ["99001"])
        self.assertEqual(cc.coach_keys("OO9001"), ["9001"])
        self.assertEqual(cc.coach_keys("91111 (990011)"), ["91111", "990011"])
        self.assertEqual(cc.coach_keys("91111.0"), ["91111"])

    def test_two_t28_sets_stay_apart(self):
        self.assertNotEqual(cc.machine_join_key("T-28 (111 & 112)"), cc.machine_join_key("T-28(222&223)"))
        self.assertEqual(cc.machine_join_key("T-28 (111 &112)"), cc.machine_join_key("T-28(111&112)"))

    def test_old_and_released_coaches_have_no_machine_now(self):
        self.assertEqual(cc.machine_of("Old coach of DUO-9901"), (None, "DUO-9901"))
        self.assertEqual(cc.machine_of("DUO 9901 Released"), (None, "DUO 9901"))
        self.assertEqual(cc.machine_of("DUO-9901"), ("DUO-9901", None))


class Dates(unittest.TestCase):
    def test_styles(self):
        for t in ("Jul 2026", "July.2026", "JULY.2026", "Jul-26", "Jul .26", "01.07.2026"):
            self.assertEqual(cc.parse_date(t), (dt.date(2026, 7, 1), dt.date(2026, 7, 31)), t)
        self.assertEqual(cc.parse_date("Done on 05.10.25")[0], dt.date(2025, 10, 5))
        for t in ("-", "", "Due", "31.02.2026"):
            self.assertIsNone(cc.parse_date(t), t)

    def state(self, **k):
        return cc.overhaul(row(1, "x", "y", **k), "poh", AS_ON, [tuple(p) for p in k.get("progress", [])])["state"]

    def test_due_month_counts_to_its_last_day(self):
        self.assertEqual(self.state(pohDone="Dec 2022", pohDue="Dec 2026"), "soon")
        self.assertEqual(self.state(pohDone="Nov 2022", pohDue="Nov 2026"), "overdue")
        self.assertEqual(self.state(pohDue="Apr 2027"), "ok")

    def test_wrong_dates_are_marked_not_corrected(self):
        r = cc.overhaul(row(1, "x", "y", pohDone="22.06.2026", pohDue="26.07.2026"), "poh", AS_ON, [])
        self.assertEqual((r["state"], r["done"], r["due"]), ("check", "22.06.2026", "26.07.2026"))
        self.assertEqual(self.state(pohDue="26.11.2026", dateCells=["pohDue"]), "check")
        self.assertEqual(self.state(pohDue="Aug 2026", progress=[["POH", "Done on 11.09.2026"]]), "check")

    def test_blank_is_not_recorded(self):
        self.assertEqual(self.state(), "none")

    def test_txr_dates_in_unnamed_columns_count_but_due_does_not(self):
        t = cc.txr_of([("IOH", "Done on 01.01.26"), ("TXR", "Done on 02.02.26"), ("Next TXR", "Due 06.12.26"), ("", "Done on 03.03.26")])
        self.assertEqual(t["done"], "03.03.2026")
        self.assertEqual(cc.txr_of([("IOH", "Done on 01.01.26"), ("", "note 02.02.26")])["state"], "overdue")


class Months(unittest.TestCase):
    def test_kinds(self):
        for t, k in (("NIL", "none"), ("-", "blank"), ("Not inspected", "notinsp"), ("Working in SBC DIV", "away"), ("2 fans not working", "found")):
            self.assertEqual(cc.month_entry({"found": t})["kind"], k, t)

    def test_imprest_is_two_answers(self):
        e = cc.month_entry({"found": "2 fans not working", "attention": "Repaired", "imprest": "Yes  No"})
        self.assertEqual((e["recouped"], e["distributed"], e["resolved"]), ("yes", "no", "attended"))

    def test_missing_answers_are_blank_never_no(self):
        e = cc.month_entry({"found": "2 fans not working", "imprest": "Yes"})
        self.assertEqual((e["recouped"], e["distributed"], e["imprest"]), ("yes", "blank", "pending"))
        e = cc.month_entry({"found": "2 fans not working"})
        self.assertEqual((e["recouped"], e["distributed"], e["imprest"]), ("blank", "blank", "blank"))

    def test_work_without_a_written_deficiency_is_kept(self):
        e = cc.month_entry({"found": "", "attention": "5 fans repaired", "imprest": "Yes Yes"})
        self.assertEqual((e["kind"], e["imprest"]), ("work", "done"))
        self.assertEqual(cc.month_entry({"found": "", "attention": "nil"})["kind"], "blank")

    def test_blank_attention_is_not_read_as_not_attended(self):
        self.assertEqual(cc.month_entry({"found": "2 fans"})["resolved"], "blank")
        self.assertEqual(cc.month_entry({"found": "2 fans", "attention": "Not attended"})["resolved"], "no")

    def test_new_columns_win(self):
        e = cc.month_entry({"found": "2 fans not working", "attention": "Repaired", "resolved": "Partly", "recouped": "Yes", "distributed": "No"})
        self.assertEqual((e["resolved"], e["recouped"], e["distributed"]), ("partly", "yes", "no"))


class Build(unittest.TestCase):
    def test_same_coach_in_two_lists_is_counted_once(self):
        r = cc.build(coaches(ubl=[row(1, "990011", "DUO 9901")], mys=[row(4, "91111 (990011)", "DUO-9901")]), None, NM)
        self.assertEqual(len(r["coaches"]), 1)
        self.assertEqual(r["coaches"][0]["also"][0]["div"], "MYS")
        self.assertTrue(any("Also written" in i["what"] for i in r["issues"]))

    def test_places(self):
        r = cc.build(coaches(ubl=[row(1, "91001", "DUO 9901"), row(2, "91002", "T-28 (222 &223)"), row(3, "91003", "BCM 9909"),
                                  row(4, "91004", "Old coach of BCM 9908", location="", progress=[["IOH", "Under POH at UBLS"]]),
                                  row(5, "91005", "Released coach of DGS 1", location="BBB")]), None, NM)
        got = {c["coach"]: (c.get("station"), c["position"]) for c in r["coaches"]}
        self.assertEqual(got, {"91001": ("AAA", "machine"), "91002": ("BBB", "machine"), "91003": (None, "machine"), "91004": ("UBL", "workshop"), "91005": ("BBB", "spare")})

    def test_missing_or_mistyped_as_on_date_uses_the_refresh_day(self):
        for bad in (None, "12.12.2062"):
            d = coaches(ubl=[row(1, "91001", "DUO 9901")])
            for x in d["divisions"]:
                x["asOf"] = bad
            self.assertEqual(cc.build(d, None, None, today=dt.date(2026, 12, 20))["asOf"], "20.12.2026")

    def test_works_without_map_and_inspections(self):
        r = cc.build(coaches(ubl=[row(1, "91001", "DUO 9901")]), None, None)
        self.assertEqual((r["months"], r["tracksByDiv"]), ([], {}))
        self.assertNotIn("lat", r["coaches"][0])

    def test_coach_in_two_inspection_blocks_keeps_both(self):
        a = {"coach": "91001", "machine": "", "months": {"Oct": {"found": "Moved to another division"}, "Nov": {"found": "door broken"}}}
        b = {"coach": "91001", "machine": "", "months": {"Oct": {"found": "2 fans"}, "Nov": {"found": "NIL"}}}
        c = cc.build(coaches(ubl=[row(1, "91001", "DUO 9901")]), inspections(SBC=[a], UBL=[b]), NM)["coaches"][0]
        self.assertEqual((c["history"]["Oct"]["found"], c["history"]["Nov"]["found"]), ("2 fans", "NIL"))
        self.assertEqual(c["otherHistory"][0]["found"], "door broken")
        self.assertFalse(c["deficient"])

    def test_unknown_coach_in_inspections_is_kept_and_counted(self):
        r = cc.build(coaches(ubl=[row(1, "91001", "DUO 9901")]), inspections(UBL=[{"coach": "97777", "machine": "Z", "months": {"Nov": {"found": "2 fans"}}}]), NM)
        self.assertEqual(r["inspectionOnly"][0]["coach"], "97777")
        self.assertEqual(sum(m["found"] for m in r["monthly"]), 1)

    def test_only_ticked_logins_get_the_part(self):
        parts = payload_parts.split_payload({"meta": {}, "campingCoaches": {"coaches": []}})
        self.assertEqual([p["tabs"] for p in parts if "campingCoaches" in p["payload"]], [["camping"]])


if __name__ == "__main__":
    unittest.main()
