"""rc11 (review recheck v10, SQL): declarations, not value guessing.

v10 found on rc10: (A4) a text_columns declaration took effect through a spelling collision pooled across declared
columns ("5.0" in another declared column), so a quantity wrongly declared text was read as text in a comparison, and
printf('%d', amount > 10) on it gave wrong flags; (A5) a declared text column used in the output and in a text function
(SELECT code ... LENGTH(code) > 3) was still refused; (A6) a pure literal expression ('USD ' || '1.50') was refused (it
passed on rc9). rc11: a declared text column is exact text by its own declaration, per column, never pooled; it may be
used only as text (output, = / IN / IS / joins with other text, LIKE/GLOB, ||, text functions); an ordering comparison,
BETWEEN, arithmetic, a numeric aggregate or function, CAST to a number or a numeric printf/format on it is refused with
'declared as text but used as a number; declare it numeric'. In the numeric probe a quoted number is rewritten only where
it is compared or combined with an undeclared column. Synthetic tables in memory only. Tests marked rc10-fail fail on rc10
(2a12d2a) and pass on rc11; unmarked tests are controls."""
from __future__ import annotations

import unittest

from gates import sql_preflight as SP

MSG = "declared as text but used as a number; declare it numeric"


def T(header, rows):
    return (header, [dict(zip(header, r)) for r in rows])


def ORD():
    return {"o": T(["id", "amount", "batch", "code"], [["a", "5", "5.0", "007"], ["b", "20", "x", "1.50"], ["c", "5.0", "y", "AB"]])}


class TextUse(unittest.TestCase):
    def refused(self, q, decl, tables=None, msg=MSG):
        header, prob = SP.run_on_fixture(q, tables or ORD(), (), decl)
        self.assertIsNone(header, q)
        self.assertIn(msg, prob)
        return prob

    def test_v10_a4_reproduction_pooled_collision_does_not_make_a_quantity_text(self):   # rc10-fail
        # rc12 (review recheck v11, SQL): refused at the root: o.amount's own values look numeric, so it cannot be declared text
        prob = self.refused("SELECT id FROM o WHERE amount > 10", ["o.amount", "o.batch"],
                            {"o": T(["id", "amount", "batch"], [["a", "5", "5.0"], ["b", "20", "x"]])},
                            msg="values look numeric; declare it numeric")
        self.assertIn("o.amount", prob)

    def test_v10_a4_reproduction_numeric_printf_flag(self):                              # rc10-fail
        self.refused("SELECT id, printf('%d', amount > 10) AS f FROM o", ["o.amount", "o.batch"],
                     {"o": T(["id", "amount", "batch"], [["a", "5", "5.0"], ["b", "20", "x"]])},
                     msg="values look numeric; declare it numeric")             # rc12 (review recheck v11, SQL): declaration value check

    def test_ordering_and_between_are_refused(self):                                     # rc10-fail
        for q in ("SELECT id FROM o WHERE amount >= 10", "SELECT id FROM o WHERE amount < '6'",
                  "SELECT id FROM o WHERE amount BETWEEN 1 AND 9", "SELECT id FROM o WHERE 3 NOT BETWEEN amount AND 9",
                  "SELECT id FROM o WHERE o.amount NOT BETWEEN 1 AND 9"):
            self.refused(q, ["o.amount"])
        # rc12 (review recheck v11, SQL): LIMIT cannot name a column (the engine refuses it too); the type check refuses it as unresolved
        self.refused("SELECT id FROM o ORDER BY id LIMIT (amount > 1)", ["o.amount"], msg="cannot be resolved")

    def test_arithmetic_aggregates_cast_and_numeric_format_are_refused(self):            # rc10-fail
        for q in ("SELECT amount * 2 AS d FROM o", "SELECT -amount AS d FROM o", "SELECT SUM(amount) AS s FROM o",
                  "SELECT AVG(amount) AS s FROM o",
                  "SELECT TOTAL(amount) AS s FROM o",                 # rc12 (review recheck v11, SQL): MIN/MAX on text are allowed (lexical) "SELECT CAST(amount AS REAL) AS s FROM o",
                  "SELECT CAST(amount AS INTEGER) AS s FROM o", "SELECT printf('%.2f', amount) AS s FROM o",
                  "SELECT format('%d items', amount) AS s FROM o", "SELECT round(amount, 1) AS s FROM o",
                  "SELECT abs(amount) AS s FROM o"):
            self.refused(q, ["o.amount"])

    def test_numeric_use_through_wrappers_and_aliases_is_refused(self):                  # rc10-fail
        for q in ("SELECT id FROM o WHERE coalesce(amount, 0) >= 10", "SELECT id FROM o WHERE (amount) + 0 > 1",
                  "SELECT id FROM o WHERE (CASE WHEN id = 'a' THEN amount ELSE '0' END) > 1",
                  "SELECT a FROM (SELECT amount AS a FROM o) x WHERE x.a > 1",
                  "SELECT q FROM (SELECT ifnull(amount, '') q FROM o) WHERE q >= 1",
                  "SELECT SUM(x.amount) AS s FROM o AS x"):
            self.refused(q, ["o.amount"])

    def test_v10_a5_reproduction_text_function_on_a_declared_text_column(self):         # rc10-fail
        t = {"c": T(["code", "name"], [["1.50", "x"], ["7", "y"], ["ABCD", "z"]])}
        q = "SELECT code, LENGTH(code) AS n FROM c WHERE LENGTH(code) > 3"
        self.assertEqual(SP.run_on_fixture(q, t, (), ["c.code"]), (["code", "n"], [["1.50", 4], ["ABCD", 4]]))

    def test_text_uses_pass(self):  # rc10-fail
        t = ORD()
        ok = [("SELECT code FROM o WHERE code = '007'", [["007"]]),
              ("SELECT code FROM o WHERE code IN ('007', '1.50')", [["007"], ["1.50"]]),
              ("SELECT code FROM o WHERE code LIKE '0%'", [["007"]]),
              ("SELECT code FROM o WHERE code GLOB '1*'", [["1.50"]]),
              ("SELECT code || '-' || id AS k FROM o WHERE id = 'a'", [["007-a"]]),
              ("SELECT COUNT(code) AS n FROM o", [[3]]),
              ("SELECT CAST(code AS TEXT) AS c FROM o WHERE id = 'b'", [["1.50"]]),
              ("SELECT printf('%s!', code) AS c FROM o WHERE id = 'b'", [["1.50!"]]),
              ("SELECT upper(code) AS c FROM o WHERE substr(code, 1, 1) = 'A'", [["AB"]]),
              ("SELECT code FROM o WHERE code IS NOT NULL ORDER BY code LIMIT 1", [["007"]])]
        for q, rows in ok:
            header, got = SP.run_on_fixture(q, t, (), ["o.code"])
            self.assertIsNotNone(header, f"{q}: {got}")
            self.assertEqual(sorted(got), sorted(rows), q)

    def test_join_of_two_declared_text_columns_passes(self):
        t = {"a": T(["id"], [["1"], ["001"]]), "b": T(["id"], [["1.0"], ["001"]])}
        self.assertEqual(SP.run_on_fixture("SELECT a.id FROM a JOIN b ON a.id = b.id", t, (), ["a.id", "b.id"]),
                         (["id"], [["001"]]))

    def test_declaration_is_per_column(self):                                            # rc10-fail
        # a declared column with no other spelling anywhere is exact text by its own declaration
        t = {"o": T(["id", "code"], [["a", "1.50"], ["b", "1.5"]])}
        self.assertEqual(SP.run_on_fixture("SELECT id FROM o WHERE code = '1.50'", t, (), ["o.code"]), (["id"], [["a"]]))


class Literals(unittest.TestCase):
    def test_v10_a6_reproduction_pure_literal_expression_passes(self):                  # rc10-fail
        t = {"o": T(["id", "amount"], [["a", "5"]])}
        self.assertEqual(SP.run_on_fixture("SELECT 'USD ' || '1.50' AS p FROM o", t, ["o.amount"]), (["p"], [["USD 1.50"]]))
        self.assertEqual(SP.run_on_fixture("SELECT '1.50' AS p, LENGTH('2.10') AS n FROM o", t),
                         (["p", "n"], [["1.50", 4]]))

    def test_literal_next_to_a_declared_text_column_is_left_alone(self):  # rc10-fail
        t = {"o": T(["id", "code"], [["a", "1.50"], ["b", "x"]])}
        self.assertEqual(SP.run_on_fixture("SELECT id FROM o WHERE code = '1.50' OR code || '1.50' = 'x1.50'", t, (), ["o.code"]),
                         (["id"], [["a"], ["b"]]))

    def test_literal_next_to_an_undeclared_column_is_still_probed(self):
        t = {"o": T(["id", "amount"], [["x", "1.5"]])}
        header, prob = SP.run_on_fixture("SELECT COUNT(*) AS n FROM o WHERE amount >= '1.50'", t)
        self.assertIsNone(header)
        self.assertIn("o.amount", prob)

    def test_associated_literal_rewriting(self):                                         # rc10-fail
        t = {"o": T(["id", "amount", "code"], [["a", "5", "x"]])}
        q = ("SELECT 'USD ' || '1.50' FROM o WHERE amount = '5' AND id IN ('1', '2') AND '7' < o.amount "
             "AND amount BETWEEN '1' AND '9' AND code = '3' AND LENGTH('1.50') = 4")
        got = SP._associated_literals(q, t, {"o": set()}, {"o": {"code"}})
        self.assertEqual(got, "SELECT 'USD ' || '1.50' FROM o WHERE amount = 5 AND id IN (1, 2) AND 7 < o.amount "
                              "AND amount BETWEEN 1 AND 9 AND code = '3' AND LENGTH('1.50') = 4")


if __name__ == "__main__":
    unittest.main()
