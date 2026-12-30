"""Block plan of the coming days. Machines and sections are invented."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import payload_parts
from sources import block_planning as bp

FLEET = [{"machine": "BCM-990"}, {"machine": "UNI-9917"}, {"machine": "FRM-1777"}]


def day(d, plan="", done="", as_plan=""):
    return {"date": d, "plan": plan, "done": done, "asPlan": as_plan}


class Plan(unittest.TestCase):
    def test_matched_by_number_and_written_as_in_the_sheet(self):
        r = bp.build({"machines": [{"machine": "UNI - 9917", "section": "AB- CD\n(Sr.DEN.N)", "days": [day("26.12.2026", "XY Yd \n 02.00-04.00"), day("25.12.2026", "XY", "-", "yes")]}]}, FLEET)
        self.assertEqual(r["machines"], {"UNI-9917": {"section": "AB- CD (Sr.DEN.N)", "days": [{"d": "2026-12-25", "plan": "XY", "as": "YES"}, {"d": "2026-12-26", "plan": "XY Yd\n02.00-04.00"}]}})

    def test_unknown_machine_is_listed_not_guessed(self):
        r = bp.build({"machines": [{"machine": "BCM 990", "days": []}, {"machine": "BCM 12345", "days": []}]}, FLEET)
        self.assertEqual((list(r["machines"]), r["unmatched"]), (["BCM-990"], ["BCM 12345"]))

    def test_nothing_read(self):
        self.assertIsNone(bp.build({"machines": []}, FLEET))
        self.assertIsNone(bp.build(None, FLEET))

    def test_goes_to_the_logins_that_see_machine_drawers(self):
        parts = payload_parts.split_payload({"meta": {}, "blockPlan": {"machines": {}}})
        self.assertEqual([p["tabs"] for p in parts if "blockPlan" in p["payload"]], [payload_parts.OPS_TABS])


if __name__ == "__main__":
    unittest.main()
