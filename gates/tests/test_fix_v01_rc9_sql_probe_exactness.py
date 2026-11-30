"""rc9 (review recheck v08, SQL): the numeric probe keeps exact text where the role declares it, and no longer changes a
quoted literal's text.

v08 found two refusals of correct queries on rc8: (1) text ids "1" and "1.0" joined exactly (only "001" matches) were
refused, because the probe read both as the number 1, and `text_columns` could not exempt them; (2) a quoted literal used
as text, LENGTH(code) = LENGTH('1.50'), was refused because the probe rewrote '1.50' to 1.5. rc9: `text_columns` exempts a
column where one number is spelled two ways in the run (exact text, TEXT affinity, in both runs); on any other column it
has no effect, so a quantity declared as text is still probed. Only quoted literals SQLite writes back exactly ('5', '1.5')
are rewritten; a query with another quoted number ('1.50') that names an undeclared plain-number column gets a second
probe and is refused if that probe differs. A declared numeric column has NUMERIC affinity in both runs (amount = '5'
matches). Synthetic tables only. Tests marked rc8-fail fail on rc8 (c46fd7f) and pass on rc9."""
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


def T(header, rows):
    return (header, [dict(zip(header, r)) for r in rows])


JOIN = "SELECT a.id FROM a JOIN b ON a.id = b.id"


class V08Reproductions(unittest.TestCase):
    def test_v08_reproduction_text_ids_one_and_one_point_zero_join_exactly(self):        # rc8-fail
        t = {"a": T(["id"], [["1"], ["001"]]), "b": T(["id"], [["1.0"], ["001"]])}
        self.assertEqual(F.run_typed(JOIN, t, (), ["a.id", "b.id"]), (["id"], [["001"]]))

    def test_undeclared_two_spellings_are_refused_with_the_text_columns_hint(self):     # rc8-fail (hint)
        t = {"a": T(["id"], [["1"], ["2"]]), "b": T(["id"], [["1.0"], ["2"]])}
        header, prob = SP.run_on_fixture(JOIN, t)                    # rc13 (review recheck v12, SQL): undeclared: refused
        self.assertIsNone(header)
        self.assertIn("text_columns", prob)
        # rc13 (review recheck v12, SQL): no value test: declared text, "1" and "1.0" are different identifiers
        self.assertEqual(F.run_typed(JOIN, t, (), ["a.id", "b.id"]), (["id"], [["2"]]))
        t = {"a": T(["id"], [["1"], ["2"], ["A7"]]), "b": T(["id"], [["1.0"], ["2"], ["B7"]])}
        self.assertEqual(F.run_typed(JOIN, t, (), ["a.id", "b.id"]), (["id"], [["2"]]))

    def test_v08_reproduction_quoted_literal_used_as_text_is_not_refused(self):          # rc8-fail
        t = {"c": T(["code"], [["ABCD"], ["XY"]])}
        self.assertEqual(F.run_typed("SELECT code FROM c WHERE LENGTH(code) = LENGTH('1.50')", t),
                         (["code"], [["ABCD"]]))


class StillFailClosed(unittest.TestCase):
    O = {"o": T(["id", "amount"], [["1", "5"], ["2", "20"]])}

    def test_quantity_declared_as_text_numeric_use_refused_text_use_is_a_known_limit(self):
        self.assertIsNone(F.run_typed("SELECT id FROM o WHERE amount > 10", self.O, (), ["o.amount"])[0])
        # rc13 (review recheck v12, SQL): MAX and text-to-text ranges are text operations; a quantity declared text is a
        # documented mis-declaration (v12 A2)
        for q in ("SELECT MAX(amount) AS m FROM o", "SELECT id FROM o WHERE amount BETWEEN '5' AND '20'"):
            self.assertIsNotNone(F.run_typed(q, self.O, (), ["o.amount"])[0], q)

    def test_odd_quoted_number_on_an_undeclared_column_is_refused(self):                # rc8-fail (hint)
        # rc13 (review recheck v12, SQL): undeclared columns are refused (missing declaration)
        header, prob = SP.run_on_fixture("SELECT id FROM o WHERE amount BETWEEN '1.50' AND '20'", self.O)
        self.assertIsNone(header)
        self.assertIn("o.amount", prob)
        t = {"o": T(["id", "amount"], [["1", "1.5"], ["2", "20"]])}
        header, prob = SP.run_on_fixture("SELECT id FROM o WHERE amount >= '1.50' AND amount < '3'", t)
        self.assertIsNone(header)
        self.assertIn("o.amount", prob)

    def test_text_codes_compared_with_a_quoted_number_keep_rc8_behaviour(self):
        t = {"c": T(["code"], [["1.50"], ["2.00"]])}
        self.assertEqual(F.run_typed("SELECT code FROM c WHERE code = '1.50'", t), (["code"], [["1.50"]]))

    # rc14 (review recheck v13, cosmetic): test_second_probe_reads_odd_quoted_numbers_as_numbers removed with the probe
    # helper _numeric_literals (the numeric probe was removed in rc13; explicit types, no inference)

    def test_declared_numeric_column_compares_quoted_numbers_as_numbers(self):           # rc8-fail
        # rc17 (review recheck v16, SQL F1): quoted numbers against a number column are refused by the same-type rule;
        # the numbers written as numbers compare numerically
        for q, want in (("SELECT id FROM o WHERE amount = '5'", [["1"]]),
                        ("SELECT id FROM o WHERE amount BETWEEN '5' AND '20'", [["1"], ["2"]]),
                        ("SELECT id FROM o WHERE amount BETWEEN '1.50' AND '20'", [["1"], ["2"]])):
            self.assertIn("text is compared", F.run_typed(q, self.O, ["o.amount"])[1], q)
            self.assertEqual(F.run_typed(q.replace("'", ""), self.O, ["o.amount"]), (["id"], want), q)

    def test_text_stays_exact(self):                                                    # rc8-fail (text_columns)
        t = {"a": T(["id"], [["001"], ["1"]]), "b": T(["id", "name"], [["1", "x"]])}
        self.assertEqual(F.run_typed("SELECT a.id, b.name FROM a JOIN b ON a.id = b.id", t)[1], [["1", "x"]])
        self.assertEqual(F.run_typed("SELECT id FROM a WHERE id = '001'", t)[1], [["001"]])
        t2 = {"a": T(["id"], [["1"], ["001"]]), "b": T(["id"], [["1.0"], ["001"]])}
        # rc16 (review recheck v15, SQL N1): a declared text id compared with the number 1 is refused (not provably text); '1' stays exact text
        self.assertIn("a.id declared as text", F.run_typed("SELECT a.id FROM a WHERE a.id = 1", t2, (), ["a.id", "b.id"])[1])
        self.assertEqual(F.run_typed("SELECT a.id FROM a WHERE a.id = '1'", t2, (), ["a.id", "b.id"])[1], [["1"]])

    def test_unknown_text_column_is_refused(self):                                       # rc8-fail
        self.assertIn("text_columns", F.run_typed("SELECT id FROM o", self.O, (), ["o.nope"])[1] or "")
        self.assertIn("both numeric and text",
                      F.run_typed("SELECT id FROM o", self.O, ["o.amount"], ["o.amount"])[1] or "")


class ContractRun(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc9sql-")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def test_check_contract_run_with_text_columns_passes(self):                          # rc8-fail
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        a1, b1 = w("a1.csv", "id\n1\n001\n"), w("b1.csv", "id\n1.0\n001\n")
        a2, b2 = w("a2.csv", "id\n1\nA7\n"), w("b2.csv", "id\n1.0\nB7\n")    # rc12 (review recheck v11, SQL): own non-numeric code per column
        e1, e2 = w("e1.csv", "id\n001\n"), w("e2.csv", "id\n")
        tc = ["a.id", "b.id"]
        x = {"id": "C1", "kind": "check", "fixture_runs": [
            {"tables": {"a": a1, "b": b1}, "expected": e1, "text_columns": tc},
            {"tables": {"a": a2, "b": b2}, "expected": e2, "text_columns": tc}]}
        self.assertIsNone(CC.sql_result_problem(self.r, F.typed(self.r, x), JOIN, "sql/c1.sql"))


if __name__ == "__main__":
    unittest.main()
