"""rc8 (review recheck v07, SQL): no type inference; every fixture column is text unless declared numeric.

rc7 still pooled a column name as text across tables when some table held it as a mixed column, so a mixed descriptive
`labels.value` turned numeric `orders.value` into text, and a wrong extra condition `o.value > 10` held for 5 (SQLite
sorts text above numbers): with a second fixture supplying the empty result, a wrong query matched both expected results.
rc8: every fixture column is text unless the run declares it in `numeric_columns` as "table.column" (a bare name is
refused). Text is compared exactly ("001" is not "1", no trim). A query whose result on the fixture changes when the
undeclared plain-number cells are read as numbers (a numeric comparison, range, MIN/MAX or numeric literal on them) is
refused, so an undeclared numeric read can never pass silently. Synthetic tables only. Tests marked rc7-fail fail on rc7
(9fe3873) and pass on rc8."""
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

WRONG = "SELECT o.id FROM orders o WHERE o.id = 1 AND o.value > 10"     # intended: order 1; `o.value > 10` is a mistake
RIGHT = "SELECT o.id FROM orders o WHERE o.id = 1"


class V07Reproduction(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc8sql-")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def check(self, sql, **run_extra):
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        o1, o2 = w("o1.csv", "id,value\n1,5\n2,20\n"), w("o2.csv", "id,value\n2,20\n")
        lab = w("labels.csv", "id,value\n1,7\n2,red\n")             # mixed descriptive column under the same name
        e1, e2 = w("e1.csv", "id\n1\n"), w("e2.csv", "id\n")
        runs = [dict({"tables": {"orders": o1, "labels": lab}, "expected": e1}, **run_extra),
                dict({"tables": {"orders": o2, "labels": lab}, "expected": e2}, **run_extra)]
        return CC.sql_result_problem(self.r, F.typed(self.r, {"id": "C1", "kind": "check", "fixture_runs": runs}), sql, "sql/c1.sql")

    def test_v07_reproduction_wrong_predicate_does_not_pass(self):                       # rc7-fail
        self.assertIsNotNone(self.check(WRONG))

    def test_wrong_predicate_with_ids_declared_is_refused_naming_the_amount(self):       # rc7-fail
        p = self.check(WRONG, numeric_columns=["orders.id"])
        self.assertIsNotNone(p)
        self.assertIn("orders.value", p)
        self.assertIn("numeric_columns", p)

    def test_wrong_predicate_with_amount_declared_shows_as_a_mismatch(self):
        p = self.check(WRONG, numeric_columns=["orders.id", "orders.value"])
        self.assertIn("differs from the expected result", p or "")

    def test_right_query_with_declared_types_passes(self):
        self.assertIsNone(self.check(RIGHT, numeric_columns=["orders.id", "orders.value"]))


class DeclaredTypes(unittest.TestCase):
    T = {"t": (["id", "amount"], [{"id": "a", "amount": "1.50"}, {"id": "b", "amount": "2"}])}

    def test_undeclared_numeric_comparison_is_refused(self):                             # rc7-fail
        header, prob = F.run_typed("SELECT id FROM t WHERE amount > 1.6", self.T)
        self.assertIsNone(header)
        self.assertIn("t.amount", prob)
        header, rows = F.run_typed("SELECT id FROM t WHERE amount > 1.6", self.T, num_decl=["t.amount"])
        self.assertEqual(rows, [["b"]])

    def test_undeclared_max_and_wrapped_comparison_are_refused(self):                    # rc7-fail
        tabs = {"t": (["id", "amount"], [{"id": "a", "amount": "5"}, {"id": "b", "amount": "20"}])}
        for q in ("SELECT MAX(amount) AS m FROM t", "SELECT id FROM t WHERE COALESCE(amount, 0) > 10",
                  "SELECT id FROM t WHERE amount BETWEEN 1 AND 9", "SELECT id FROM t WHERE amount IN (5)"):
            self.assertIsNone(SP.run_on_fixture(q, tabs)[0], q)                     # rc13 (review recheck v12, SQL): undeclared: refused
            self.assertIsNotNone(F.run_typed(q, tabs, num_decl=["t.amount"])[0], q)

    def test_bare_or_unknown_declarations_are_refused(self):                             # rc7-fail
        self.assertIn("table.column", F.run_typed("SELECT id FROM t", self.T, num_decl=["amount"])[1])
        self.assertIn("not a column", F.run_typed("SELECT id FROM t", self.T, num_decl=["t.nope"])[1])
        self.assertIn("not a plain number", F.run_typed("SELECT id FROM t", self.T, num_decl=["t.id"])[1])

    def test_numeric_probe_rewrites_only_plain_number_literals(self):                    # rc7-fail
        self.assertEqual(SP._numeric_literals("SELECT 'a''5' AS x, '5' AS y, \"7\" FROM t -- '9'\nWHERE c = '001'"),
                         "SELECT 'a''5' AS x, 5 AS y, \"7\" FROM t -- '9'\nWHERE c = '001'")

    def test_text_reads_are_not_refused_and_stay_exact(self):                           # rc7-fail (code = '5' typed numeric)
        tabs = {"a": (["id"], [{"id": "001"}, {"id": "1"}]), "b": (["id", "name"], [{"id": "1", "name": "x"}]),
                "c": (["code", "amount"], [{"code": "5", "amount": "3"}, {"code": "7", "amount": "4"}])}
        self.assertEqual(F.run_typed("SELECT a.id, b.name FROM a JOIN b ON a.id = b.id", tabs)[1], [["1", "x"]])
        self.assertEqual(F.run_typed("SELECT id FROM a WHERE id = '001'", tabs)[1], [["001"]])
        self.assertEqual(F.run_typed("SELECT code FROM c WHERE code = '5'", tabs)[1], [["5"]])
        # rc13 (review recheck v12, SQL): c.amount is a quantity: declared numeric
        self.assertEqual(F.run_typed("SELECT SUM(amount) AS s FROM c", tabs, ["c.amount"])[1], [[7]])
        self.assertEqual(F.run_typed("SELECT code FROM c WHERE CAST(amount AS INTEGER) > 3", tabs, ["c.amount"])[1], [["7"]])


if __name__ == "__main__":
    unittest.main()
