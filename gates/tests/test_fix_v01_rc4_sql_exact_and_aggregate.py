"""rc4 (review recheck v03r2): SQL fixture verification compares exact values, and aggregate producers can pass.

Item 1: fixture inputs are loaded as the exact text (only an empty cell is NULL, only a canonical number is a number) and
results are compared exactly, so "001" never equals 1 and edge spaces are never trimmed (rc3 trimmed and converted both).
Item 4: an aggregate/count producer (aggregate: true) passes with a zero-count run and a non-empty run that differ; it no
longer needs an empty-result run (rc3 could never pass a COUNT producer). A stop is never an aggregate.
Synthetic fixture CSVs in a temporary folder only. Tests marked rc3-fail fail on rc3 (5cc198a) and pass on rc4."""
# rc13 (review recheck v12): explicit types, no inference. Gate calls go through fixture_project.run_typed / typed, which
# write out in the test's contract the declarations this test left implicit (undeclared input columns were text and
# undeclared output columns were compared by value on rc4-rc12); the gate itself now refuses any missing declaration.
from __future__ import annotations

import shutil
import tempfile
import unittest

from gates import check_contract as CC
from gates import sql_preflight as SP
from gates.tests import fixture_project as F


class _Root(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc4sql-")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def csv(self, rel, text):
        return F.wt(self.r, "fixtures/" + rel, text)

    def problem(self, sql, runs, **extra):
        x = dict({"id": "C1", "kind": "check", "fixture_runs": runs}, **extra)
        return CC.sql_result_problem(self.r, F.typed(self.r, x), sql, "sql/contract/c1.sql")


class ExactValues(_Root):
    def test_edge_spaces_reach_the_query_unchanged(self):                                   # rc3-fail
        header, rows = F.run_typed("SELECT name FROM c WHERE name <> TRIM(name)",
                                         {"c": (["name"], [{"name": " Alice "}, {"name": "Bob"}])})
        self.assertEqual(rows, [[" Alice "]])

    def test_leading_zero_identifier_stays_text_in_the_input(self):                         # rc3-fail
        header, rows = F.run_typed("SELECT id FROM c WHERE id = '001'", {"c": (["id"], [{"id": "001"}])})
        self.assertEqual(rows, [["001"]])

    def test_result_1_does_not_match_expected_001(self):                                    # rc3-fail
        rows_in = self.csv("in_rows.csv", "id\n001\n")
        empty_in = self.csv("in_empty.csv", "id\n")
        exp_rows = self.csv("exp_rows.csv", "id\n001\n")
        exp_none = self.csv("exp_none.csv", "id\n")
        # the query drops the leading zero: its result 1 is not the expected "001"
        sql = "SELECT CAST(id AS INTEGER) AS id FROM t"
        p = self.problem(sql, [{"tables": {"t": rows_in}, "expected": exp_rows}, {"tables": {"t": empty_in}, "expected": exp_none}])
        self.assertIsNotNone(p)
        # rc13 (review recheck v12, SQL): t.id is text ("001"), so CAST(id AS INTEGER) is refused before the result is compared
        self.assertIn("declared as text but used as a number", p)

    def test_trimmed_result_does_not_match_expected_edge_spaces(self):                      # rc3-fail
        rows_in = self.csv("n_rows.csv", "name\n Alice \n")
        empty_in = self.csv("n_empty.csv", "name\n")
        exp_rows = self.csv("n_exp_rows.csv", "name\n Alice \n")
        exp_none = self.csv("n_exp_none.csv", "name\n")
        p = self.problem("SELECT TRIM(name) AS name FROM t",
                         [{"tables": {"t": rows_in}, "expected": exp_rows}, {"tables": {"t": empty_in}, "expected": exp_none}])
        self.assertIsNotNone(p)

    def test_large_distinct_integers_do_not_collapse(self):                                 # rc3-fail
        self.assertNotEqual(CC._typed_str(12345678901234567), CC._typed_str("12345678901234568"))

    def test_exact_match_passes(self):
        rows_in = self.csv("e_rows.csv", "id,name\n001, Alice \n2,Bob\n")
        empty_in = self.csv("e_empty.csv", "id,name\n")
        exp_rows = self.csv("e_exp_rows.csv", "id,name\n001, Alice \n")
        exp_none = self.csv("e_exp_none.csv", "id,name\n")
        p = self.problem("SELECT id, name FROM t WHERE name <> TRIM(name)",
                         [{"tables": {"t": rows_in}, "expected": exp_rows}, {"tables": {"t": empty_in}, "expected": exp_none}])
        self.assertIsNone(p, p)

    def test_numbers_still_compare_by_value(self):
        self.assertEqual(CC._typed_str(3.0), CC._typed_str("3"))
        self.assertEqual(CC._typed_str(2.5), CC._typed_str("2.5"))

    def test_stop_condition_compares_text_exactly(self):                                    # rc3-fail
        self.assertFalse(CC._match("001", "==", 1))
        self.assertFalse(CC._match(" Alice ", "==", "Alice"))
        self.assertTrue(CC._match("-5", "<", 0))


class AggregateProducer(_Root):
    def runs(self, exp_zero="n\n0\n", exp_full="n\n2\n"):
        full = self.csv("orders_full.csv", "id,amount\n1,5\n2,7\n")
        zero = self.csv("orders_zero.csv", "id,amount\n")
        return [{"tables": {"orders": full}, "expected": self.csv("agg_full.csv", exp_full)},
                {"tables": {"orders": zero}, "expected": self.csv("agg_zero.csv", exp_zero)}]

    def test_declared_count_producer_with_zero_count_run_passes(self):                     # rc3-fail
        p = self.problem("SELECT COUNT(*) AS n FROM orders", self.runs(), aggregate=True)
        self.assertIsNone(p, p)

    def test_count_producer_not_declared_aggregate_still_fails(self):
        p = self.problem("SELECT COUNT(*) AS n FROM orders", self.runs())
        self.assertIn("aggregate: true", p)

    def test_aggregate_without_a_zero_count_run_fails(self):
        r = self.runs()[:1]
        p = self.problem("SELECT COUNT(*) AS n FROM orders", r, aggregate=True)
        self.assertIn("zero-count fixture run", p)

    def test_aggregate_that_reacts_to_nothing_fails(self):
        p = self.problem("SELECT 0 AS n FROM (SELECT 1)", self.runs(exp_full="n\n0\n"), aggregate=True)
        self.assertIn("reacts to nothing", p)

    def test_aggregate_wrong_result_fails(self):
        p = self.problem("SELECT COUNT(*) + 1 AS n FROM orders", self.runs(), aggregate=True)
        self.assertIn("differs from the expected result", p)

    def test_stop_cannot_be_aggregate(self):                                                # rc3-fail
        p = self.problem("SELECT COUNT(*) AS n FROM orders", self.runs(), aggregate=True, kind="stop",
                         when={"column": "amount", "op": "<", "value": 0})
        self.assertIsNotNone(p)
        self.assertIn("a stop cannot be an aggregate producer", p)


if __name__ == "__main__":
    unittest.main()
