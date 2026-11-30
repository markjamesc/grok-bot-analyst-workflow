"""rc5 (review recheck v04): ordinary numeric spelling is numeric.

rc4 treated "3.0" and "1.50" as text, so an expected cell "3.0" never matched the numeric SQL result 3.0 (a normal run
failed), and a fixture input column holding "1.50" was compared as text inside the query (in SQLite text sorts above every
number, so `amount > 1.6` held for "1.50"). rc5: trailing zeros are numeric spelling, and fixture input columns are typed
per column like a database column (numeric only when every non-empty cell is a plain decimal number; one identifier such as
"001" keeps the column as text). "001" is still not 1 and edge spaces are still kept.
Synthetic fixture CSVs in a temporary folder only. Tests marked rc4-fail fail on rc4 (6e0f647) and pass on rc5."""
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


class NumericSpelling(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc5num-")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def csv(self, rel, text):
        return F.wt(self.r, "fixtures/" + rel, text)

    def test_trailing_zero_expected_cell_matches_the_numeric_result(self):                  # rc4-fail
        self.assertEqual(CC._typed_str(3.0), CC._typed_str("3.0"))
        self.assertEqual(CC._typed_str(1.5), CC._typed_str("1.50"))

    def test_trailing_zero_amounts_are_numbers_inside_the_query(self):                      # rc4-fail
        header, rows = F.run_typed("SELECT id FROM t WHERE amount > 1.6 ORDER BY id",
                                         {"t": (["id", "amount"], [{"id": "a", "amount": "1.50"}, {"id": "b", "amount": "2"}])},
                                         num_decl=["t.amount"])                          # rc8: declared, not inferred
        self.assertEqual(rows, [["b"]])

    def test_sql_check_with_trailing_zero_expected_values_passes(self):                     # rc4-fail
        full = self.csv("amt_rows.csv", "id,amount\na,3.0\nb,0.50\n")
        empty = self.csv("amt_none.csv", "id,amount\na,0.50\n")
        exp_rows = self.csv("amt_exp_rows.csv", "id,amount\na,3.0\n")
        exp_none = self.csv("amt_exp_none.csv", "id,amount\n")
        nc = ["t.amount"]                                                                # rc8: declared, not inferred
        x = {"id": "C1", "kind": "check", "fixture_runs": [{"tables": {"t": full}, "expected": exp_rows, "numeric_columns": nc},
                                                          {"tables": {"t": empty}, "expected": exp_none, "numeric_columns": nc}]}
        self.assertIsNone(CC.sql_result_problem(self.r, F.typed(self.r, x), "SELECT id, amount FROM t WHERE amount > 1", "sql/c1.sql"))

    def test_identifier_column_stays_text_even_with_plain_numbers_in_it(self):
        header, rows = F.run_typed("SELECT id FROM t WHERE id = '1' OR id = '001' ORDER BY id",
                                         {"t": (["id"], [{"id": "001"}, {"id": "1"}])})
        self.assertEqual(rows, [["001"], ["1"]])
        self.assertNotEqual(CC._typed_str(1), CC._typed_str("001"))

    def test_edge_spaces_and_exponents_stay_text(self):
        for t in (" 3", "3 ", "1e3", "+3", "03.0"):
            self.assertEqual(SP.canon_value(t), ("t", t), t)


if __name__ == "__main__":
    unittest.main()
