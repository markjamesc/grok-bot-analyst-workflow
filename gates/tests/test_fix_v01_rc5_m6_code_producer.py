"""rc5 (review recheck v04, M6): a code producer (R or Python script) is verified by its result on synthetic fixtures.

rc3/rc4 checked a non-SQL producer only for naming its columns, so an honest R validation or stop script with a wrong
calculation passed the check contract. rc5: each code-producer check gives fixture_outputs [{tables, output, expected,
producer_sha256}]; the output the producer wrote on the fixture must equal the expected result exactly, carry the declared
columns and come from the current producer (a producer edited after its run is stale); runs must include rows and no rows
(or the aggregate pair); a stop's `when` must agree with the output. Data-file producers keep the column check.
Synthetic files in a temporary folder only. Tests marked rc4-fail fail on rc4 (6e0f647) and pass on rc5."""
# rc13 (review recheck v12): explicit types, no inference. Gate calls go through fixture_project.run_typed / typed, which
# write out in the test's contract the declarations this test left implicit (undeclared input columns were text and
# undeclared output columns were compared by value on rc4-rc12); the gate itself now refuses any missing declaration.
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

from gates import check_contract as CC
from gates.tests import fixture_project as F

PROD = "analysis/checks/flag_negative.R"
# rc11 (review recheck v10, M6): the gate runs the producer under file tracing, so the producer is a runnable script that
# reads its table from GATE_TABLE_<name> and writes GATE_OUTPUT; producer_sha256 is the traced hash of each run.
BODY = ("orders <- read.csv(Sys.getenv('GATE_TABLE_orders'))\n"
        "flags <- subset(orders, amount < 0)[, c('order_id', 'amount')]\n"
        "write.csv(flags, Sys.getenv('GATE_OUTPUT'), row.names = FALSE)\n")


class CodeProducer(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc5m6-")
        F.wt(self.r, PROD, BODY)
        self.sha = CC.producer_closure(self.r, PROD)[0]       # rc8: the hash over the producer's folder tree
        self.t_rows = F.wt(self.r, "fixtures/neg_in.csv", "order_id,amount\no1,-5\no2,10\n")
        self.t_none = F.wt(self.r, "fixtures/pos_in.csv", "order_id,amount\no1,5\n")
        self.e_rows = F.wt(self.r, "fixtures/neg_exp.csv", "order_id,amount\no1,-5\n")
        self.e_none = F.wt(self.r, "fixtures/pos_exp.csv", "order_id,amount\n")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def check(self, runs=None, **k):
        x = {"id": "C_neg", "rule": "flag negative amounts", "producer": {"path": PROD}, "columns": ["order_id", "amount"],
             "kind": "check"}
        if runs is not None:
            x["fixture_outputs"] = runs
        x.update(k)
        return CC._producer_problem(self.r, F.typed(self.r, x), None)[0]

    def run_(self, tab, out_text, exp, name, sha=None):
        out = F.wt(self.r, f"fixtures/outputs/{name}.csv", out_text)
        sha = sha or F.traced_sha(self.r, PROD, {"orders": tab})                          # rc11: traced per run
        return {"tables": {"orders": tab}, "output": out, "expected": exp, "producer_sha256": sha}

    def good(self):
        return [self.run_(self.t_rows, "order_id,amount\no1,-5\n", self.e_rows, "rows"),
                self.run_(self.t_none, "order_id,amount\n", self.e_none, "none")]

    def test_code_producer_with_matching_fixture_outputs_passes(self):
        self.assertIsNone(self.check(self.good()))

    def test_code_producer_naming_its_columns_without_outputs_fails(self):               # rc4-fail
        p = self.check()
        self.assertIsNotNone(p)
        self.assertIn("no fixture_outputs", p)

    def test_wrong_calculation_shows_as_a_mismatch(self):                                # rc4-fail
        # rc11: the producer really has the wrong calculation (the gate reruns it, so the recorded output is its output)
        F.wt(self.r, PROD, BODY.replace("amount < 0", "amount < 100"))
        runs = [self.run_(self.t_rows, "order_id,amount\no1,-5\no2,10\n", self.e_rows, "rows_wrong"),
                self.run_(self.t_none, "order_id,amount\n", self.e_none, "none")]
        p = self.check(runs)
        self.assertIsNotNone(p)
        self.assertIn("differs from the expected result", p)

    def test_output_from_an_older_producer_is_stale(self):                               # rc4-fail
        runs = self.good()
        F.wt(self.r, PROD, BODY.replace("amount < 0", "amount <= 0"))
        p = self.check(runs)
        self.assertIsNotNone(p)
        self.assertIn("stale", p)

    def test_only_runs_with_rows_fail(self):                                             # rc4-fail
        runs = [self.run_(self.t_rows, "order_id,amount\no1,-5\n", self.e_rows, "rows_a"),
                self.run_(self.t_rows, "order_id,amount\no1,-5\n", self.e_rows, "rows_b")]
        p = self.check(runs)
        self.assertIsNotNone(p)
        self.assertIn("one whose output has none", p)

    def test_stop_whose_when_disagrees_with_its_output_fails(self):                      # rc4-fail
        p = self.check(self.good(), kind="stop", when={"column": "amount", "op": ">", "value": 100})
        self.assertIsNotNone(p)
        self.assertIn("is not the producer's behaviour", p)

    def test_output_outside_fixtures_is_refused(self):                                   # rc4-fail
        runs = self.good()
        runs[0]["output"] = F.wt(self.r, "work/out.csv", "order_id,amount\no1,-5\n")
        p = self.check(runs)
        self.assertIsNotNone(p)
        self.assertIn("is not a fixture CSV", p)

    def test_data_file_producer_keeps_the_column_check(self):
        F.wt(self.r, "fixtures/lookup.csv", "order_id,amount\n")
        x = {"id": "C_lookup", "producer": {"path": "fixtures/lookup.csv"}, "columns": ["order_id"], "kind": "check"}
        self.assertIsNone(CC._producer_problem(self.r, F.typed(self.r, x), None)[0])


if __name__ == "__main__":
    unittest.main()
