"""rc3 review M6: SQL producers are verified by result, stop reach has no scope bypass, interpretation actions are derived.

- a SQL producer runs on synthetic fixture tables in memory (fixtures/*.csv only; never the snapshot) and must return the
  expected rows, with a run that returns rows and one that returns none; a stop's `when` must agree with its query;
- the stop reach is computed whatever the declared scope (scope "snapshot" no longer skips it);
- each interpretation carries a machine rule; its action is derived from the worked-answer row, not declared.
Synthetic projects only. Every test marked rc2-fail fails on rc2 (f5c2108) and passes on rc3."""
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
FIX = "Decision fit: interpretation-sensitive choices name a fixture where the actions differ"


def _edit(r, rel, fn):
    d = F.rj(r, rel)
    fn(d)
    F.wj(r, rel, d)


def _keys(c):
    return [x for x in c["checks"] if x["id"] == "C_keys"][0]


def _stop(c):
    return [x for x in c["checks"] if x["id"] == "STOP_negative_amount"][0]


@unittest.skipUnless(F.r_available(), "Rscript and the R repo (GATES_R_REPO) are needed to build an R-certified project")
class ResultVerified(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("rc3m6-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def check(self, r, name):
        hit = [c for c in RD.design_readiness_checks(r, "first_candidate")["checks"] if c["check"] == name]
        self.assertEqual(len(hit), 1, name)
        return hit[0]

    def _fail(self, r, name, needle):
        c = self.check(r, name)
        self.assertEqual(c["result"], "FAIL", c["detail"])
        self.assertIn(needle, c["detail"])

    def test_positive_control(self):
        r = self.c.copy()
        for n in (PRODUCER, OVERBROAD, FIX):
            self.assertEqual(self.check(r, n)["result"], "PASS", n)

    # ------------------------------------------------------------ SQL producers verified by result
    def test_sql_producer_with_right_columns_but_wrong_result_fails(self):                 # rc2-fail
        r = self.c.copy()
        bad = F.wt(r, "sql/contract/keys_never.sql", "SELECT id, COUNT(*) AS n FROM orders GROUP BY id HAVING COUNT(*) > 5\n")
        _edit(r, CONTRACT, lambda c: c["checks"].append(dict(_keys(c), id="C_keys_never", producer={"path": bad["path"]})))
        self._fail(r, PRODUCER, "differs from the expected result")

    def test_sql_producer_without_fixture_runs_fails(self):                                 # rc2-fail
        r = self.c.copy()
        _edit(r, CONTRACT, lambda c: _keys(c).pop("fixture_runs"))
        self._fail(r, PRODUCER, "no fixture_runs")

    def test_fixture_run_on_a_data_table_is_refused(self):                                  # rc2-fail
        r = self.c.copy()
        _edit(r, CONTRACT, lambda c: _keys(c)["fixture_runs"][0]["tables"].update(orders=F.ref(r, "data/orders.csv")))
        self._fail(r, PRODUCER, "is not a fixture CSV under fixtures/")

    def test_only_empty_runs_fail(self):                                                    # rc2-fail
        r = self.c.copy()
        _edit(r, CONTRACT, lambda c: _keys(c).update(fixture_runs=_keys(c)["fixture_runs"][:1]))
        self._fail(r, PRODUCER, "one where it returns none")

    def test_stop_when_that_disagrees_with_its_query_fails(self):                           # rc2-fail
        r = self.c.copy()
        _edit(r, CONTRACT, lambda c: _stop(c).update(when={"column": "amount", "op": "<", "value": -5}))
        self._fail(r, PRODUCER, "when is not the producer's behaviour")

    # ------------------------------------------------------------ no scope bypass of the fixture reach
    def test_snapshot_scope_does_not_skip_the_reach(self):                                  # rc2-fail
        r = self.c.copy()
        _edit(r, DESIGN, lambda d: d["fixtures"][0].update(expected_outcome="complete"))
        _edit(r, CONTRACT, lambda c: _stop(c).update(when={"column": "amount", "op": ">", "value": 0}, scope="snapshot"))
        self._fail(r, OVERBROAD, "computed reach ['F1']")

    # ------------------------------------------------------------ derived interpretation actions
    def test_interpretation_without_a_rule_fails(self):                                     # rc2-fail
        r = self.c.copy()
        _edit(r, DESIGN, lambda d: d["design_choices"][1]["interpretations"][1].pop("rule"))
        self._fail(r, FIX, "the action is derived, not declared")

    def test_declared_actions_that_the_rules_do_not_give_fail(self):                        # rc2-fail
        r = self.c.copy()
        # both rules give "hold" on c3; the declared actions still claim the readings differ
        _edit(r, DESIGN, lambda d: d["design_choices"][1]["interpretations"][1]["rule"].update(op=">", value=10))
        self._fail(r, FIX, "its rule gives 'hold'")

    def test_undeclared_actions_are_derived_and_same_action_fails(self):                    # rc2-fail
        r = self.c.copy()

        def fn(d):
            for i in d["design_choices"][1]["interpretations"]:
                i.pop("action")
            d["design_choices"][1]["interpretations"][1]["rule"].update(op=">", value=10)
        _edit(r, DESIGN, fn)
        self._fail(r, FIX, "derive the same action")

    def test_chosen_reading_the_worked_answer_does_not_hold_fails(self):                    # rc2-fail
        r = self.c.copy()

        def fn(d):
            its = d["design_choices"][1]["interpretations"]
            its[0]["chosen"], its[1]["chosen"] = False, True
            for i in its:
                i.pop("action")
        _edit(r, DESIGN, fn)
        self._fail(r, FIX, "does not hold the chosen reading's derived action")


if __name__ == "__main__":
    unittest.main()
