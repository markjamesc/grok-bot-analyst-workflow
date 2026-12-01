"""rc12 (review recheck v11, SQL): declarations checked against the column's own values; the query read as a tree.

v11 found on rc11: (N1) a column in brackets, (amount) < '9', hid the pair from the probe's literal rewriting, so a text
comparison passed; (N2) a CTE column list, WITH w(i, a) AS (SELECT id, amount FROM o) SELECT a > 10, lost the declared
column; (N3) printf('%d: %s', n, code) and MIN(code) on a declared text code were refused with an unusable 'declare it
numeric'; (R1) a quantity wrongly declared text compared exactly with = '5.0'. rc12 (owner decisions): a text_columns
declaration is accepted only when that column's own fixture values include a value that is not a plain number or one
number spelled two ways ('1' and '1.0'), else 'values look numeric; declare it numeric'; the query is parsed into a tree
and every column resolves to its origin through brackets, unary +, COLLATE, CTE column lists, subquery and select-list
aliases (an origin that cannot be resolved is refused); each printf/format argument is judged by its own conversion;
MIN/MAX on text are allowed; the refusal gives both repairs. Synthetic tables in memory only. Tests marked rc11-fail fail
on rc11 (43ec493) and pass on rc12; unmarked tests are controls."""
# rc13 (review recheck v12): explicit types, no inference. Gate calls go through fixture_project.run_typed / typed, which
# write out in the test's contract the declarations this test left implicit (undeclared input columns were text and
# undeclared output columns were compared by value on rc4-rc12); the gate itself now refuses any missing declaration.
from __future__ import annotations

import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import sql_preflight as SP
from gates.tests import fixture_project as F

MSG = "declared as text but used as a number"            # rc13 (review recheck v12, SQL): the repair now follows the use
LOOK = "values look numeric; declare it numeric"


def T(header, rows):
    return (header, [dict(zip(header, r)) for r in rows])


def ORD():
    # amount has two spellings of 5 ("5" and "5.0") so its text declaration is accepted; code has codes
    return {"o": T(["id", "amount", "code", "n"], [["a", "20", "007", "3"], ["b", "5", "AB", "4"], ["c", "5.0", "1.50", "5"]])}


class DeclarationValueCheckRemoved(unittest.TestCase):
    """rc13 (review recheck v12, SQL): supersedes rc12: explicit types, no inference; the rc12 value test on text
    declarations is removed (v12 A5: codes such as "1.50" must be declarable as text). A quantity declared text is a
    mis-declaration, a documented known limit (v12 A2)."""
    def test_all_numeric_column_can_be_declared_text(self):
        t = {"o": T(["id", "amount"], [["a", "5"], ["b", "20"]])}
        self.assertEqual(F.run_typed("SELECT id FROM o", t, (), ["o.amount"]), (["id"], [["a"], ["b"]]))

    def test_v11_r1_quantity_declared_text_is_a_documented_mis_declaration(self):
        t = {"o": T(["id", "amount"], [["a", "5"], ["b", "20"]])}
        self.assertEqual(F.run_typed("SELECT id FROM o WHERE amount = '5.0'", t, (), ["o.amount"]), (["id"], []))
        # rc17 (review recheck v16, SQL F1): a quoted literal against a number column is refused (same-type rule)
        self.assertIn("text is compared", F.run_typed("SELECT id FROM o WHERE amount = '5.0'", t, ["o.amount"])[1])
        self.assertEqual(F.run_typed("SELECT id FROM o WHERE amount = 5.0", t, ["o.amount"]), (["id"], [["a"]]))

    def test_text_declarations_need_no_particular_values(self):
        t = {"o": T(["id", "amount", "batch"], [["a", "5", "5.0"], ["b", "20", "x"]])}
        self.assertIsNotNone(F.run_typed("SELECT id FROM o", t, (), ["o.amount", "o.batch"])[0])
        t = {"a": T(["id"], [["1"], ["2"]]), "b": T(["id"], [["1.0"], ["2"]])}
        self.assertEqual(F.run_typed("SELECT a.id FROM a JOIN b ON a.id = b.id", t, (), ["a.id", "b.id"]), (["id"], [["2"]]))

    def test_empty_column_can_be_declared_text(self):
        t = {"o": T(["id", "code"], [["a", ""], ["b", ""]])}
        self.assertIsNotNone(F.run_typed("SELECT id FROM o", t, (), ["o.code"])[0])

    def test_non_numeric_value_or_two_spellings_accept_the_declaration(self):
        t = {"o": T(["id", "code"], [["a", "007"], ["b", "12"]])}
        self.assertEqual(F.run_typed("SELECT id FROM o WHERE code = '12'", t, (), ["o.code"]), (["id"], [["b"]]))
        t = {"a": T(["id"], [["1"], ["1.0"], ["001"]]), "b": T(["id"], [["1.0"], ["001"], ["1"]])}
        self.assertEqual(F.run_typed("SELECT a.id FROM a JOIN b ON a.id = b.id ORDER BY a.id", t, (), ["a.id", "b.id"]),
                         (["id"], [["001"], ["1"], ["1.0"]]))


class TreeSeesThroughWrappers(unittest.TestCase):
    O = {"o": T(["id", "amount"], [["a", "20"], ["b", "5"]])}

    def refused_probe(self, q):
        # rc13 (review recheck v12, SQL): an undeclared column is refused (missing declaration); declared numeric, the
        # query runs on the declared types with SQLite's own semantics (no literal rewriting; e.g. unary + removes the
        # column's affinity, as on the real database), and the expected-result comparison judges the rows
        header, prob = R22.sql_run(q, self.O)
        self.assertIsNone(header, q)
        self.assertIn("o.amount", prob, q)
        # rc17 (review recheck v16, SQL F1): declared numeric, the quoted '9' is text against a number: refused by the
        # same-type rule (+amount < '9' really compares by storage class); amount < 9 is the repair
        h, p = F.run_typed(q, self.O, ["o.amount"])
        self.assertIsNone(h, q)
        self.assertIn("text is compared", p, q)
        self.assertIsNotNone(F.run_typed(q.replace("'9'", "9"), self.O, ["o.amount"])[0], q)

    def test_v11_n1_reproduction_bracketed_column(self):                                # rc11-fail
        self.refused_probe("SELECT id FROM o WHERE (amount) < '9'")

    def test_nested_brackets_unary_plus_and_collate(self):                              # rc11-fail
        for q in ("SELECT id FROM o WHERE ((amount)) < '9'", "SELECT id FROM o WHERE +amount < '9'",
                  "SELECT id FROM o WHERE '9' > (+(amount))", "SELECT id FROM o WHERE (o.amount) < ('9')"):
            self.refused_probe(q)
        # rc20 (review recheck v19, N1; owner ruling): COLLATE is refused anywhere, so the COLLATE form is refused
        # with the COLLATE repair on the typed check (its unquoted twin is refused too); untyped it stays refused
        q = "SELECT id FROM o WHERE amount COLLATE NOCASE < '9'"
        self.assertIsNone(R22.sql_run(q, self.O)[0], q)
        # rc22 (REFUSE and FLAG): COLLATE is a named flag; the quoted form stays refused (text compared with a number),
        # the unquoted twin compares numbers and passes with the COLLATE flag
        h, p = F.run_typed(q, self.O, ["o.amount"])
        self.assertIsNone(h, q)
        self.assertIn("text is compared", p, q)
        n, t = F.declare_rest_text(self.O, ["o.amount"], ())
        h, _rows, fl = SP.run_on_fixture_flags(q.replace("'9'", "9"), self.O, n, t)
        self.assertIsNotNone(h, q)
        self.assertTrue(any(x.startswith("FLAG collate: COLLATE is not accepted") for x in fl), fl)

    def test_renamed_undeclared_column_keeps_its_pairing(self):                         # rc11-fail
        for q in ("SELECT i FROM (SELECT id AS i, amount AS a FROM o) WHERE (a) < '9'",
                  "WITH w(i, a) AS (SELECT id, amount FROM o) SELECT i FROM w WHERE (a) < '9'"):
            self.refused_probe(q)

    def test_literal_without_an_undeclared_column_is_left_alone(self):
        t = {"c": T(["code"], [["AB"]])}
        self.assertEqual(F.run_typed("SELECT 'USD ' || '1.50' AS label FROM c", t), (["label"], [["USD 1.50"]]))
        self.assertEqual(F.run_typed("SELECT ('1.50') AS label FROM c", t), (["label"], [["1.50"]]))


class TextUseThroughRenames(unittest.TestCase):
    def refused(self, q, decl=("o.amount",), msg=MSG):
        header, prob = F.run_typed(q, ORD(), (), list(decl))
        self.assertIsNone(header, q)
        self.assertIn(msg, prob, q)
        return prob

    def test_v11_n2_reproduction_cte_column_list(self):                                 # rc11-fail
        p = self.refused("WITH w(i, a) AS (SELECT id, amount FROM o) SELECT i, a > 10 AS flag FROM w")
        self.assertIn("o.amount", p)

    def test_subquery_union_recursive_and_nested_renames(self):                         # rc11-fail
        for q in ("WITH w(a) AS (SELECT amount FROM o), v(b) AS (SELECT a FROM w) SELECT b + 1 AS x FROM v",
                  "SELECT x FROM (SELECT a AS x FROM (SELECT amount AS a FROM o)) WHERE x BETWEEN 1 AND 9",
                  "SELECT sum(v) AS s FROM (SELECT n AS v FROM o UNION ALL SELECT amount FROM o)",
                  "WITH RECURSIVE r(k, v) AS (SELECT 1, amount FROM o UNION ALL SELECT k + 1, v FROM r WHERE k < 2) "
                  "SELECT k FROM r WHERE v >= 10",
                  "SELECT t.a * 2 AS d FROM (SELECT * FROM (SELECT amount AS a FROM o)) AS t"):
            self.refused(q)

    def test_truth_value_and_cast_as_text_ordering_are_refused(self):                   # rc11-fail
        self.refused("SELECT id FROM o WHERE code", ("o.code",))
        # rc13 (review recheck v12, SQL): text ordered against text is allowed under explicit types (v12 A4)
        self.assertIsNotNone(F.run_typed("SELECT id FROM o WHERE CAST(code AS TEXT) > '10'", ORD(), (), ["o.code"])[0])

    def test_unresolved_origin_is_refused(self):                                        # rc11-fail
        header, prob = F.run_typed('SELECT id FROM o WHERE code = "AB"', ORD(), (), ["o.code"])
        self.assertIsNone(header)
        self.assertIn("cannot be resolved", prob)

    def test_v11_n3_reproduction_mixed_printf_and_lexical_min_max(self):               # rc11-fail
        t = {"o": T(["n", "code"], [["3", "ABC"], ["4", "XY"]])}
        self.assertEqual(F.run_typed("SELECT printf('%d: %s', n, code) AS label FROM o", t, ["o.n"], ["o.code"]),
                         (["label"], [["3: ABC"], ["4: XY"]]))
        self.assertEqual(F.run_typed("SELECT MIN(code) AS lo, max(code) AS hi FROM o", t, ["o.n"], ["o.code"]),
                         (["lo", "hi"], [["ABC", "XY"]]))

    def test_each_printf_argument_by_its_own_conversion(self):                          # rc11-fail (* width)
        t = {"o": T(["n", "code"], [["3", "ABC"], ["4", "XY"]])}
        for q in ("SELECT printf('%s: %d', n, code) AS s FROM o", "SELECT printf('%*s', code, n) AS s FROM o",
                  "SELECT format('%s %.1f', n, code) AS s FROM o"):
            header, prob = F.run_typed(q, t, ["o.n"], ["o.code"])
            self.assertIsNone(header, q)
            self.assertIn("o.code", prob)

    def test_refusal_gives_both_repairs(self):                                          # rc11-fail
        p = self.refused("SELECT id FROM o WHERE amount > 10")
        self.assertIn("declare it numeric (numeric_columns) if it is a quantity", p)
        self.assertIn("if it is a code, compare it with text", p)                       # rc13 (review recheck v12, SQL): v12 A4 wording

    def test_text_uses_of_declared_columns_pass(self):
        t = ORD()
        for q, want in (("SELECT code FROM o WHERE LENGTH(code) > 3", [["1.50"]]),
                        ("SELECT id FROM o WHERE code IN ('007', 'AB') ORDER BY code", [["a"], ["b"]]),
                        ("SELECT id FROM o WHERE code LIKE 'A%'", [["b"]]),
                        ("SELECT coalesce(code, '-') AS c FROM o WHERE id = 'a'", [["007"]])):
            self.assertEqual(F.run_typed(q, t, (), ["o.code"])[1], want, q)


class ParserCoverage(unittest.TestCase):
    def test_ordinary_query_forms_run(self):
        t = {"o": T(["id", "cust", "amount"], [["a", "c1", "5"], ["b", "c2", "20"], ["c", "c1", "7"]]),
             "c": T(["cust", "name"], [["c1", "Ann"], ["c2", "Bo"]])}
        nd = ["o.amount"]
        for q in ("SELECT o.id, c.name FROM o JOIN c USING (cust) WHERE o.amount > 6 ORDER BY o.id",   # rc19: no positions
                  "SELECT cust, COUNT(*) AS n, SUM(amount) AS s FROM o GROUP BY cust HAVING COUNT(*) > 1",
                  "SELECT id, SUM(amount) OVER (PARTITION BY cust ORDER BY id ROWS BETWEEN UNBOUNDED PRECEDING AND "
                  "CURRENT ROW) AS run FROM o",
                  "WITH big AS (SELECT * FROM o WHERE amount >= 7) SELECT b.id FROM big b LEFT JOIN c ON c.cust = b.cust",
                  "SELECT id FROM o WHERE EXISTS (SELECT 1 FROM c WHERE c.cust = o.cust AND c.name LIKE 'A%')",
                  "SELECT id, CASE WHEN amount > 10 THEN 'big' ELSE 'small' END AS size FROM o",
                  "SELECT id FROM o WHERE cust IN (SELECT cust FROM c WHERE name <> 'Bo') AND amount NOT BETWEEN 6 AND 8",
                  "SELECT group_concat(id, ';') AS ids FROM o",
                  "SELECT id FROM o WHERE amount IS NOT NULL AND id NOT IN ('x') ORDER BY amount DESC LIMIT 2 OFFSET 0",
                  "SELECT name FROM c UNION SELECT cust FROM o ORDER BY name",   # rc19: no positions
                  "SELECT * FROM (VALUES (1, 'x'), (2, 'y'))",
                  "SELECT id, (SELECT name FROM c WHERE c.cust = o.cust) AS nm FROM o",
                  "SELECT COUNT(DISTINCT cust) FILTER (WHERE amount > 5) AS n FROM o"):
            header, rows = F.run_typed(q, t, nd)
            self.assertIsNotNone(header, f"{q}: {rows}")


if __name__ == "__main__":
    unittest.main()
