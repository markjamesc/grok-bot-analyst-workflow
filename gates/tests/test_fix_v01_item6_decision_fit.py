"""FIX_PLAN_v01 item 6: decision-fit check. Stage 3: every consequential design choice links to the locked framing or a
captured owner ruling, with a fixture where interpretations differ (readiness). Stage 4: the reconciled decision applies
the same rule and exposes any triggered owner hold (G4c); a suppressed hold blocks the Stage 4 technical lock.

Synthetic projects only (fixture_project); no case data."""
from __future__ import annotations

import os
import shutil
import unittest

from gates import handoff as H
from gates import readiness as RD
from gates import techlock as TL
from gates.run import run_gate
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, build_through_g4d, tmpdir

DESIGN = "artifacts/stage3_grok_design.json"
LINK = "Decision fit: every design choice links to the locked framing or a captured owner ruling"
FIX = "Decision fit: interpretation-sensitive choices name a fixture where the actions differ"
DECL = "Decision fit: design choices declared"
SUPP = "Decision fit: no owner hold suppressed in the reconciled outputs"
RULE = "Decision fit: Risk Reviewer confirms the reconciled decision applies the locked rule"
EXPO = "Decision fit: Risk Reviewer exposes every triggered owner hold"
HOLDS = {"decision_output": {"output": "summary", "final_action_field": "final_action", "rule_action_fields": ["hold_rule"],
                             "hold_values": ["owner_hold"]},
         "holds": [{"id": "OH1", "owner_source": "captures/stage2_chat/S2-M02.txt", "statement": "hold c2 until the owner reviews it"}]}
KEPT = "customer_id,total,n_orders,decision,hold_rule,final_action\nc1,15.5,2,expand,,expand\nc2,7,1,hold,owner_hold,owner_hold\nc3,10,1,hold,,hold\n"
SUPPRESSED = KEPT.replace("c2,7,1,hold,owner_hold,owner_hold", "c2,7,1,hold,owner_hold,hold")


def _edit(r, rel, fn):
    d = F.rj(r, rel)
    fn(d)
    F.wj(r, rel, d)


def res(rec, name):
    hit = [c for c in rec["checks"] if c["check"] == name]
    assert len(hit) == 1, name
    return hit[0]


class DecisionFit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("fix6-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def s3(self, r, name):
        return res(RD.design_readiness_checks(r, "first_candidate"), name)["result"]

    # -------------------------------------------------------------- Stage 3
    def test_positive_control_stage3(self):
        r = self.c.copy()
        for n in (DECL, LINK, FIX):
            self.assertEqual(self.s3(r, n), "PASS", n)

    def test_choice_with_no_link_fails_readiness(self):
        r = self.c.copy()
        _edit(r, DESIGN, lambda d: d["design_choices"].append(
            {"id": "DC9", "choice": "pool customers across regions", "basis": {"kind": "framing", "quote": "regions are pooled"},
             "interpretation_sensitive": False}))
        rec = RD.design_readiness_checks(r, "first_candidate")
        self.assertEqual(res(rec, LINK)["result"], "FAIL")
        self.assertIn("DC9", res(rec, LINK)["detail"])
        self.assertEqual(rec["result"], "FAIL")

    def test_choice_without_basis_fails(self):
        r = self.c.copy()
        _edit(r, DESIGN, lambda d: d["design_choices"][0].pop("basis"))
        self.assertEqual(self.s3(r, LINK), "FAIL")

    def test_owner_ruling_link_passes_and_non_owner_capture_fails(self):
        r = self.c.copy()
        cap = F.ref(r, "captures/stage2_chat/S2-M02.txt")
        _edit(r, DESIGN, lambda d: d["design_choices"].append(
            {"id": "DC3", "choice": "lock the framing as approved", "basis": {"kind": "owner_ruling", "capture": cap,
                                                                             "quote": "lock the framing"}, "interpretation_sensitive": False}))
        self.assertEqual(self.s3(r, LINK), "PASS")
        st = F.ref(r, "captures/stage2_chat/S2-M01.txt")      # the Stakeholder's words, not the owner's
        _edit(r, DESIGN, lambda d: d["design_choices"][-1]["basis"].update(capture=st, quote="one question"))
        self.assertEqual(self.s3(r, LINK), "FAIL")

    def test_sensitive_choice_without_fixture_fails(self):
        r = self.c.copy()
        _edit(r, DESIGN, lambda d: d["design_choices"][1].pop("fixture"))
        self.assertEqual(self.s3(r, FIX), "FAIL")

    def test_missing_design_choices_fails(self):
        r = self.c.copy()
        _edit(r, DESIGN, lambda d: d.pop("design_choices"))
        self.assertEqual(self.s3(r, DECL), "FAIL")

    # -------------------------------------------------------------- Stage 4 (P5 core)
    def hold_project(self, body, exposed=("OH1",), triggered=1):
        r = self.c.copy()
        _edit(r, DESIGN, lambda d: d.update(owner_holds=HOLDS))
        F.add_stage4_outputs(r, {"ra": body, "rb": body, "sql": body})
        F.add_g4c_review(r, decision_fit={"holds_exposed": list(exposed), "triggered_rows": triggered})
        return r

    def test_positive_control_stage4(self):
        r = self.c.copy()
        rec = run_gate("G4c", r, record=False)
        for n in (SUPP, RULE, EXPO):
            self.assertEqual(res(rec, n)["result"], "PASS", n)
        r = self.hold_project(KEPT)
        rec = run_gate("G4c", r, record=False)
        for n in (SUPP, RULE, EXPO):
            self.assertEqual(res(rec, n)["result"], "PASS", (n, res(rec, n)["detail"]))

    def test_suppressed_hold_caught_and_blocks_technical_lock(self):
        r = self.hold_project(SUPPRESSED)
        rec = run_gate("G4c", r, record=False)
        self.assertEqual(res(rec, SUPP)["result"], "FAIL")
        self.assertIn("3 row(s)", res(rec, SUPP)["detail"])   # one row in each of the three implementations
        self.assertNotIn("c2", res(rec, SUPP)["detail"], "counts only, no values")
        rd = RD.design_readiness_checks(r, "prelock", "4")
        self.assertEqual(res(rd, SUPP)["result"], "FAIL")
        TL.supersede(r, "4", "test")
        with self.assertRaises(TL.Refused) as cm:
            TL.lock(r, "4", expect=H.ledger_prefix(H.ledger_path(r)))
        self.assertIn("no owner hold suppressed", str(cm.exception))
        self.assertFalse(os.path.exists(os.path.join(r, TL.RECEIPT["4"])))

    def test_review_not_exposing_triggered_hold_fails(self):
        r = self.hold_project(KEPT, exposed=(), triggered=0)
        self.assertEqual(res(run_gate("G4c", r, record=False), EXPO)["result"], "FAIL")

    def test_review_without_decision_fit_or_wrong_rule_fails(self):
        r = self.c.copy()
        F.add_g4c_review(r, decision_fit={"rule_ids": ["TH9"]})
        self.assertEqual(res(run_gate("G4c", r, record=False), RULE)["result"], "FAIL")
        F.add_g4c_review(r, decision_fit={"same_rule": False})
        self.assertEqual(res(run_gate("G4c", r, record=False), RULE)["result"], "FAIL")


if __name__ == "__main__":
    unittest.main()
