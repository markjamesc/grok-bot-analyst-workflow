"""rc13 (review recheck v12, SQL): explicit types, no inference.

v12 found on rc12: (A1) a row value IN (VALUES('5.0','a')) on an undeclared quantity escaped the probe; (A2) a quantity
with "5" and "5.0" passed the text-declaration value test; (A4) valid SQLite was refused (a USING join under a CTE column
list, CAST(... AS DECIMAL(10,2))) or got a repair that did not fit (lexical ranges on codes, a computed printf format,
views); (A5) a code such as "1.50" could not be declared text; (A6) an undeclared output column compared "1.50" equal to
"1.5". rc13 (owner decisions): every column of every fixture table and every output column of a check is declared
numeric or text, and a missing declaration is refused; the value test is gone; the run uses the declarations only; the
output comparison follows the declaration (text exactly, numeric by value); row values are resolved column by column;
CAST types with brackets are read; views and system tables are refused with the repair "materialise it as a fixture
table"; every refusal names a concrete repair. A quantity mistakenly declared text (A2) is a mis-declaration and a
documented known limit. Synthetic tables in memory and temporary folders only. Tests marked rc12-fail fail on rc12
(842495e) and pass on rc13; unmarked tests are controls."""
from __future__ import annotations

import shutil
import tempfile
import unittest

from gates import check_contract as CC
from gates import sql_preflight as SP
from gates.tests import fixture_project as F


def T(h, rows):
    return (h, [dict(zip(h, r)) for r in rows])


ORD = {"o": T(["id", "amount"], [["a", "5"], ["b", "20"]])}
CODES = {"o": T(["id", "code"], [["a", "1.50"], ["b", "2.25"], ["c", "N7"]])}


class MissingDeclarations(unittest.TestCase):
    def test_undeclared_column_is_refused(self):                                        # rc12-fail
        h, p = SP.run_on_fixture("SELECT id FROM o WHERE amount = 5", ORD, ["o.amount"])
        self.assertIsNone(h)
        self.assertIn("columns without a declared type: ['o.id']", p)
        self.assertIn("numeric_columns (quantities) or text_columns", p)

    def test_v12_a1_reproduction_row_value_in_needs_declarations(self):                 # rc12-fail
        for q in ("SELECT id FROM o WHERE (amount, id) IN (VALUES('5.0', 'a'))",
                  "SELECT id FROM o WHERE (id, amount) IN (SELECT 'a', '5.0')"):
            h, p = SP.run_on_fixture(q, ORD)
            self.assertIsNone(h, q)
            self.assertIn("without a declared type", p)
            # rc17 (review recheck v16, SQL F1): declared, the quoted '5.0' against the number column is refused (same-type
            # rule); written as a number it matches
            self.assertIn("text is compared", SP.run_on_fixture(q, ORD, ["o.amount"], ["o.id"])[1], q)
            self.assertEqual(SP.run_on_fixture(q.replace("'5.0'", "5.0"), ORD, ["o.amount"], ["o.id"]), (["id"], [["a"]]), q)

    def test_row_value_in_is_resolved_column_by_column(self):                           # rc12-fail
        h, p = SP.run_on_fixture("SELECT id FROM o WHERE (id, nope) IN (VALUES('a', 5))", ORD, ["o.amount"], ["o.id"])
        self.assertIsNone(h)
        self.assertIn("nope", p)
        h, p = SP.run_on_fixture("SELECT id FROM o WHERE (id, amount) IN (SELECT 'a')", ORD, ["o.amount"], ["o.id"])
        self.assertIsNone(h)
        self.assertIn("same number of columns", p)

    def test_declared_quantity_compares_numerically(self):
        q = "SELECT id FROM o WHERE amount = '5.0'"
        # rc17 (review recheck v16, SQL F1): a quoted literal against a number column is refused (same-type rule)
        self.assertIn("text is compared", SP.run_on_fixture(q, ORD, ["o.amount"], ["o.id"])[1])
        self.assertEqual(SP.run_on_fixture(q.replace("'5.0'", "5.0"), ORD, ["o.amount"], ["o.id"]), (["id"], [["a"]]))


class CodesAsText(unittest.TestCase):
    def test_v12_a5_reproduction_numeric_looking_code_declared_text(self):              # rc12-fail
        q = "SELECT id, code FROM o WHERE code = '1.50' OR LENGTH(code) = 4"
        self.assertEqual(SP.run_on_fixture(q, {"o": T(["id", "code"], [["a", "1.50"], ["b", "2.25"]])}, (), ["o.id", "o.code"]),
                         (["id", "code"], [["a", "1.50"], ["b", "2.25"]]))

    def test_lexical_ranges_on_text_pass(self):                                         # rc12-fail
        for q in ("SELECT id FROM o WHERE code > 'M'", "SELECT id FROM o WHERE CAST(code AS TEXT) > '10'",
                  "SELECT id FROM o WHERE code BETWEEN 'A' AND 'Z'", "SELECT id FROM o WHERE code >= id"):
            h, p = SP.run_on_fixture(q, CODES, (), ["o.id", "o.code"])
            self.assertIsNotNone(h, f"{q}: {p}")

    def test_numeric_use_of_text_still_refused_with_both_repairs(self):                # rc12-fail (wording)
        for q, why in (("SELECT id FROM o WHERE code > 5", "with a number"), ("SELECT SUM(code) AS s FROM o", "SUM()"),
                       ("SELECT id FROM o WHERE code BETWEEN 1 AND 3", "BETWEEN")):
            h, p = SP.run_on_fixture(q, CODES, (), ["o.id", "o.code"])
            self.assertIsNone(h, q)
            self.assertIn(why, p)
            self.assertIn("declare it numeric (numeric_columns) if it is a quantity", p)

    def test_v12_a2_quantity_declared_text_is_a_known_limit(self):
        """Documented known limit: a mis-declaration (mitigated by the independent R-A/R-B builds and SQL Analyst query)."""
        t = {"o": T(["id", "amount"], [["a", "5"], ["b", "5.0"]])}
        self.assertEqual(SP.run_on_fixture("SELECT id FROM o WHERE amount = '5.0'", t, (), ["o.id", "o.amount"]),
                         (["id"], [["b"]]))


class OrdinarySQLite(unittest.TestCase):
    T2 = {"a": T(["id", "x"], [["1", "p"]]), "b": T(["id", "y"], [["1", "q"]])}
    D2 = ["a.id", "a.x", "b.id", "b.y"]

    def test_v12_a4_reproduction_using_join_under_cte_column_list(self):                # rc12-fail
        t = {"a": T(["id"], [["1"]]), "b": T(["id"], [["1"]])}
        q = "WITH w(id) AS (SELECT * FROM a JOIN b USING(id)) SELECT id FROM w"
        self.assertEqual(SP.run_on_fixture(q, t, (), ["a.id", "b.id"]), (["id"], [["1"]]))

    def test_natural_join_star_shows_shared_column_once(self):                          # rc12-fail
        q = "WITH w(id, x, y) AS (SELECT * FROM a NATURAL JOIN b) SELECT id, x, y FROM w"
        self.assertEqual(SP.run_on_fixture(q, self.T2, (), self.D2), (["id", "x", "y"], [["1", "p", "q"]]))

    def test_v12_a4_reproduction_cast_with_bracketed_type(self):                        # rc12-fail
        q = "SELECT id, CAST(amount AS DECIMAL(10,2)) AS amt FROM o"
        self.assertEqual(SP.run_on_fixture(q, ORD, ["o.amount"], ["o.id"]), (["id", "amt"], [["a", 5], ["b", 20]]))


class RepairMessages(unittest.TestCase):
    def refusal(self, q, t=CODES, num=(), text=("o.id", "o.code")):
        h, p = SP.run_on_fixture(q, t, num, list(text))
        self.assertIsNone(h, q)
        return p

    def test_view_or_system_table_names_materialise(self):                              # rc12-fail
        self.assertIn("materialise it as a fixture table", self.refusal("SELECT name FROM sqlite_master"))
        self.assertIn("materialise it as a fixture table", self.refusal("SELECT * FROM v_orders"))

    def test_computed_printf_format_names_a_literal_format(self):                       # rc12-fail
        self.assertIn("write the format as a literal string", self.refusal("SELECT printf('%' || 's', code) AS l FROM o"))

    def test_truth_value_names_an_explicit_comparison(self):                            # rc12-fail
        self.assertIn("code <> '' or code IS NOT NULL", self.refusal("SELECT id FROM o WHERE code"))

    def test_unreadable_query_names_a_repair(self):                                     # rc12-fail
        p = self.refusal("SELECT id FROM o WHERE id = = 'a'")
        self.assertIn("rewrite that part", p)

    def test_unresolved_column_names_a_repair(self):                                    # rc12-fail
        self.assertIn("qualify it with its table", self.refusal("SELECT nope FROM o"))

    def test_numeric_declaration_on_codes_names_text_columns(self):                     # rc12-fail
        p = self.refusal("SELECT id FROM o", num=("o.code",), text=("o.id",))
        self.assertIn("declare it in text_columns", p)


class ContractTypes(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc13types-")
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        self.t1, self.t2 = w("o1.csv", "id,amount\na,-1\nb,5\n"), w("o2.csv", "id,amount\nb,5\n")
        self.e1, self.e2 = w("e1.csv", "id,amount\na,-1.0\n"), w("e2.csv", "id,amount\n")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def x(self, **k):
        x = {"id": "C_neg", "kind": "check", "fixture_runs": [
            {"tables": {"o": self.t1}, "expected": self.e1}, {"tables": {"o": self.t2}, "expected": self.e2}]}
        x.update(k)
        return x

    Q = "SELECT id, amount FROM o WHERE amount < 0"

    def test_check_level_declarations_apply_to_every_run(self):                         # rc12-fail
        x = self.x(numeric_columns=["o.amount"], text_columns=["o.id"], numeric_output_columns=["amount"],
                   text_output_columns=["id"])
        self.assertIsNone(CC.sql_result_problem(self.r, x, self.Q, "sql/neg.sql"))

    def test_v12_a6_reproduction_undeclared_output_column_is_refused(self):             # rc12-fail
        x = self.x(numeric_columns=["o.amount"], text_columns=["o.id"], text_output_columns=["id"])
        p = CC.sql_result_problem(self.r, x, self.Q, "sql/neg.sql") or ""
        self.assertIn("output columns without a declared type: ['amount']", p)
        self.assertIn("numeric_output_columns", p)

    def test_text_output_compared_exactly_numeric_by_value(self):                       # rc12-fail
        x = self.x(numeric_columns=["o.amount"], text_columns=["o.id"], text_output_columns=["id", "amount"])
        self.assertIn("differs from the expected result", CC.sql_result_problem(self.r, x, self.Q, "sql/neg.sql") or "")
        x = self.x(numeric_columns=["o.amount"], text_columns=["o.id"], text_output_columns=["id"],
                   numeric_output_columns=["id", "amount"])
        self.assertIn("declared both text and numeric", CC.sql_result_problem(self.r, x, self.Q, "sql/neg.sql") or "")

    def test_missing_input_declaration_in_a_contract_run_is_refused(self):              # rc12-fail
        x = self.x(numeric_columns=["o.amount"], numeric_output_columns=["amount"], text_output_columns=["id"])
        p = CC.sql_result_problem(self.r, x, self.Q, "sql/neg.sql") or ""
        self.assertIn("columns without a declared type: ['o.id']", p)


if __name__ == "__main__":
    unittest.main()
