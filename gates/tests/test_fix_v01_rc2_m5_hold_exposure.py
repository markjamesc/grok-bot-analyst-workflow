"""rc2 review M5: hold exposure is exact. Every triggered owner hold must be exposed (a subset no longer passes), the
triggered hold-id set is computed for every implementation, and a configured action column missing from an output FAILs.
The suppressed-hold test now tests the hold on its own: the owner holds are part of the design BEFORE the Stage 3 lock
(nothing locked is edited afterwards), so the only failing check is the suppressed hold.

Synthetic projects only; no case data. Tests marked rc1-fail fail on rc1 (deedf82) and pass on rc2."""
from __future__ import annotations

import os
import shutil
import unittest

from gates import handoff as H
from gates import readiness as RD
from gates import techlock as TL
from gates.run import run_gate
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, tmpdir

DESIGN = "artifacts/stage3_grok_design.json"
SUPP = "Decision fit: no owner hold suppressed in the reconciled outputs"
EXPO = "Decision fit: Risk Reviewer exposes every triggered owner hold"
DECL = "Owner holds declared with source"
HOLDS = {"decision_output": {"output": "summary", "final_action_field": "final_action", "rule_action_fields": ["hold_rule"],
                             "hold_values": ["owner_hold", "owner_review"]},
         "holds": [{"id": "OH1", "owner_source": "captures/stage2_chat/S2-M02.txt", "statement": "hold c2 until the owner reviews it",
                    "trigger": {"field": "hold_rule", "value": "owner_hold"}},
                   {"id": "OH2", "owner_source": "captures/stage2_chat/S2-M02.txt", "statement": "the owner reviews c3 first",
                    "trigger": {"field": "hold_rule", "value": "owner_review"}}]}
TWO = ("customer_id,total,n_orders,decision,hold_rule,final_action\n"
       "c1,15.5,2,expand,,expand\nc2,7,1,hold,owner_hold,owner_hold\nc3,10,1,hold,owner_review,owner_review\n")
ONE = ("customer_id,total,n_orders,decision,hold_rule,final_action\n"
       "c1,15.5,2,expand,,expand\nc2,7,1,hold,owner_hold,owner_hold\nc3,10,1,hold,,hold\n")
SUPPRESSED = ONE.replace("c2,7,1,hold,owner_hold,owner_hold", "c2,7,1,hold,owner_hold,hold")
NO_FINAL = "customer_id,total,n_orders,decision,hold_rule\nc1,15.5,2,expand,\nc2,7,1,hold,\nc3,10,1,hold,\n"


def res(rec, name):
    hit = [c for c in rec["checks"] if c["check"] == name]
    assert len(hit) == 1, name
    return hit[0]


def not_pass(rec):
    return sorted(c["check"] for c in rec["checks"] if c["result"] != "PASS")


def outputs(r, body):
    F.add_stage4_outputs(r, {"ra": body, "rb": body, "sql": body})


def build_with_holds(tmp, body, exposed, triggered):
    """G1..G4d with the owner holds declared in the design before the Stage 3 lock."""
    base = os.path.join(tmp, "hold")
    F.build_r_certified_project(base)
    F.add_stage2(base, os.path.join(tmp, "pinh"))
    F.add_feasibility(base)
    F.add_stage3(base, design_extra={"owner_holds": HOLDS})
    outputs(base, body)
    for g in ("G1", "G2", "G2F", "G3S", "G3K", "G3", "G4a", "G4b", "G4c", "G4d"):
        if g == "G4c":
            F.add_g4c_review(base, decision_fit={"holds_exposed": list(exposed), "triggered_rows": triggered})
        F.before_gate(base, g)
        rec = run_gate(g, base)
        assert rec["result"] == "PASS", (g, not_pass(rec))
    return base


@unittest.skipUnless(F.r_available(), "Rscript and the R repo (GATES_R_REPO) are needed to build an R-certified project")
class HoldExposure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("rc2m5-")
        cls.c = Copies(build_with_holds(cls.tmp, TWO, ("OH1", "OH2"), 2))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def g4c(self, r):
        return run_gate("G4c", r, record=False)

    def restage(self, r, body, exposed, triggered):
        """New Stage 4 outputs (not locked by Stage 3); G4a/G4b re-run so their records are current."""
        outputs(r, body)
        for g in ("G4a", "G4b"):
            rec = run_gate(g, r)
            self.assertEqual(rec["result"], "PASS", (g, not_pass(rec)))
        F.add_g4c_review(r, decision_fit={"holds_exposed": list(exposed), "triggered_rows": triggered})

    def test_positive_control_two_holds_both_exposed(self):
        r = self.c.copy()
        rec = self.g4c(r)
        self.assertEqual(not_pass(rec), [], [res(rec, n)["detail"] for n in not_pass(rec)])

    def test_two_triggered_holds_only_one_exposed_fails(self):          # rc1-fail
        r = self.c.copy()
        F.add_g4c_review(r, decision_fit={"holds_exposed": ["OH1"], "triggered_rows": 2})
        rec = self.g4c(r)
        self.assertEqual(not_pass(rec), [EXPO])
        self.assertIn("OH2", res(rec, EXPO)["detail"])

    def test_exposing_a_hold_that_did_not_trigger_fails(self):         # rc1-fail
        r = self.c.copy()
        self.restage(r, ONE, ("OH1", "OH2"), 1)
        rec = self.g4c(r)
        self.assertEqual(not_pass(rec), [EXPO])

    def test_missing_final_action_column_fails(self):                    # rc1-fail
        r = self.c.copy()
        self.restage(r, NO_FINAL, (), 0)
        rec = self.g4c(r)
        self.assertEqual(res(rec, SUPP)["result"], "FAIL")
        self.assertIn("final_action", res(rec, SUPP)["detail"])
        self.assertEqual(res(rec, EXPO)["result"], "FAIL")

    def test_suppressed_hold_on_its_own_blocks_the_stage4_lock(self):
        r = self.c.copy()
        self.restage(r, SUPPRESSED, ("OH1",), 1)
        rec = self.g4c(r)
        self.assertEqual(not_pass(rec), [SUPP], "the suppressed hold is the only failing check (no stale-record noise)")
        self.assertIn("3 row(s)", res(rec, SUPP)["detail"])
        self.assertNotIn("c2", res(rec, SUPP)["detail"], "counts only, no values")
        rd = RD.design_readiness_checks(r, "prelock", "4")
        # G4c/G4d records predate the new outputs (downstream of this change, expected); nothing upstream is stale
        self.assertEqual([n for n in not_pass(rd) if n not in ("G4c PASS and current", "G4d PASS and current")], [SUPP], not_pass(rd))
        if os.path.exists(os.path.join(r, TL.RECEIPT["4"])):
            TL.supersede(r, "4", "test")
        with self.assertRaises(TL.Refused) as cm:
            TL.lock(r, "4", expect=H.ledger_prefix(H.ledger_path(r)))
        self.assertIn("no owner hold suppressed", str(cm.exception))
        self.assertFalse(os.path.exists(os.path.join(r, TL.RECEIPT["4"])))

    def test_two_holds_without_triggers_is_not_a_valid_declaration(self):  # rc1-fail
        r = self.c.copy()
        d = F.rj(r, DESIGN)
        for h in d["owner_holds"]["holds"]:
            h.pop("trigger")
        F.wj(r, DESIGN, d)
        rec = run_gate("G3", r, record=False)
        self.assertEqual(res(rec, DECL)["result"], "FAIL")


if __name__ == "__main__":
    unittest.main()
