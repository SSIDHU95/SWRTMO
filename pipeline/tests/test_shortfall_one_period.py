"""The shortfall sheet can send the tables of two periods together. Each machine
was then counted twice (lost days almost doubled on 30.12.2026)."""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "sources"))
import shortfall_reasons as S


def block(days, lost, column="Machine No.", names=("AAA 1", "AAA 2", "BBB 3", "BBB 4")):
    rows = [{"rowType": "machine", "group": n[:3], column: n, "Div": "X", "Total days": days, "Others": lost} for n in names]
    rows.insert(1, {"rowType": "machine", "group": "AAA", column: None, "Div": "Y", "Total days": 5, "Others": 1})
    rows.append({"rowType": "total", "group": "BBB", "label": "BBB Total", "Others": lost * 2})
    return rows


def lost(out):
    return sum(r["Others"] for t in out["machineWiseShortfall"].values() if t for r in t["rows"] if r["rowType"] == "machine")


class OnePeriod(unittest.TestCase):
    def run_(self, tamping, non=None):
        p = {"machineWiseShortfall": {"tamping": {"title": "T", "rows": tamping}, "nonTamping": {"title": "N", "rows": non} if non is not None else None}}
        before = copy.deepcopy(p)
        out = S.extract_shortfall_reasons(p)
        self.assertEqual(p, before)
        return out

    def test_one_period_is_unchanged(self):
        rows = block(257, 10)
        self.assertEqual(self.run_(rows)["machineWiseShortfall"]["tamping"]["rows"], rows)

    def test_new_then_old(self):
        self.assertEqual(lost(self.run_(block(267, 11) + block(257, 10, "Machine Type & No."))), 45)

    def test_old_then_new(self):
        self.assertEqual(lost(self.run_(block(257, 10) + block(267, 11))), 45)

    def test_second_period_in_the_other_table(self):
        out = self.run_(block(267, 11), block(257, 10))
        self.assertEqual(lost(out), 45)
        self.assertEqual(out["machineWiseShortfall"]["nonTamping"]["rows"], [])

    def test_real_second_table_is_kept(self):
        self.assertEqual(lost(self.run_(block(257, 10), block(257, 7, names=("CCC 1", "CCC 2")))), 41 + 15)

    def test_three_periods(self):
        self.assertEqual(lost(self.run_(block(267, 11) + block(257, 10) + block(240, 9))), 45)

    def test_single_repeated_name_is_left(self):
        rows = block(257, 10) + block(257, 3, names=("AAA 1",))
        self.assertEqual(self.run_(rows)["machineWiseShortfall"]["tamping"]["rows"], rows)

    def test_empty(self):
        for p in (None, {}, {"machineWiseShortfall": {"tamping": None, "nonTamping": None}}):
            S.extract_shortfall_reasons(p)


if __name__ == "__main__":
    unittest.main()
