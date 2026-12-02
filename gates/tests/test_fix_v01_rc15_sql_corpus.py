"""rc15 (review recheck v14): the SQL sweep grown with the v14 shapes (A1 compound subqueries, A2 SELECT * in a compared
subquery and USING/NATURAL keys, A3 redundant brackets) and their siblings: a subquery in every place it can stand on
either side of a comparison (=, <, >, BETWEEN, IN on the left, an IN list item, a CASE base and WHEN value, a row
value), compound selects (UNION, UNION ALL, INTERSECT, EXCEPT, VALUES), USING and NATURAL joins (also nested and
aliased), computed numbers through CTEs, and replace() (allowed by the owner's rc15 decision). The rc14 corpora are
included unchanged. VALID shapes must pass; WRONG shapes (a declared text column of number-like codes used as a number)
must be refused naming the column; STAR shapes (SELECT * inside a compared subquery) must be refused with the
list-the-columns repair. Synthetic in-memory tables only. Tests marked rc14-fail fail on rc14 (dce140f)."""
from __future__ import annotations

import unittest

from gates import sql_preflight as SP
from gates.tests.test_fix_v01_rc14_sql_corpus import NUM, TABLES, TEXT, VALID as VALID14, WRONG as WRONG14

VALID15 = {
    # a subquery on each side of a comparison, text against text or number against number
    "subq left = text": "SELECT id FROM orders o WHERE (SELECT c.name FROM customers c WHERE c.cust = o.cust) = 'Ann'",
    "subq right = text": "SELECT id FROM orders WHERE cust = (SELECT cust FROM customers WHERE name = 'Ann')",
    "subq left > number": "SELECT id FROM orders WHERE (SELECT MAX(price) FROM items) > amount",
    "subq both sides number": "SELECT id FROM orders WHERE (SELECT MIN(amount) FROM orders) < (SELECT MAX(price) FROM items)",
    "subq both sides text": ("SELECT id FROM orders o WHERE (SELECT tier FROM customers c WHERE c.cust = o.cust) = "
                             "(SELECT 'gold')"),
    "subq between text": "SELECT id FROM orders WHERE code BETWEEN (SELECT MIN(code) FROM orders) AND 'Z'",
    "subq between number": ("SELECT id FROM orders WHERE amount BETWEEN (SELECT MIN(price) FROM items) AND "
                            "(SELECT MAX(price) FROM items)"),
    "subq on the left of IN": ("SELECT id FROM orders o WHERE (SELECT tier FROM customers c WHERE c.cust = o.cust) IN "
                               "('gold', 'silver')"),
    "subq as an IN list item": "SELECT id FROM orders WHERE cust IN ((SELECT cust FROM customers WHERE tier = 'gold'), 'c3')",
    "subq against arithmetic": "SELECT id FROM orders WHERE amount * 2 > (SELECT MAX(price) FROM items)",
    "case when against subq number": ("SELECT id, CASE WHEN amount > (SELECT AVG(amount) FROM orders) THEN 'high' ELSE 'low' "
                                      "END AS band FROM orders"),
    "case base subq text": ("SELECT id, CASE (SELECT tier FROM customers c WHERE c.cust = o.cust) WHEN 'gold' THEN 1 "
                            "ELSE 0 END AS g FROM orders o"),
    "case base text when text column": ("SELECT CASE o.cust WHEN c.cust THEN 'same' ELSE 'other' END AS s FROM orders o, "
                                        "customers c"),
    "case base number when number": "SELECT CASE amount WHEN 10 THEN 'ten' ELSE 'other' END AS s FROM orders",
    # compound selects
    "union subq text": ("SELECT id FROM orders WHERE cust IN (SELECT cust FROM customers UNION SELECT cust FROM orders "
                        "WHERE region = 'N')"),
    "union all scalar text ordering": ("SELECT id FROM orders WHERE code > (SELECT 'A' AS k UNION ALL SELECT MIN(code) "
                                       "FROM orders ORDER BY k LIMIT 1)"),   # rc19: no positions
    "union all scalar number": ("SELECT id FROM orders WHERE amount > (SELECT MIN(price) AS k FROM items UNION ALL "
                                "SELECT 0 ORDER BY k LIMIT 1)"),   # rc19: no positions
    "intersect in": "SELECT id FROM orders WHERE id IN (SELECT id FROM items INTERSECT SELECT id FROM orders)",
    "except in": "SELECT id FROM orders WHERE cust IN (SELECT cust FROM orders EXCEPT SELECT cust FROM customers)",
    "values subquery text": "SELECT id FROM orders WHERE region IN (VALUES ('N'), ('S'))",
    # redundant brackets
    "brackets around scalar subq": "SELECT id FROM orders WHERE cust = ((SELECT cust FROM customers WHERE name = 'Ann'))",
    "brackets around row subq": ("SELECT id FROM orders o WHERE (o.id, o.amount) = ((SELECT i.id, i.price FROM items i "
                                 "WHERE i.sku = 's3'))"),
    "triple brackets number": "SELECT id FROM orders WHERE amount > (((SELECT AVG(amount) FROM orders)))",
    "row with a subq item": "SELECT id FROM orders WHERE (cust, region) = ((SELECT cust FROM customers WHERE name = 'Ann'), 'N')",
    # USING / NATURAL
    "natural join on a text key": "SELECT name FROM orders NATURAL JOIN customers",
    "aliased nested using join": "SELECT j.id FROM (orders JOIN items USING (id)) AS j",
    "using on number keys": ("WITH a AS (SELECT id, amount AS v FROM orders), b AS (SELECT id AS bid, price AS v FROM items) "
                             "SELECT bid FROM a JOIN b USING (v)"),
    "on join text with number turned into text": "SELECT o.id FROM orders o JOIN items i ON o.code = CAST(i.price AS TEXT)",
    "on join with coalesce text": "SELECT o.id FROM orders o JOIN customers c ON COALESCE(o.cust, '') = c.cust",
    # computed numbers through CTEs
    "cte computed number vs number": "WITH t AS (SELECT id, amount * qty AS total FROM orders) SELECT id FROM t WHERE total > 100",
    "cte sum joined": ("WITH t AS (SELECT cust, SUM(amount) AS s FROM orders GROUP BY cust) SELECT c.name FROM customers c "
                       "JOIN t ON t.cust = c.cust WHERE t.s > c.limit_amt"),
    "cte count vs literal": "WITH t AS (SELECT cust, COUNT(*) AS n FROM orders GROUP BY cust) SELECT cust FROM t WHERE n >= 2",
    "exists with star": "SELECT name FROM customers c WHERE EXISTS (SELECT * FROM orders o WHERE o.cust = c.cust)",
    # replace() (owner decision, rc15)
    "replace function": "SELECT replace(code, '0', '') AS c FROM orders",
    "replace in where": "SELECT id FROM orders WHERE replace(region, 'N', 'North') = 'North'",
    "replace after or": "SELECT id FROM orders WHERE region = 'S' OR replace(region, 'N', 'x') = 'x'",
}

WRONG15 = {
    # A1: every branch of a compound subquery counts
    "union all literal first": "SELECT id FROM orders WHERE code > (SELECT '' WHERE 0 UNION ALL SELECT amount FROM orders)",
    "union all text column first": ("SELECT id FROM orders WHERE code > (SELECT cust FROM customers WHERE 0 UNION ALL "
                                    "SELECT MAX(amount) FROM orders)"),
    "union in subquery number branch": ("SELECT id FROM orders WHERE code IN (SELECT cust FROM customers UNION SELECT amount "
                                        "FROM orders)"),
    "intersect number branch": "SELECT id FROM orders WHERE code IN (SELECT code FROM orders INTERSECT SELECT qty FROM orders)",
    "values number scalar": "SELECT id FROM orders WHERE code > (VALUES (10))",
    # subquery on each side
    "subq on the left of <": "SELECT id FROM orders WHERE (SELECT MAX(amount) FROM orders) < code",
    "text subq vs number subq": ("SELECT id FROM orders WHERE (SELECT MIN(p.code) FROM orders p) > (SELECT MIN(price) "
                                 "FROM items)"),
    "between with number subq": "SELECT id FROM orders WHERE code BETWEEN (SELECT MIN(amount) FROM orders) AND 'Z'",
    "subq on the left of IN number": ("SELECT id FROM orders o WHERE (SELECT p.code FROM orders p WHERE p.id = o.id) IN "
                                      "(SELECT amount FROM orders)"),
    # A2: USING / NATURAL keys and CASE WHEN typed like =
    "using text key vs number key": ("WITH a AS (SELECT id, code AS k FROM orders), b AS (SELECT sku, price AS k FROM items) "
                                     "SELECT id FROM a JOIN b USING (k)"),
    "natural text key vs number key": ("WITH a AS (SELECT id, code AS k FROM orders), b AS (SELECT sku, price AS k FROM "
                                       "items) SELECT id FROM a NATURAL JOIN b"),
    "using inside an aliased nested join": ("WITH a AS (SELECT id, code AS k FROM orders), b AS (SELECT sku, price AS k "
                                            "FROM items) SELECT j.id FROM (a JOIN b USING (k)) AS j"),
    "case base text when number column": "SELECT CASE code WHEN amount THEN 1 ELSE 0 END AS m FROM orders",
    "case base text when number subq": "SELECT CASE code WHEN (SELECT qty FROM orders LIMIT 1) THEN 1 END AS m FROM orders",
    # A3 twins: brackets do not hide a number
    "brackets around row subq with a number": ("SELECT id FROM orders o WHERE (o.code, o.id) = ((SELECT i.price, i.id "
                                               "FROM items i))"),
    "triple brackets ordering": "SELECT id FROM orders WHERE code > (((SELECT AVG(amount) FROM orders)))",
    # computed numbers keep their kind through CTEs and subqueries
    "cte computed number": "WITH t AS (SELECT amount + 0 AS x FROM orders) SELECT id FROM orders, t WHERE code > t.x",
    "cte count": "WITH t AS (SELECT COUNT(*) AS n FROM orders) SELECT id FROM orders, t WHERE code > t.n",
    "subq of a cte computed number": ("WITH t AS (SELECT qty * 2 AS x FROM orders) SELECT id FROM orders WHERE code > "
                                      "(SELECT MAX(x) FROM t)"),
    "date as a julian number": "SELECT id FROM orders WHERE odate > (SELECT julianday('2026-01-01'))",
}

STAR15 = {
    "= star subq": "SELECT id FROM orders WHERE code = (SELECT * FROM (SELECT amount FROM orders) LIMIT 1)",
    "IN star subq": "SELECT id FROM orders WHERE code IN (SELECT * FROM (SELECT qty FROM orders))",
    "star subq on the left": "SELECT id FROM orders WHERE (SELECT * FROM (SELECT amount FROM orders) LIMIT 1) < code",
    "row = star subq": "SELECT id FROM orders o WHERE (o.code, o.id) = (SELECT * FROM (SELECT price, id FROM items) LIMIT 1)",
    "between star subq": "SELECT id FROM orders WHERE code BETWEEN (SELECT * FROM (SELECT MIN(amount) FROM orders)) AND 'Z'",
    "case star subq": "SELECT CASE code WHEN (SELECT * FROM (SELECT MAX(qty) FROM orders)) THEN 1 END AS m FROM orders",
}

VALID = {**VALID14, **VALID15}
WRONG = {**WRONG14, **WRONG15}


class ValidCorpus(unittest.TestCase):
    def test_every_valid_shape_passes(self):                                               # rc14-fail
        refused = {n: SP.run_on_fixture(q, TABLES, NUM, TEXT)[1] for n, q in VALID.items()
                   if SP.run_on_fixture(q, TABLES, NUM, TEXT)[0] is None}
        self.assertEqual(refused, {})
        self.assertGreaterEqual(len(VALID), 130)


class WrongCorpus(unittest.TestCase):
    def test_every_text_as_number_shape_is_refused(self):                                  # rc14-fail
        passed = {}
        for name, sql in WRONG.items():
            r = SP.run_on_fixture(sql, TABLES, NUM, TEXT)
            # rc19: a compound whose branches mix text and numbers is refused earlier, as deduplicated by UNION
            if r[0] is not None or ("orders.code" not in (r[1] or "") and "orders.odate" not in (r[1] or "")
                                    and "deduplicated by" not in (r[1] or "")):
                passed[name] = r
        self.assertEqual(passed, {})
        self.assertGreaterEqual(len(WRONG), 64)

    def test_every_star_subquery_in_a_comparison_is_refused(self):                         # rc14-fail
        passed = {}
        for name, sql in STAR15.items():
            r = SP.run_on_fixture(sql, TABLES, NUM, TEXT)
            if r[0] is not None or "SELECT * inside a subquery" not in (r[1] or "") or "list the columns" not in r[1]:
                passed[name] = r
        self.assertEqual(passed, {})


if __name__ == "__main__":
    unittest.main()
