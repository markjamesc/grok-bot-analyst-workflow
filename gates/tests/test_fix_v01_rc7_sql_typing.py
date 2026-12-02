"""rc7 (review recheck v06): an unrelated text column that shares a name never changes a numeric column of another table.

rc6 typed a column NAME across all tables, so `labels.value` holding descriptive text turned `orders.value` amounts into
text and `orders.value < 10` stopped matching (a correct query failed its expected result). rc7: each table's column is
typed on its own; only an identifier-like (mixed: plain numbers next to other text such as "001") column pools its name
as text across tables, so joins on ids keep matching. `text_columns` and `numeric_columns` accept `table.column`.
Exact values stay strict. Synthetic tables only. Tests marked rc6-fail fail on rc6 (417bf77) and pass on rc7."""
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

ORDERS = (["id", "value"], [{"id": "1", "value": "5"}, {"id": "2", "value": "50"}])
LABELS = (["id", "value"], [{"id": "1", "value": "red"}, {"id": "2", "value": "blue"}])
Q = "SELECT o.id FROM orders o JOIN labels l ON o.id = l.id WHERE o.value < 10"


class Typing(unittest.TestCase):
    def test_descriptive_text_column_does_not_change_numeric_amounts(self):              # rc6-fail
        # rc8: no inference; an undeclared amount compared as a number is refused, the declared one works
        header, prob = F.run_typed(Q, {"orders": ORDERS, "labels": LABELS})
        self.assertIsNone(header)
        self.assertIn("orders.value", prob)
        header, rows = F.run_typed(Q, {"orders": ORDERS, "labels": LABELS}, num_decl=["orders.value"])
        self.assertEqual(rows, [["1"]])

    def test_numeric_columns_declaration_keeps_amounts_numeric(self):                    # rc6-fail
        labels = (["id", "value"], [{"id": "1", "value": "red"}, {"id": "2", "value": "5"}])     # mixed: pools `value`
        header, prob = F.run_typed(Q, {"orders": ORDERS, "labels": labels})
        self.assertIsNone(header)                                                        # rc8: refused, not typed as text
        header, rows = F.run_typed(Q, {"orders": ORDERS, "labels": labels}, num_decl=["orders.value"])
        self.assertEqual(rows, [["1"]])

    def test_declared_numeric_column_with_text_is_a_problem(self):                       # rc6-fail
        header, prob = F.run_typed(Q, {"orders": ORDERS, "labels": LABELS}, num_decl=["labels.value"])
        self.assertIsNone(header)
        self.assertIn("declared numeric column labels.value", prob)

    def test_table_qualified_text_columns(self):                                         # rc6-fail
        header, rows = SP.run_on_fixture(                                         # rc13 (review recheck v12, SQL): b.customer_id undeclared: refused
            "SELECT a.cust FROM a JOIN b ON a.cust = b.customer_id",
            {"a": (["cust"], [{"cust": "7"}, {"cust": "1"}, {"cust": "C9"}]), "b": (["customer_id"], [{"customer_id": "001"}, {"customer_id": "1"}])},
            text_columns=["a.cust"])
        # rc11 (review recheck v10, SQL): a declared text column joins with other text; the undeclared side holds plain
        # numbers, so it is refused until both sides are declared text
        self.assertIsNone(header)                       # rc12 (review recheck v11, SQL): a.cust holds a non-numeric code ("C9")
        self.assertIn("b.customer_id", rows)
        header, rows = F.run_typed(
            "SELECT a.cust FROM a JOIN b ON a.cust = b.customer_id",
            {"a": (["cust"], [{"cust": "7"}, {"cust": "1"}, {"cust": "C9"}]), "b": (["customer_id"], [{"customer_id": "001"}, {"customer_id": "1"}])},
            text_columns=["a.cust", "b.customer_id"])
        self.assertEqual(rows, [["1"]])

    def test_identifier_join_still_matches_and_001_stays_distinct(self):
        header, rows = F.run_typed(
            "SELECT a.id, b.name FROM a JOIN b ON a.id = b.id ORDER BY a.id",
            {"a": (["id"], [{"id": "001"}, {"id": "1"}]), "b": (["id", "name"], [{"id": "1", "name": "x"}])})
        self.assertEqual(rows, [["1", "x"]])


class ContractHint(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc7sql-")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def check(self, labels_csv, **run_extra):
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        o1, l1 = w("o1.csv", "id,value\n1,5\n2,50\n"), w("l1.csv", labels_csv)
        o2 = w("o2.csv", "id,value\n2,50\n")
        e1, e2 = w("e1.csv", "id\n1\n"), w("e2.csv", "id\n")
        runs = [dict({"tables": {"orders": o1, "labels": l1}, "expected": e1}, **run_extra),
                dict({"tables": {"orders": o2, "labels": l1}, "expected": e2}, **run_extra)]
        x = {"id": "C1", "kind": "check", "fixture_runs": runs}
        return CC.sql_result_problem(self.r, F.typed(self.r, x), Q, "sql/c1.sql")

    def test_sql_check_with_descriptive_labels_passes(self):                             # rc6-fail
        self.assertIsNone(self.check("id,value\n1,red\n2,blue\n", numeric_columns=["orders.value"]))   # rc8: declared
        self.assertIn("orders.value", self.check("id,value\n1,red\n2,blue\n") or "")                   # rc8: refused

    def test_mismatch_from_pooled_typing_names_the_column(self):                         # rc6-fail
        p = self.check("id,value\n1,red\n2,5\n")
        self.assertIn("orders.value", p or "")
        self.assertIn("numeric_columns", p or "")
        self.assertIsNone(self.check("id,value\n1,red\n2,5\n", numeric_columns=["orders.value"]))


if __name__ == "__main__":
    unittest.main()
