"""rc10 (review recheck v09, SQL): text_columns acts strictly per declared column, names match without regard to case,
and a text function on an undeclared plain-number column is refused until the column is declared.

v09 found on rc9: (1) collision detection pooled every undeclared column, so a quantity listed in text_columns was exempt
when an unrelated column held "5.0" (amount > 10 then compared text); (2) the round-trip forgiveness check matched column
names case-sensitively, so AMOUNT >= '1.50' was forgiven where amount >= '1.50' was refused; (3) LENGTH(code) =
LENGTH('1.50') was refused whenever an undeclared numeric-looking id was named, with no declaration that could fix it.
rc10: the text_columns exemption counts only collisions among declared text columns; declared names and the names a query
uses are matched without regard to case (SQLite semantics); a declared text column does not block the forgiveness of a
quoted number used as text, and forgiveness applies only when every such literal is an argument of a text function; a
text function (LENGTH, SUBSTR, ...) on an undeclared plain-number column is refused with a message to declare it in
text_columns or numeric_columns; a declared text column mentioned only inside text functions is exact text. Synthetic
tables only. Tests marked rc9-fail fail on rc9 (06c1492) and pass on rc10."""
# rc13 (review recheck v12): explicit types, no inference. Gate calls go through fixture_project.run_typed / typed, which
# write out in the test's contract the declarations this test left implicit (undeclared input columns were text and
# undeclared output columns were compared by value on rc4-rc12); the gate itself now refuses any missing declaration.
from __future__ import annotations

import unittest

from gates import sql_preflight as SP
from gates.tests import fixture_project as F


def T(header, rows):
    return (header, [dict(zip(header, r)) for r in rows])


JOIN = "SELECT a.id FROM a JOIN b ON a.id = b.id"


class PerColumn(unittest.TestCase):
    def test_v09_reproduction_unrelated_spelling_does_not_exempt_a_declared_quantity(self):   # rc9-fail
        t = {"o": T(["id", "amount", "batch"], [["a", "5", "5.0"], ["b", "20", "x"]])}
        header, prob = F.run_typed("SELECT id FROM o WHERE amount > 10", t, (), ["o.amount"])
        self.assertIsNone(header)
        self.assertIn("o.amount", prob)

    def test_exact_join_of_two_declared_spellings_still_works(self):
        t = {"a": T(["id"], [["1"], ["001"]]), "b": T(["id"], [["1.0"], ["001"]])}
        self.assertEqual(F.run_typed(JOIN, t, (), ["a.id", "b.id"]), (["id"], [["001"]]))
        self.assertEqual(F.run_typed(JOIN, t, (), ["id"]), (["id"], [["001"]]))

    def test_one_declared_side_alone_is_not_exempt(self):                               # control (rc9 also refuses)
        t = {"a": T(["id"], [["1"], ["2"]]), "b": T(["id"], [["1.0"], ["2"]])}
        self.assertIsNone(SP.run_on_fixture(JOIN, t, (), ["a.id"])[0])          # rc13 (review recheck v12, SQL): b.id undeclared: refused


class CaseInsensitive(unittest.TestCase):
    def test_v09_reproduction_upper_case_name_is_not_forgiven(self):                    # rc9-fail
        t = {"o": T(["id", "amount"], [["1", "1.5"]])}
        for q in ("SELECT COUNT(*) AS n FROM o WHERE AMOUNT >= '1.50'", "SELECT COUNT(*) AS n FROM o WHERE Amount >= '1.50'"):
            header, prob = SP.run_on_fixture(q, t)                                 # rc13 (review recheck v12, SQL): undeclared: refused
            self.assertIsNone(header, q)
            self.assertIn("o.amount", prob)

    def test_declarations_match_without_regard_to_case(self):                           # rc9-fail
        t = {"o": T(["id", "amount"], [["x", "5"], ["y", "20"]])}
        self.assertEqual(F.run_typed("SELECT id FROM o WHERE amount > 10", t, ["O.AMOUNT"]), (["id"], [["y"]]))
        j = {"a": T(["id"], [["1"], ["001"]]), "b": T(["id"], [["1.0"], ["001"]])}
        self.assertEqual(F.run_typed(JOIN, j, (), ["A.ID", "b.Id"]), (["id"], [["001"]]))


class TextFunctions(unittest.TestCase):
    def test_v09_reproduction_projected_text_id_is_fixed_by_declaring_it(self):         # rc9-fail
        t = {"c": T(["id", "code"], [["1", "ABCD"], ["001", "XY"]])}
        q = "SELECT id FROM c WHERE LENGTH(code)=LENGTH('1.50')"
        # rc11 (review recheck v10, SQL): supersedes rc10: a literal inside a text function meets no undeclared column, so
        # the probe leaves it as written and the query passes without a declaration (and with one)
        self.assertEqual(F.run_typed(q, t), (["id"], [["1"]]))
        self.assertEqual(F.run_typed(q, t, (), ["c.id"]), (["id"], [["1"]]))

    def test_text_function_on_undeclared_number_column_is_refused(self):                # rc9-fail
        t = {"o": T(["id", "amount"], [["a", "1.5"], ["b", "20"]])}          # text and number readings agree here
        for q in ("SELECT id FROM o WHERE LENGTH(amount) > 3", "SELECT SUBSTR(Amount, 1, 1) AS s FROM o",
                  "SELECT id FROM o WHERE upper(o.amount) LIKE '2%'"):
            header, prob = SP.run_on_fixture(q, t)                                 # rc13 (review recheck v12, SQL): undeclared: refused
            self.assertIsNone(header, q)
            self.assertIn("o.amount", prob)
            self.assertIn("text_columns", prob)

    def test_declared_text_column_used_only_in_text_functions_is_exact_text(self):      # rc9-fail
        t = {"o": T(["id", "amount"], [["a", "1.50"], ["b", "20"]])}
        q = "SELECT id FROM o WHERE LENGTH(amount) > 3"
        # rc13 (review recheck v12, SQL): no value test: declared text, "1.50" is exact text (LENGTH 4)
        self.assertEqual(F.run_typed(q, t, (), ["o.amount"]), (["id"], [["a"]]))
        self.assertEqual(F.run_typed(q, t, ["o.amount"]), (["id"], []))                 # numeric: stored as 1.5
        t = {"o": T(["id", "amount"], [["a", "1.50"], ["b", "20"], ["c", "AB"]])}
        self.assertEqual(F.run_typed(q, t, (), ["o.amount"]), (["id"], [["a"]]))
        self.assertIsNone(F.run_typed(q + " AND amount > 10", t, (), ["o.amount"])[0])  # compared too: probed

    def test_declared_text_quantity_compared_with_trailing_zero_literal_is_a_known_limit(self):
        t = {"o": T(["id", "amount"], [["x", "1.5"]])}
        # rc13 (review recheck v12, SQL): text against text is text ordering ("1.5" < "1.50"); a quantity declared text is a
        # documented mis-declaration (v12 A2); declared numeric, the comparison is numeric
        self.assertEqual(F.run_typed("SELECT COUNT(*) AS n FROM o WHERE amount >= '1.50'", t, (), ["o.amount"]), (["n"], [[0]]))
        # rc17 (review recheck v16, SQL F1): declared numeric, the quoted literal is text against a number and is refused
        # by the same-type rule; the number written as a number compares numerically
        self.assertIn("text is compared", F.run_typed("SELECT COUNT(*) AS n FROM o WHERE amount >= '1.50'", t, ["o.amount"])[1])
        self.assertEqual(F.run_typed("SELECT COUNT(*) AS n FROM o WHERE amount >= 1.50", t, ["o.amount"]), (["n"], [[1]]))

    def test_text_functions_in_strings_comments_or_on_text_columns_do_not_refuse(self):
        t = {"o": T(["id", "name"], [["a", "Ann"], ["b", "Bo"]])}
        self.assertEqual(F.run_typed("SELECT id FROM o WHERE LENGTH(name) > 2", t), (["id"], [["a"]]))
        t = {"o": T(["code", "amount"], [["a", "5"], ["b", "20"]])}
        self.assertEqual(F.run_typed("SELECT code, 'length(amount)' AS s FROM o -- substr(amount)\nWHERE code = 'a'", t),
                         (["code", "s"], [["a", "length(amount)"]]))


if __name__ == "__main__":
    unittest.main()
