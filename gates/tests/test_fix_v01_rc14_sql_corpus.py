"""rc14 (owner, final build): broad SQL sweep over typed fixtures. VALID: ordinary SQLite query shapes (joins of every
kind, nested and aliased joins, USING/NATURAL, subqueries in SELECT/FROM/WHERE, correlated subqueries, CTEs incl.
recursive ones and CTE column lists, window functions, CASE, COALESCE/IFNULL, parameterised CAST types, row values,
IN/EXISTS, GROUP BY/HAVING, compound selects, LIMIT/OFFSET, date functions, LIKE/GLOB, text functions on text columns):
each must pass the SQL check. WRONG: the same shapes using a declared text column that holds number-like codes as a
number (a wrong result: lexical order or text-to-number coercion): each must be refused naming the column.
replace() is left out: the pinned SELECT-only guard (item 7, P6) refuses it by design.
Synthetic in-memory tables only. Tests marked rc13-fail fail on rc13 (78674f1) and pass on rc14."""
from __future__ import annotations

import unittest

from gates import sql_preflight as SP


def _t(h, rows):
    return (h, [dict(zip(h, r)) for r in rows])


TABLES = {
    "orders": _t(["id", "cust", "amount", "qty", "code", "odate", "region"],
                 [["o1", "c1", "10", "2", "9", "2026-01-05", "N"], ["o2", "c1", "250.5", "1", "10", "2026-02-10", "S"],
                  ["o3", "c2", "7", "5", "010", "2026-02-11", "N"], ["o4", "c3", "99", "3", "A9", "2026-03-01", "E"]]),
    "customers": _t(["cust", "name", "tier", "limit_amt"],
                    [["c1", "Ann", "gold", "500"], ["c2", "Bob", "silver", "100"], ["c4", "Dee", "bronze", "50"]]),
    "items": _t(["id", "sku", "price"], [["o1", "s1", "5"], ["o1", "s2", "5"], ["o2", "s3", "250.5"], ["o3", "s1", "1.4"]]),
    "tree": _t(["node", "parent"], [["n1", ""], ["n2", "n1"], ["n3", "n2"]]),
}
NUM = ["orders.amount", "orders.qty", "customers.limit_amt", "items.price"]
TEXT = ["orders.id", "orders.cust", "orders.code", "orders.odate", "orders.region", "customers.cust", "customers.name",
        "customers.tier", "items.id", "items.sku", "tree.node", "tree.parent"]

VALID = {
    # joins
    "inner join": "SELECT o.id, c.name FROM orders o JOIN customers c ON c.cust = o.cust",
    "left join": "SELECT o.id, c.name FROM orders o LEFT JOIN customers c ON c.cust = o.cust",
    "left outer join": "SELECT o.id FROM orders o LEFT OUTER JOIN items i ON i.id = o.id WHERE i.sku IS NULL",
    "cross join": "SELECT o.id, c.cust FROM orders o CROSS JOIN customers c",
    "comma join": "SELECT o.id, c.tier FROM orders o, customers c WHERE o.cust = c.cust",
    "self join": "SELECT a.id, b.id FROM orders a JOIN orders b ON a.cust = b.cust AND a.id < b.id",
    "three-way join": "SELECT o.id, c.name, i.sku FROM orders o JOIN customers c ON c.cust = o.cust JOIN items i ON i.id = o.id",
    "join on numeric compare": "SELECT o.id FROM orders o JOIN customers c ON c.cust = o.cust AND o.amount < c.limit_amt",
    "using join": "SELECT id, sku FROM orders JOIN items USING (id)",
    "natural join": "SELECT id, sku, price FROM orders NATURAL JOIN items",
    "using star": "SELECT * FROM orders JOIN items USING (id)",
    "nested join": "SELECT o.id FROM orders o JOIN (items i JOIN orders p ON p.id = i.id) ON o.id = i.id",
    "nested aliased using star": "WITH w(id, sku, price) AS (SELECT * FROM (SELECT id FROM orders) AS a JOIN items USING (id)) SELECT id FROM w",
    "parenthesised join alias": ("WITH w(id, cust, amount, qty, code, odate, region, sku, price) AS "
                                 "(SELECT * FROM (orders JOIN items USING (id)) AS j) SELECT id, sku FROM w"),
    # subqueries
    "scalar subquery in select": "SELECT o.id, (SELECT c.name FROM customers c WHERE c.cust = o.cust) AS nm FROM orders o",
    "subquery in from": "SELECT s.cust, s.total FROM (SELECT cust, SUM(amount) AS total FROM orders GROUP BY cust) s",
    "subquery in where in": "SELECT id FROM orders WHERE cust IN (SELECT cust FROM customers WHERE tier = 'gold')",
    "subquery numeric compare": "SELECT id FROM orders WHERE amount > (SELECT AVG(amount) FROM orders)",
    "correlated subquery": "SELECT id FROM orders o WHERE amount > (SELECT AVG(amount) FROM orders p WHERE p.cust = o.cust)",
    "exists": "SELECT name FROM customers c WHERE EXISTS (SELECT 1 FROM orders o WHERE o.cust = c.cust)",
    "not exists": "SELECT name FROM customers c WHERE NOT EXISTS (SELECT 1 FROM orders o WHERE o.cust = c.cust)",
    "not in": "SELECT id FROM orders WHERE cust NOT IN (SELECT cust FROM customers)",
    # CTEs
    "cte": "WITH big AS (SELECT * FROM orders WHERE amount > 50) SELECT id FROM big",
    "cte column list": "WITH t(i, a) AS (SELECT id, amount FROM orders) SELECT i FROM t WHERE a > 8",
    "two ctes": "WITH a AS (SELECT cust FROM orders), b AS (SELECT cust FROM customers) SELECT cust FROM a INTERSECT SELECT cust FROM b",
    "recursive cte tree": ("WITH RECURSIVE anc(node, depth) AS (SELECT node, 0 FROM tree WHERE parent = '' UNION ALL "
                           "SELECT t.node, a.depth + 1 FROM tree t JOIN anc a ON t.parent = a.node) SELECT node, depth FROM anc"),
    "recursive counter": "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n WHERE x < 5) SELECT x FROM n",
    # windows
    "row_number": "SELECT id, ROW_NUMBER() OVER (PARTITION BY cust ORDER BY amount DESC) AS rn FROM orders",
    "running sum": "SELECT id, SUM(amount) OVER (ORDER BY odate ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS run FROM orders",
    "rank by text": "SELECT id, RANK() OVER (ORDER BY code) AS r FROM orders",
    "lag": "SELECT id, LAG(amount, 1, 0) OVER (ORDER BY odate) AS prev FROM orders",
    "named window": "SELECT id, AVG(amount) OVER w AS av FROM orders WINDOW w AS (PARTITION BY region)",
    "first_value text": "SELECT id, FIRST_VALUE(code) OVER (PARTITION BY cust ORDER BY odate) AS fc FROM orders",
    "filter clause": "SELECT cust, COUNT(*) FILTER (WHERE amount > 50) AS big FROM orders GROUP BY cust",
    # CASE / COALESCE
    "case searched": "SELECT id, CASE WHEN amount >= 100 THEN 'big' WHEN amount >= 10 THEN 'mid' ELSE 'small' END AS band FROM orders",
    "case simple text": "SELECT id, CASE region WHEN 'N' THEN 'north' ELSE 'other' END AS r FROM orders",
    "coalesce": "SELECT o.id, COALESCE(c.name, 'unknown') AS nm FROM orders o LEFT JOIN customers c ON c.cust = o.cust",
    "ifnull numeric": "SELECT o.id, IFNULL(c.limit_amt, 0) + 1 AS lim FROM orders o LEFT JOIN customers c ON c.cust = o.cust",
    "nullif": "SELECT id, NULLIF(region, 'N') AS r FROM orders",
    "iif": "SELECT id, IIF(amount > 50, 'y', 'n') AS big FROM orders",
    # CAST
    "cast decimal": "SELECT id, CAST(amount AS DECIMAL(10,2)) AS a FROM orders",
    "cast varchar": "SELECT id, CAST(code AS VARCHAR(20)) AS c FROM orders",
    "cast numeric to text compare": "SELECT id FROM orders WHERE code > CAST(qty AS TEXT)",
    "cast integer of numeric": "SELECT id, CAST(amount AS INTEGER) AS a FROM orders",
    # row values
    "row in values": "SELECT id FROM orders WHERE (cust, region) IN (VALUES ('c1', 'N'), ('c2', 'N'))",
    "row in subquery": "SELECT id FROM orders WHERE (id, cust) IN (SELECT id, cust FROM orders WHERE amount > 8)",
    "row equals subquery": "SELECT id FROM orders WHERE (cust, region) = (SELECT cust, region FROM orders WHERE id = 'o1')",
    "row compare text": "SELECT id FROM orders WHERE (cust, odate) > ('c1', '2026-02-01')",
    "row compare numeric": "SELECT id FROM orders WHERE (amount, qty) > (9, 1)",
    # IN lists
    "in text list": "SELECT id FROM orders WHERE region IN ('N', 'S')",
    "in numeric list": "SELECT id FROM orders WHERE qty IN (1, 2)",
    "between numeric": "SELECT id FROM orders WHERE amount BETWEEN 5 AND 100",
    "between text dates": "SELECT id FROM orders WHERE odate BETWEEN '2026-02-01' AND '2026-02-28'",
    # grouping
    "group by having": "SELECT cust, SUM(amount) AS total FROM orders GROUP BY cust HAVING SUM(amount) > 20",
    "group by count": "SELECT region, COUNT(*) AS n FROM orders GROUP BY region HAVING COUNT(*) > 1",
    "group by min text": "SELECT cust, MIN(code) AS mc, MAX(odate) AS last FROM orders GROUP BY cust",
    "group_concat": "SELECT cust, GROUP_CONCAT(id, ',') AS ids FROM orders GROUP BY cust",
    "distinct": "SELECT DISTINCT region FROM orders",
    "count distinct": "SELECT COUNT(DISTINCT cust) AS n FROM orders",
    "group by alias order": "SELECT cust AS k, SUM(qty) AS q FROM orders GROUP BY k ORDER BY q DESC",
    # compound
    "union": "SELECT cust FROM orders UNION SELECT cust FROM customers",
    "union all": "SELECT id FROM orders UNION ALL SELECT id FROM items",
    "intersect": "SELECT cust FROM orders INTERSECT SELECT cust FROM customers",
    "except": "SELECT cust FROM orders EXCEPT SELECT cust FROM customers",
    "compound order limit": "SELECT id, amount FROM orders UNION SELECT id, price FROM items ORDER BY amount DESC LIMIT 3",   # rc19
    # limit / order
    "limit offset": "SELECT id FROM orders ORDER BY amount DESC LIMIT 2 OFFSET 1",
    "order by text": "SELECT id FROM orders ORDER BY code, odate DESC",
    "order by expression": "SELECT id FROM orders ORDER BY amount * qty DESC",
    # dates
    "date compare": "SELECT id FROM orders WHERE odate >= date('2026-02-01')",
    "date arithmetic": "SELECT id, date(odate, '+7 days') AS due FROM orders",
    "strftime month": "SELECT strftime('%Y-%m', odate) AS m, SUM(amount) AS s FROM orders GROUP BY m",
    "julianday diff": "SELECT id, julianday('2026-03-31') - julianday(odate) AS age FROM orders",
    "date vs text function": "SELECT id FROM orders WHERE odate < datetime('2026-03-01 00:00:00')",
    # LIKE / GLOB / text
    "like": "SELECT id FROM orders WHERE code LIKE '0%'",
    "glob": "SELECT id FROM orders WHERE code GLOB '[0-9]*'",
    "not like escape": "SELECT name FROM customers WHERE name NOT LIKE 'A\\_%' ESCAPE '\\'",
    "upper lower": "SELECT UPPER(name) AS u, LOWER(tier) AS l FROM customers",
    "substr trim": "SELECT SUBSTR(code, 1, 2) AS p, TRIM(region) AS r FROM orders",
    "concat labels": "SELECT name || '-' || tier AS label FROM customers",
    "length of text": "SELECT id FROM orders WHERE LENGTH(code) = 3",
    "instr": "SELECT id FROM orders WHERE INSTR(odate, '-02-') > 0",
    "printf text": "SELECT printf('%s/%s', cust, code) AS k FROM orders",
    "printf number": "SELECT printf('%.2f', amount) AS a FROM orders",
    "text ordering vs text column": "SELECT o.id FROM orders o JOIN customers c ON c.cust = o.cust WHERE o.code > c.tier",
    "upper ordering": "SELECT id FROM orders WHERE UPPER(code) > 'M'",
    "concat ordering vs number cast": "SELECT id FROM orders WHERE code || '' > CAST(qty AS TEXT)",
    # rc20 (review recheck v19, N1): COLLATE is refused anywhere; the valid shape is its lower() repair
    "collate": "SELECT name FROM customers ORDER BY lower(name)",
    "is not null text": "SELECT id FROM orders WHERE code IS NOT NULL AND code <> ''",
    "json_each": "SELECT o.id, j.value FROM orders o, json_each('[1,2]') j",
    "values standalone": "SELECT column1 FROM (VALUES ('a'), ('b'))",
    "abs of numeric": "SELECT id, ABS(amount - 50) AS d FROM orders",
    "round avg": "SELECT cust, ROUND(AVG(amount), 2) AS av FROM orders GROUP BY cust",
    "text equals numeric literal (compared as text)": "SELECT id FROM orders WHERE code = 10",
    "text in numeric literals (compared as text)": "SELECT id FROM orders WHERE code IN (9, 10)",
    "text equals number turned into text": "SELECT id FROM orders WHERE code = CAST(qty AS TEXT)",
    "text join text": "SELECT o.id FROM orders o JOIN items i ON i.id = o.id AND i.sku <> o.code",
    "numeric in subquery numeric": "SELECT id FROM orders WHERE amount IN (SELECT price FROM items)",
}

# rc16 (review recheck v15, SQL N1), owner ruling: a declared text column compared with anything not provably text is refused, so the
# two number-literal shapes below (SQLite compares them as text, but a number literal is not provably text) move out of
# VALID; test_fix_v01_rc16_sql_corpus.py asserts they are refused naming the quoted-literal repair.
RC16_NOW_REFUSED = {k: VALID.pop(k) for k in ("text equals numeric literal (compared as text)",
                                              "text in numeric literals (compared as text)")}

WRONG = {
    "compare with number": "SELECT id FROM orders WHERE code > 5",
    "equal number in join on": "SELECT o.id FROM orders o JOIN customers c ON c.cust = o.cust AND o.code > c.limit_amt",
    "arithmetic": "SELECT id, code + 1 AS c FROM orders",
    "sum": "SELECT cust, SUM(code) AS s FROM orders GROUP BY cust",
    "avg having": "SELECT cust FROM orders GROUP BY cust HAVING AVG(code) > 3",
    "cast to integer": "SELECT id, CAST(code AS INTEGER) AS c FROM orders",
    "cast to decimal": "SELECT id, CAST(code AS DECIMAL(10,2)) AS c FROM orders",
    "order by arithmetic": "SELECT id FROM orders ORDER BY code + 0",
    "between numbers": "SELECT id FROM orders WHERE code BETWEEN 1 AND 50",
    "window sum": "SELECT id, SUM(code) OVER (PARTITION BY cust) AS s FROM orders",
    "window order arithmetic": "SELECT id, RANK() OVER (ORDER BY code * 1) AS r FROM orders",
    "case when number": "SELECT id, CASE WHEN code > 3 THEN 'y' END AS f FROM orders",
    "coalesce arithmetic": "SELECT id, COALESCE(code, 0) + 1 AS c FROM orders",
    "ifnull compare": "SELECT id FROM orders WHERE IFNULL(code, 0) > 2",
    "scalar subquery max arithmetic": "SELECT id, (SELECT MAX(code) FROM orders) - 1 AS m FROM orders",
    "subquery in from then compare": "SELECT s.c FROM (SELECT code AS c FROM orders) s WHERE s.c > 9",
    "cte column list compare": "WITH t(k) AS (SELECT code FROM orders) SELECT k FROM t WHERE k < 20",
    "correlated subquery": "SELECT id FROM orders o WHERE code > (SELECT AVG(amount) FROM orders p WHERE p.cust = o.cust)",
    "in subquery numeric": "SELECT id FROM orders WHERE code IN (SELECT amount FROM orders)",
    "exists with compare": "SELECT name FROM customers c WHERE EXISTS (SELECT 1 FROM orders o WHERE o.cust = c.cust AND o.code > 5)",
    "row value compare": "SELECT id FROM orders WHERE (code, qty) > (5, 1)",
    "row equals subquery numeric": "SELECT id FROM orders WHERE (code, cust) = (SELECT amount, cust FROM orders WHERE id = 'o1')",
    "union branch arithmetic": "SELECT code * 2 AS d FROM orders UNION SELECT price FROM items",
    "recursive cte arithmetic": "WITH RECURSIVE n(x) AS (SELECT code FROM orders UNION ALL SELECT x + 1 FROM n WHERE x < 20) SELECT x FROM n",
    "using join compare": "SELECT id FROM orders JOIN items USING (id) WHERE code > price",
    "nested aliased join compare": "SELECT j.code FROM (orders JOIN items USING (id)) AS j WHERE j.code > 3",
    "abs": "SELECT id, ABS(code) AS a FROM orders",
    "round": "SELECT id, ROUND(code, 1) AS r FROM orders",
    "unary minus": "SELECT id, -code AS n FROM orders",
    "truth value": "SELECT id FROM orders WHERE code",
    "printf %d": "SELECT printf('%d', code) AS d FROM orders",
    "date modifier from code": "SELECT id FROM orders WHERE odate - 1 > 0",
    "like after arithmetic": "SELECT id FROM orders WHERE code + 0 LIKE '1%'",
    "max then arithmetic in having": "SELECT cust FROM orders GROUP BY cust HAVING MAX(code) + 0 > 9",
    "limit by code": "SELECT id FROM orders WHERE code > qty",
    "total": "SELECT TOTAL(code) AS t FROM orders",
    "nested case arithmetic": "SELECT id, CASE region WHEN 'N' THEN code / 2 ELSE 0 END AS h FROM orders",
    "filter numeric": "SELECT COUNT(*) FILTER (WHERE code > 5) AS n FROM orders",
    "cast real then compare": "SELECT id FROM orders WHERE CAST(code AS REAL) > 9.5",
    "between column bounds": "SELECT id FROM orders WHERE code BETWEEN qty AND amount",
    "equality with number column": "SELECT id FROM orders WHERE code = amount",
    "join on number column": "SELECT o.id FROM orders o JOIN items i ON o.code = i.price",
    "in list of number columns": "SELECT id FROM orders WHERE code IN (amount, qty)",
    "number in subquery of text": "SELECT id FROM orders WHERE amount IN (SELECT code FROM orders)",
    "equality with numeric cast": "SELECT id FROM orders WHERE code = CAST(qty AS INTEGER)",
}


class ValidCorpus(unittest.TestCase):
    def test_every_valid_shape_passes(self):                                               # rc13-fail
        refused = {}
        for name, sql in VALID.items():
            r = SP.run_on_fixture(sql, TABLES, NUM, TEXT)
            if r[0] is None:
                refused[name] = r[1]
        self.assertEqual(refused, {})
        self.assertGreaterEqual(len(VALID), 60)


class WrongCorpus(unittest.TestCase):
    def test_every_text_as_number_shape_is_refused(self):                                  # rc13-fail
        passed = {}
        for name, sql in WRONG.items():
            r = SP.run_on_fixture(sql, TABLES, NUM, TEXT)
            if r[0] is not None or "orders.code" not in (r[1] or "") and "orders.odate" not in (r[1] or ""):
                passed[name] = r
        self.assertEqual(passed, {})
        self.assertGreaterEqual(len(WRONG), 40)


if __name__ == "__main__":
    unittest.main()
