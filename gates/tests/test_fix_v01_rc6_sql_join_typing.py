"""rc6 (review recheck v05): fixture columns are typed consistently across tables, so identifier joins keep matching.

rc5 typed each table's column on its own: an id column holding "001" and "1" became text in one table while a table
holding only "1" made it a number, and SQLite never matches text "1" with integer 1, so a correct join lost rows (a
normal run failed). rc6 types a column NAME across every fixture table of the run (one "001" keeps the name text
everywhere); a run may declare `text_columns` for ids joined under different names. Exact values stay strict: "001" is not
1 and edge spaces are kept. Tests marked rc5-fail fail on rc5 (5ad97c3) and pass on rc6."""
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


class JoinTyping(unittest.TestCase):
    def test_join_on_the_same_id_name_across_tables_keeps_matching(self):                 # rc5-fail
        header, rows = F.run_typed(
            "SELECT a.id, b.name FROM a JOIN b ON a.id = b.id ORDER BY a.id",
            {"a": (["id"], [{"id": "001"}, {"id": "1"}]), "b": (["id", "name"], [{"id": "1", "name": "x"}])})
        self.assertEqual(rows, [["1", "x"]])

    def test_join_under_different_names_with_declared_text_columns(self):                 # rc5-fail
        header, rows = F.run_typed(
            "SELECT a.cust FROM a JOIN b ON a.cust = b.customer_id",
            {"a": (["cust"], [{"cust": "001"}, {"cust": "1"}]), "b": (["customer_id"], [{"customer_id": "1"}, {"customer_id": "C2"}])},
            text_columns=["cust", "customer_id"])                # rc12 (review recheck v11, SQL): each text column holds a non-numeric code
        self.assertEqual(rows, [["1"]])

    def test_numbers_stay_numbers_when_no_table_has_text_under_the_name(self):
        header, rows = F.run_typed(
            "SELECT a.k FROM a JOIN b ON a.k = b.k WHERE a.amount > 1.6",
            {"a": (["k", "amount"], [{"k": "1", "amount": "1.50"}, {"k": "2", "amount": "2"}]), "b": (["k"], [{"k": "2"}])},
            num_decl=["a.amount"])                                                        # rc8: declared, not inferred
        self.assertEqual(rows, [["2"]])

    def test_exact_values_stay_strict(self):
        header, rows = F.run_typed("SELECT id FROM a WHERE id = '001'", {"a": (["id"], [{"id": "001"}, {"id": "1"}])})
        self.assertEqual(rows, [["001"]])
        self.assertNotEqual(CC._typed_str("001"), CC._typed_str(1))
        self.assertNotEqual(CC._typed_str(" 1"), CC._typed_str("1"))


class ContractRunTextColumns(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc6join-")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def test_sql_check_joining_text_ids_passes(self):                                     # rc5-fail
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        a1, b1 = w("a1.csv", "id\n001\n1\n"), w("b1.csv", "id,name\n1,x\n")
        a2, b2 = w("a2.csv", "id\n001\n"), w("b2.csv", "id,name\n1,x\n")
        e1, e2 = w("e1.csv", "id,name\n1,x\n"), w("e2.csv", "id,name\n")
        x = {"id": "C1", "kind": "check", "fixture_runs": [{"tables": {"a": a1, "b": b1}, "expected": e1},
                                                          {"tables": {"a": a2, "b": b2}, "expected": e2}]}
        self.assertIsNone(CC.sql_result_problem(self.r, F.typed(self.r, x), "SELECT a.id, b.name FROM a JOIN b ON a.id = b.id", "sql/c1.sql"))


if __name__ == "__main__":
    unittest.main()
