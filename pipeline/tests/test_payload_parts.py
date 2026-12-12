"""Tests for payload_parts.py and push_to_supabase.push_parts (audit
finding F04, 5-Dec-2026): each login should receive only the data for the
tabs ticked for it, instead of the whole payload. Synthetic data only; no
network."""
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import payload_parts as pp
import push_to_supabase as pts


def payload():
    return {
        "meta": {"asOf": "05-Dec-2026"},
        "progress": {"machines": [{"machine": "DUO-3324"}]},
        "shortfall": {"catCounts": {}},
        "exceptions": {"latest": []},
        "fleet": {"ageBuckets": [1], "iohPohSchedule": {"x": 1}, "doubleShift": {"staff": ["A"]}},
        "actionPlan53": {"points": [1]},
        "infra": {"summary": {}},
        "tendersContracts": {"contacts": [{"phone": "9"}]},
        "indentPosition": {"stages": []},
        "unitCost": {"years": []},
        "rawSources": {"cumulativeFailure": [1], "dailyPositions": [2], "monthlyMachine": [3],
                       "shortfallReasonsRaw": [4]},
        "networkMap": {"stations": {}},
        "infraMap": {"mapStations": []},
        "assistant": {"machines": {}},
        "sheetChecks": {"asOf": "13-Dec-2026", "progress": ["x"], "shortfall": []},
    }


def by_name(parts):
    return {p["part"]: p for p in parts}


class TestSplit(unittest.TestCase):
    def setUp(self):
        self.parts = by_name(pp.split_payload(payload()))

    def test_every_current_block_has_a_home(self):
        """No real payload block should fall into the admins-only bucket."""
        self.assertNotIn("unassigned", self.parts)

    def test_merging_parts_gives_back_the_original(self):
        self.assertEqual(pp.merge_parts(pp.split_payload(payload())), payload())

    def test_sheet_checks_admins_only(self):
        """Package B: the sheet check list goes in its own part that no tab
        grants, so only admins (who receive every part) get it."""
        self.assertEqual(self.parts["sheetchecks"]["tabs"], [])
        self.assertIn("sheetChecks", self.parts["sheetchecks"]["payload"])
        self.assertFalse(any("sheetChecks" in p["payload"] for n, p in self.parts.items() if n != "sheetchecks"))

    def test_staff_names_only_in_double_shift_part(self):
        """Double-shift staff names were reaching every login (F04)."""
        self.assertNotIn("doubleShift", self.parts["ops"]["payload"]["fleet"])
        self.assertEqual(self.parts["doubleshift"]["tabs"], ["doubleshift"])
        self.assertIn("doubleShift", self.parts["doubleshift"]["payload"]["fleet"])

    def test_contractor_phones_only_for_tenders_tab(self):
        self.assertEqual(self.parts["tenders"]["tabs"], ["tenders"])
        for name, p in self.parts.items():
            if name != "tenders":
                self.assertNotIn("tendersContracts", p["payload"])

    def test_raw_sources_split(self):
        self.assertEqual(self.parts["raw_shortfall"]["payload"], {"rawSources": {"shortfallReasonsRaw": [4]}})
        self.assertEqual(sorted(self.parts["raw_other"]["payload"]["rawSources"]),
                         ["cumulativeFailure", "dailyPositions", "monthlyMachine"])
        self.assertEqual(self.parts["raw_other"]["tabs"], ["livesources"])

    def test_assistant_needs_its_own_switch(self):
        self.assertEqual(self.parts["assistant"]["needs"], "assistant")

    def test_core_goes_to_everyone(self):
        """meta plus the small shortfall block: the Sr.DEN banner on the
        Infrastructure tab reads it, so an Infra-only login needs it too."""
        self.assertEqual(self.parts["core"]["tabs"], ["*"])
        self.assertEqual(sorted(self.parts["core"]["payload"]), ["meta", "shortfall"])

    def test_unknown_block_is_admins_only(self):
        p = payload()
        p["somethingNew"] = {"secret": 1}
        parts = by_name(pp.split_payload(p))
        self.assertEqual(parts["unassigned"]["tabs"], [])
        self.assertIn("somethingNew", parts["unassigned"]["payload"])

    def test_missing_blocks_leave_no_empty_parts(self):
        parts = by_name(pp.split_payload({"meta": {"asOf": "x"}}))
        self.assertEqual(list(parts), ["core"])


class TestPushParts(unittest.TestCase):
    def test_one_upsert_then_delete_stale(self):
        calls = []

        def fake_urlopen(req, timeout=None):
            calls.append((req.get_method(), req.full_url, req.data))
            m = MagicMock()
            m.__enter__.return_value = m
            m.status = 201 if req.get_method() == "POST" else 204
            return m

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(payload(), f)
            path = f.name
        try:
            with patch.dict(os.environ, {"SUPABASE_URL": "https://x.supabase.co",
                                         "SUPABASE_SERVICE_ROLE_KEY": "svc"}):
                with patch.object(pts.urllib.request, "urlopen", side_effect=fake_urlopen):
                    names = pts.push_parts(path)
        finally:
            os.unlink(path)
        self.assertEqual(len(calls), 2)
        method, url, data = calls[0]
        self.assertEqual(method, "POST")
        self.assertIn("/rest/v1/dashboard_parts?on_conflict=part", url)
        rows = json.loads(data)
        self.assertEqual([r["part"] for r in rows], names)
        self.assertTrue(all(set(r) == {"part", "tabs", "needs", "payload", "updated_at"} for r in rows))
        method, url, _ = calls[1]
        self.assertEqual(method, "DELETE")
        self.assertIn("part=not.in.(" + ",".join(names) + ")", url)


if __name__ == "__main__":
    unittest.main()
