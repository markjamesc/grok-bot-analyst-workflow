"""rc3 review NEW-1: rows that hold a hold value in the action columns can never yield an empty expected hold set.
Triggers must name a configured action column and a hold value; every held row must be accounted for by a hold's
trigger; triggered rows need a non-empty, exact exposure (the rc1 rule, restored).

Synthetic projects only; no case data. Tests marked rc2-fail fail on rc2 (f5c2108) and pass on rc3."""
from __future__ import annotations

import os
import shutil
import unittest

from gates.run import run_gate
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, tmpdir

EXPO = "Decision fit: Risk Reviewer exposes every triggered owner hold"
DECL = "Owner holds declared with source"
TWO = ("customer_id,total,n_orders,decision,hold_rule,final_action\n"
       "c1,15.5,2,expand,,expand\nc2,7,1,hold,owner_hold,owner_hold\nc3,10,1,hold,owner_review,owner_review\n")


def holds(trig1, trig2, values=("owner_hold", "owner_review", "owner_escalate")):
    return {"decision_output": {"output": "summary", "final_action_field": "final_action", "rule_action_fields": ["hold_rule"],
                                "hold_values": list(values)},
            "holds": [{"id": "OH1", "owner_source": "captures/stage2_chat/S2-M02.txt", "statement": "hold c2", "trigger": trig1},
                      {"id": "OH2", "owner_source": "captures/stage2_chat/S2-M02.txt", "statement": "review c3", "trigger": trig2}]}


def res(rec, name):
    hit = [c for c in rec["checks"] if c["check"] == name]
    assert len(hit) == 1, name
    return hit[0]


def build(tmp, oh, name):
    base = os.path.join(tmp, name)
    F.build_r_certified_project(base)
    F.add_stage2(base, os.path.join(tmp, "pin" + name))
    F.add_feasibility(base)
    F.add_stage3(base, design_extra={"owner_holds": oh})
    F.add_stage4_outputs(base, {"ra": TWO, "rb": TWO, "sql": TWO})
    for g in ("G1", "G2", "G2F", "G3S", "G3K", "G3", "G4a", "G4b"):
        F.before_gate(base, g)
        rec = run_gate(g, base)
        assert rec["result"] == "PASS", (name, g, [c["check"] for c in rec["checks"] if c["result"] != "PASS"])
    return base


@unittest.skipUnless(F.r_available(), "Rscript and the R repo (GATES_R_REPO) are needed to build an R-certified project")
class HoldExposureNonEmpty(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("rc3n1-")
        # triggers that are valid hold values but never occur in the outputs, while the rows hold owner_hold/owner_review
        cls.never = Copies(build(cls.tmp, holds({"field": "hold_rule", "value": "owner_escalate"},
                                                {"field": "final_action", "value": "owner_escalate"}), "never"))
        cls.good = Copies(build(cls.tmp, holds({"field": "hold_rule", "value": "owner_hold"},
                                               {"field": "hold_rule", "value": "owner_review"}), "good"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def g4c(self, r, exposed, rows):
        F.add_g4c_review(r, decision_fit={"holds_exposed": list(exposed), "triggered_rows": rows})
        return run_gate("G4c", r, record=False)

    def test_positive_control_exact_exposure(self):
        rec = self.g4c(self.good.copy(), ("OH1", "OH2"), 2)
        self.assertEqual(res(rec, EXPO)["result"], "PASS", res(rec, EXPO)["detail"])

    def test_empty_exposure_with_held_rows_and_unmatched_triggers_fails(self):          # rc2-fail
        rec = self.g4c(self.never.copy(), (), 2)
        self.assertEqual(res(rec, EXPO)["result"], "FAIL")
        self.assertIn("no hold is exposed", res(rec, EXPO)["detail"])

    def test_held_rows_no_trigger_accounts_for_fail(self):                               # rc2-fail
        rec = self.g4c(self.never.copy(), (), 2)
        self.assertIn("no hold trigger accounts for", res(rec, EXPO)["detail"])

    def test_empty_exposure_with_matched_triggers_fails(self):
        rec = self.g4c(self.good.copy(), (), 2)
        self.assertEqual(res(rec, EXPO)["result"], "FAIL")

    def test_trigger_on_an_unconfigured_column_is_not_a_valid_declaration(self):          # rc2-fail
        r = self.good.copy()
        d = F.rj(r, "artifacts/stage3_grok_design.json")
        d["owner_holds"]["holds"][0]["trigger"] = {"field": "customer_id", "value": "c2"}
        F.wj(r, "artifacts/stage3_grok_design.json", d)
        rec = run_gate("G3", r, record=False)
        self.assertEqual(res(rec, DECL)["result"], "FAIL")

    def test_trigger_value_not_a_hold_value_is_not_a_valid_declaration(self):             # rc2-fail
        r = self.good.copy()
        d = F.rj(r, "artifacts/stage3_grok_design.json")
        d["owner_holds"]["holds"][1]["trigger"] = {"field": "hold_rule", "value": "something_else"}
        F.wj(r, "artifacts/stage3_grok_design.json", d)
        rec = run_gate("G3", r, record=False)
        self.assertEqual(res(rec, DECL)["result"], "FAIL")


if __name__ == "__main__":
    unittest.main()
