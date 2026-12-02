"""rc16 (review recheck v15, SQL N1/N2): total, fail-closed typing, swept.

Every SQL expression has a type (text, number or unknown), carried through CTE columns, subquery columns, CAST, CASE,
USING/NATURAL keys and compound branches; a declared text column compared (=, <, BETWEEN, IN, a join key, CASE ... WHEN)
with anything not provably text is refused, and unknown counts as not text. Redundant brackets are removed on both
sides before a row comparison or IN is classified.

VALID16 shapes (text against provable text, numbers against numbers, NULL) must pass. WRONG16 shapes (the N1/N2 shapes
and their siblings) must be refused naming the text column. UNKNOWN16 has one short "unknown means refuse" shape per
expression kind. RC16_NOW_REFUSED: the two rc15 corpus shapes that compared a text column with a number literal are
refused, and their quoted-literal repairs pass. The rc14 and rc15 corpora still hold (their own test files).
Synthetic in-memory tables only. Tests marked rc15-fail fail on rc15 (9d5c851) and pass on rc16."""
from __future__ import annotations

import unittest

from gates import sql_preflight as SP
from gates.tests.test_fix_v01_rc14_sql_corpus import NUM, TABLES, TEXT

# the two rc14 corpus shapes moved out of VALID in rc16 (test_fix_v01_rc14_sql_corpus.RC16_NOW_REFUSED), written out
# here so this file also runs on rc15
RC16_NOW_REFUSED = {
    "text equals numeric literal (compared as text)": "SELECT id FROM orders WHERE code = 10",
    "text in numeric literals (compared as text)": "SELECT id FROM orders WHERE code IN (9, 10)",
}


def run(q):
    return SP.run_on_fixture(q, TABLES, NUM, TEXT)


VALID16 = {
    "text = quoted literal": "SELECT id FROM orders WHERE code = '10'",
    "text in quoted literals": "SELECT id FROM orders WHERE code IN ('9', '10')",
    "text = cast to text": "SELECT o.id FROM orders o, items i WHERE o.code = CAST(i.price AS TEXT)",
    "text = text function": "SELECT id FROM orders WHERE code = UPPER(region)",
    "text = concatenation": "SELECT id FROM orders WHERE code = 'A' || '9'",
    "text = cte text column": "WITH t AS (SELECT cust AS k FROM customers) SELECT o.id FROM orders o, t WHERE o.cust = t.k",
    "text = cte cast-to-text column": ("WITH t AS (SELECT CAST(amount AS TEXT) AS k FROM orders) "
                                       "SELECT o.id FROM orders o, t WHERE o.code = t.k"),
    "text = subquery text column": "SELECT id FROM orders WHERE cust = (SELECT cust FROM customers WHERE name = 'Ann')",
    "text = case of text branches": "SELECT id FROM orders WHERE code = CASE WHEN qty > 2 THEN 'A9' ELSE '9' END",
    "text = case text with null": "SELECT id FROM orders WHERE code = CASE WHEN qty > 2 THEN '9' END",
    "text = coalesce of text": "SELECT id FROM orders WHERE code = COALESCE(region, 'N')",
    "text in compound of text": "SELECT id FROM orders WHERE code IN (SELECT '9' UNION SELECT region FROM orders)",
    "text using key of text cte": "WITH t AS (SELECT cust FROM customers) SELECT id FROM orders JOIN t USING (cust)",
    "natural join on text cte": "WITH t AS (SELECT cust, name FROM customers) SELECT id FROM orders NATURAL JOIN t",
    "case base text when text": "SELECT CASE code WHEN '9' THEN 1 ELSE 0 END AS n FROM orders",
    "text between quoted": "SELECT id FROM orders WHERE code BETWEEN '0' AND '9'",
    "text = null": "SELECT id FROM orders WHERE code IS NULL OR code = NULL",
    "wrapped row in subquery valid": "SELECT id FROM items WHERE ((id, price)) IN (SELECT id, price FROM items)",
    "wrapped row in triple valid": "SELECT id FROM items WHERE (((id, price))) IN (SELECT id, price FROM items)",
    "wrapped row = wrapped subquery": ("SELECT id FROM orders WHERE ((id, cust)) = ((SELECT id, cust FROM orders "
                                       "WHERE id = 'o1'))"),
    "wrapped in left text": "SELECT id FROM orders WHERE ((code)) IN ('9', '10')",
    # rc18 (review recheck v17, N4): json_extract is mixed now (refused against a number, see the rc18 corpus);
    # rc19: json_quote is text and unknown next to a number is refused (owner ruling); the shape uses the CAST repair
    # rc20 (review recheck v19, N4): a CAST of a value that names no column is refused; the valid shape casts a column
    "number = unknown function": "SELECT id FROM orders WHERE amount = CAST(unhex(amount) AS REAL)",
    "number = number literal": "SELECT id FROM orders WHERE amount = 10",
    "number cte cast": "WITH n AS (SELECT CAST(price AS NUMERIC) AS p FROM items) SELECT o.id FROM orders o, n WHERE o.amount = n.p",
}

WRONG16 = {
    # N1: a computed number through a CTE, a subquery, CASE, USING/NATURAL, compound branches
    "cte numeric cast =": ("WITH n AS (SELECT CAST(amount AS NUMERIC) AS k FROM orders) "
                           "SELECT o.id FROM orders o, n WHERE o.code = n.k"),
    "cte integer cast in": ("WITH n AS (SELECT CAST(qty AS INTEGER) AS k FROM orders) "
                            "SELECT id FROM orders WHERE code IN (SELECT k FROM n)"),
    "cte numeric cast using": ("WITH n AS (SELECT CAST(amount AS NUMERIC) AS code FROM orders) "
                               "SELECT id FROM orders JOIN n USING (code)"),
    "cte numeric cast natural": ("WITH n AS (SELECT CAST(amount AS NUMERIC) AS code FROM orders) "
                                 "SELECT id FROM orders NATURAL JOIN n"),
    "cte numeric cast case when": ("WITH n AS (SELECT CAST(amount AS NUMERIC) AS k FROM orders) "
                                   "SELECT CASE o.code WHEN n.k THEN 1 ELSE 0 END AS m FROM orders o, n"),
    "nested cte numeric cast": ("WITH a AS (SELECT CAST(amount AS REAL) AS k FROM orders), b AS (SELECT k FROM a) "
                                "SELECT o.id FROM orders o, b WHERE o.code = b.k"),
    "subquery numeric cast column": "SELECT id FROM orders WHERE code = (SELECT CAST(MAX(qty) AS NUMERIC) FROM orders)",
    "derived table numeric column": ("SELECT o.id FROM orders o JOIN (SELECT CAST(amount AS NUMERIC) AS k FROM orders) d "
                                     "ON o.code = d.k"),
    "case numeric branches": "SELECT id FROM orders WHERE code = CASE WHEN qty > 2 THEN 10 ELSE 9 END",
    "case mixed branches": "SELECT id FROM orders WHERE code = CASE WHEN qty > 2 THEN '10' ELSE amount END",
    "compound number branch in": "SELECT id FROM orders WHERE code IN (SELECT '9' UNION ALL SELECT amount FROM orders)",
    "values number row": "SELECT id FROM orders WHERE code IN (VALUES ('9'), (10))",
    "number literal =": "SELECT id FROM orders WHERE code = 10",
    "number literal in": "SELECT id FROM orders WHERE code IN (9, 10)",
    "number literal between": "SELECT id FROM orders WHERE code BETWEEN 0 AND 9",
    "number literal case when": "SELECT CASE code WHEN 10 THEN 1 ELSE 0 END AS n FROM orders",
    "arithmetic =": "SELECT id FROM orders WHERE code = qty + 0",
    "number function =": "SELECT id FROM orders WHERE code = ABS(qty)",
    "coalesce of numbers": "SELECT id FROM orders WHERE code = COALESCE(qty, 0)",
    # N2: redundant brackets on both sides
    "wrapped both row =": "SELECT id FROM orders WHERE ((id, code)) = ((SELECT id, amount FROM orders))",
    "triple wrapped row =": "SELECT id FROM orders WHERE (((id, code))) = (((SELECT id, amount FROM orders)))",
    "wrapped row in subquery twin": "SELECT id FROM orders WHERE ((id, code)) IN (SELECT id, amount FROM orders)",
    "wrapped row in values twin": "SELECT id FROM orders WHERE ((id, code)) IN (VALUES ('o1', 10))",
    "wrapped left in numbers": "SELECT id FROM orders WHERE ((code)) IN (SELECT qty FROM orders)",
    "wrapped right number": "SELECT id FROM orders WHERE code = ((((qty))))",
}

UNKNOWN16 = {
    "parameter": "SELECT id FROM orders WHERE code = ?",
    "blob literal": "SELECT id FROM orders WHERE code = x'3130'",
    "cast to blob": "SELECT id FROM orders WHERE code = CAST(amount AS BLOB)",
    "cast to an unusual type": "SELECT id FROM orders WHERE code = CAST(amount AS WIDGET)",
    "unknown function": "SELECT id FROM orders WHERE code = json_extract('{\"a\": 10}', '$.a')",
    "unknown function in IN": "SELECT id FROM orders WHERE code IN (json_extract('{\"a\": 10}', '$.a'))",
    "unknown function between": "SELECT id FROM orders WHERE code BETWEEN json_extract('[1]', '$[0]') AND '9'",
    "unknown cte column": ("WITH n AS (SELECT json_extract('{\"a\": 10}', '$.a') AS k) "
                           "SELECT o.id FROM orders o, n WHERE o.code = n.k"),
    "unknown subquery column": "SELECT id FROM orders WHERE code = (SELECT json_extract('{\"a\": 10}', '$.a'))",
    "unknown case branch": ("SELECT id FROM orders WHERE code = CASE WHEN qty > 2 THEN '9' "
                            "ELSE json_extract('[1]', '$[0]') END"),
    "unknown compound branch": "SELECT id FROM orders WHERE code IN (SELECT '9' UNION SELECT json_extract('[1]', '$[0]'))",
    "unknown using key": ("WITH n AS (SELECT json_extract('{\"a\": 10}', '$.a') AS code) "
                          "SELECT id FROM orders JOIN n USING (code)"),
    "unknown case when": "SELECT CASE code WHEN json_extract('[1]', '$[0]') THEN 1 ELSE 0 END AS n FROM orders",
}


class ValidCorpus16(unittest.TestCase):
    def test_every_valid_shape_passes(self):                                               # rc15-fail
        # rc15 wrongly refused three of these: a CTE column cast to text (typed as its numeric source) and a
        # bracket-wrapped row value in IN (a width mismatch)
        refused = {n: run(q)[1] for n, q in VALID16.items() if run(q)[0] is None}
        self.assertEqual(refused, {})
        self.assertGreaterEqual(len(VALID16), 24)


class WrongCorpus16(unittest.TestCase):
    def test_every_n1_n2_shape_is_refused_naming_the_column(self):                        # rc15-fail
        passed = {}
        for name, q in WRONG16.items():
            r = run(q)
            if r[0] is not None or "orders.code declared as text" not in (r[1] or ""):
                passed[name] = r
        self.assertEqual(passed, {})
        self.assertGreaterEqual(len(WRONG16), 25)

    def test_unknown_means_refuse_for_each_expression_kind(self):                         # rc15-fail
        passed = {}
        for name, q in UNKNOWN16.items():
            r = run(q)
            if r[0] is not None or not ("orders.code declared as text" in (r[1] or "")
                                         or "not provably text" in (r[1] or "")
                                         or "deduplicated by" in (r[1] or "")):   # rc19: UNION dedup rule
                passed[name] = r
        self.assertEqual(passed, {})

    def test_unknown_refusal_names_the_text_repair(self):                                 # rc15-fail
        r = run(UNKNOWN16["unknown function"])
        self.assertIsNone(r[0])
        self.assertIn("not provably text", r[1])
        self.assertIn("compare it with something provably text", r[1])


class NowRefused(unittest.TestCase):
    def test_rc15_number_literal_shapes_are_refused_with_the_quoted_literal_repair(self):  # rc15-fail
        for name, q in RC16_NOW_REFUSED.items():
            r = run(q)
            self.assertIsNone(r[0], name)
            self.assertIn("a quoted literal", r[1], name)

    def test_same_shapes_as_the_rc14_corpus(self):
        from gates.tests import test_fix_v01_rc14_sql_corpus as C
        self.assertEqual(getattr(C, "RC16_NOW_REFUSED", RC16_NOW_REFUSED), RC16_NOW_REFUSED)

    def test_quoted_literal_repairs_pass(self):
        for q in ("SELECT id FROM orders WHERE code = '10'", "SELECT id FROM orders WHERE code IN ('9', '10')"):
            self.assertIsNotNone(run(q)[0], q)


if __name__ == "__main__":
    unittest.main()
