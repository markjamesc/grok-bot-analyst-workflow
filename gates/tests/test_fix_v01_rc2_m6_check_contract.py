"""rc2 review M6: the check contract and decision fit verify what is done, not what is declared.

- overbroad stops come from the actual fixture reach (a stop's machine condition evaluated on the fixture inputs);
- producers really produce the check (SQL result columns from the engine on the names-only schema; every source gate
  covered);
- "not applicable" needs a valid reason (absent columns verified; lost/duplicated rows never n/a), and a named fixture
  must really hold the negative case;
- an interpretation-sensitive choice shows different actions on its fixture.
Synthetic projects only. Every test marked rc1-fail fails on rc1 (deedf82) and passes on rc2."""
from __future__ import annotations

import shutil
import unittest

from gates import readiness as RD
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, build_through_g4d, tmpdir

DESIGN = "artifacts/stage3_grok_design.json"
CONTRACT = "artifacts/stage3/check_contract.json"
PRODUCER = "Check contract: every producer exists"
OVERBROAD = "Check contract: no stop rule reaches a fixture expected to complete"
NEG = "Check contract: fixture-only negatives cover every required category"
FIX = "Decision fit: interpretation-sensitive choices name a fixture where the actions differ"


def _edit(r, rel, fn):
    d = F.rj(r, rel)
    fn(d)
    F.wj(r, rel, d)


def stop(**k):
    x = {"id": "STOP_dup_customer", "rule": "stop on a duplicated customer", "producer": {"path": "fixtures/F1_input.csv"},
         "columns": ["customer_id"], "consumer": "Stage 4 implementation", "stage": "4", "scope": "both",
         "failing_example": "two rows for one customer stop the run", "kind": "stop",
         "when": {"column": "customer_id", "op": "==", "value": "c1"}, "hits_fixtures": []}
    x.update(k)
    return x


@unittest.skipUnless(F.r_available(), "Rscript and the R repo (GATES_R_REPO) are needed to build an R-certified project")
class CheckContractBehaviour(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("rc2m6-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def check(self, r, name):
        hit = [c for c in RD.design_readiness_checks(r, "first_candidate")["checks"] if c["check"] == name]
        self.assertEqual(len(hit), 1, name)
        return hit[0]

    def test_positive_control(self):
        r = self.c.copy()
        for n in (PRODUCER, OVERBROAD, NEG, FIX):
            c = self.check(r, n)
            self.assertEqual(c["result"], "PASS", (n, c["detail"]))

    # ------------------------------------------------------------ overbroad stops: actual reach
    def test_stop_declaring_no_hits_but_reaching_a_completing_fixture_fails(self):          # rc1-fail
        r = self.c.copy()
        _edit(r, DESIGN, lambda d: d["fixtures"][0].update(expected_outcome="complete"))
        _edit(r, CONTRACT, lambda c: c["checks"].append(stop(hits_fixtures=[])))
        c = self.check(r, OVERBROAD)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("computed reach ['F1']", c["detail"])

    def test_stop_with_a_worked_answer_fixture_and_no_outcome_counts_as_completing(self):    # rc1-fail
        r = self.c.copy()            # F1 has a worked answer and no expected_outcome: it is expected to complete
        _edit(r, CONTRACT, lambda c: c["checks"].append(stop(hits_fixtures=["F1"])))
        c = self.check(r, OVERBROAD)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("expected to complete", c["detail"])

    def test_stop_without_a_machine_condition_fails(self):                                     # rc1-fail
        r = self.c.copy()
        _edit(r, CONTRACT, lambda c: c["checks"][-1].pop("when"))
        self.assertEqual(self.check(r, OVERBROAD)["result"], "FAIL")

    def test_stop_reaching_only_a_stop_fixture_passes(self):
        r = self.c.copy()
        _edit(r, DESIGN, lambda d: d["fixtures"][0].update(expected_outcome="stop"))
        _edit(r, CONTRACT, lambda c: c["checks"].append(stop(hits_fixtures=["F1"])))
        c = self.check(r, OVERBROAD)
        self.assertEqual(c["result"], "PASS", c["detail"])

    # ------------------------------------------------------------ producers really produce
    def test_producer_that_does_not_return_the_declared_column_fails(self):                    # rc1-fail
        r = self.c.copy()
        _edit(r, CONTRACT, lambda c: c["checks"][0].update(columns=["violations"]))
        c = self.check(r, PRODUCER)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("does not produce ['violations']", c["detail"])

    def test_source_gate_with_no_contract_check_fails(self):                                  # rc1-fail
        r = self.c.copy()
        _edit(r, CONTRACT, lambda c: c.update(checks=[x for x in c["checks"] if x["id"] != "C_counts"]))
        c = self.check(r, PRODUCER)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("counts", c["detail"])

    def test_non_sql_producer_must_name_its_columns(self):                                    # rc1-fail
        r = self.c.copy()
        _edit(r, CONTRACT, lambda c: c["checks"].append(stop(scope="snapshot", columns=["class_label"])))
        self.assertEqual(self.check(r, PRODUCER)["result"], "FAIL")

    # ------------------------------------------------------------ negatives and not-applicable
    def test_free_text_not_applicable_fails(self):                                            # rc1-fail
        r = self.c.copy()
        _edit(r, CONTRACT, lambda c: c["negatives"][0].update(not_applicable="does not apply"))
        c = self.check(r, NEG)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("null_empty_spaces_names", c["detail"])

    def test_not_applicable_naming_a_present_column_fails(self):                              # rc1-fail
        r = self.c.copy()
        _edit(r, CONTRACT, lambda c: c["negatives"][1].update(
            not_applicable={"reason": "no free text", "absent_columns": ["customer_id"]}))
        self.assertEqual(self.check(r, NEG)["result"], "FAIL")

    def test_lost_or_duplicated_rows_is_never_not_applicable(self):                           # rc1-fail
        r = self.c.copy()
        _edit(r, CONTRACT, lambda c: c["negatives"].__setitem__(2, {
            "category": "lost_or_duplicated_rows", "not_applicable": {"reason": "rows cannot be lost", "absent_columns": ["row_id"]}}))
        self.assertEqual(self.check(r, NEG)["result"], "FAIL")

    def test_named_fixture_must_hold_the_case(self):                                          # rc1-fail
        r = self.c.copy()
        F.wt(r, "fixtures/F2_input.csv", "id,customer_id,amount\n1,c1,10\n2,c2,5\n")
        F.wt(r, "fixtures/F2_expected.csv", "customer_id,total,n_orders,decision\nc1,10,1,hold\nc2,5,1,hold\n")
        _edit(r, DESIGN, lambda d: d["fixtures"].append({"id": "F2", "input": F.ref(r, "fixtures/F2_input.csv"),
                                                         "worked_answer": F.ref(r, "fixtures/F2_expected.csv"),
                                                         "keys": ["customer_id"]}))
        _edit(r, CONTRACT, lambda c: c["negatives"][2].update(fixture="F2"))      # no duplicated key in F2
        c = self.check(r, NEG)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("lost_or_duplicated_rows", c["detail"])

    # ------------------------------------------------------------ decision fit: interpretation outcomes
    def test_sensitive_choice_whose_readings_give_the_same_action_fails(self):                # rc1-fail
        r = self.c.copy()
        _edit(r, DESIGN, lambda d: d["design_choices"][1]["interpretations"][1].update(action="hold"))
        self.assertEqual(self.check(r, FIX)["result"], "FAIL")

    def test_sensitive_choice_whose_worked_answer_disagrees_fails(self):                      # rc1-fail
        r = self.c.copy()
        _edit(r, DESIGN, lambda d: d["design_choices"][1].update(fixture_row={"customer_id": "c1"}))
        c = self.check(r, FIX)
        self.assertEqual(c["result"], "FAIL")
        # rc3 review M6: actions are derived from each reading's rule, so on c1 the declared "hold" contradicts the rule
        self.assertIn("its rule gives 'expand'", c["detail"])


if __name__ == "__main__":
    unittest.main()
