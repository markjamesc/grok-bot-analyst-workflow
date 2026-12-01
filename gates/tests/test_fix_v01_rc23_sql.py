"""rc23: realistic wrong-result twins and controls, on synthetic in-memory rows."""
import sqlite3
import unittest

from gates import sql_preflight as SP

H = ['code', 'amount', 'id', 'start_date', 'duration', 'region']
ROWS = [dict(zip(H, row)) for row in [
    ['A', '5', '1', '2024-01-30', '3', 'N'],
    ['a', None, '2', '2024-02-01', '1', 'S'],
    ['B', '0', '3', '2024-02-02', '2', 'N'],
    ['', '7', '4', '2024-02-03', '1', 'S'],
]]
NUM = ['o.amount', 'o.duration']
TXT = ['o.code', 'o.id', 'o.start_date', 'o.region']


def run(q):
    return SP.run_on_fixture_flags(q, {'o': (H, ROWS)}, NUM, TXT)


def reference(q):
    con = sqlite3.connect(':memory:')
    try:
        con.execute('CREATE TABLE o(code TEXT, amount NUMERIC, id TEXT, start_date TEXT, duration NUMERIC, region TEXT)')
        con.executemany('INSERT INTO o VALUES (?,?,?,?,?,?)', [[None if r[c] == "" else r[c] for c in H] for r in ROWS])
        return con.execute(q).fetchall()
    finally:
        con.close()


class SqlTwins(unittest.TestCase):
    def passes(self, q, codes=()):
        h, rows, flags = run(q)
        self.assertIsNotNone(h, rows)
        self.assertEqual({f.split(':')[0].removeprefix('FLAG ') for f in flags}, set(codes))
        return list(map(tuple, rows))

    def refused(self, q):
        h, problem, _ = run(q)
        self.assertIsNone(h, q)
        self.assertTrue(problem)
        return problem

    def test_gap1_recursive_nights_control(self):  # rc22-fail
        q = ("WITH RECURSIVE n(id, region, night, stop) AS ("
             "SELECT id, region, date(start_date), date(start_date, '+3 days') FROM o UNION ALL "
             "SELECT id, region, date(night, '+1 day'), stop FROM n WHERE date(night, '+1 day') < stop) "
             "SELECT region, night, count(*) AS k FROM n GROUP BY region, night ORDER BY region, night")
        self.assertEqual(self.passes(q), reference(q))
        self.assertEqual(sum(r[2] for r in self.passes(q)), 12)

    def test_gap1_recursive_mixed_twin_refused(self):
        q = ("WITH RECURSIVE n(id, v, k) AS (SELECT id, code, 0 FROM o UNION ALL "
             "SELECT id, length(v), k + 1 FROM n WHERE k < 2) SELECT sum(v) AS s FROM n")
        self.refused(q)

    def test_gap1_nonsettling_origins_still_refused(self):
        q = ("WITH RECURSIVE n(a,b,c,d,e,f,g,h,k) AS (SELECT code,id,region,start_date,'e','f','g','h',0 FROM o "
             "UNION ALL SELECT b,c,d,e,f,g,h,a,k+1 FROM n WHERE k<2) SELECT a FROM n")
        self.assertIn('do not settle', self.refused(q))

    def test_gap2_numeric_date_parts_control(self):  # rc22-fail
        for q in (
            "SELECT id, CAST(strftime('%Y', start_date) AS INTEGER) AS y FROM o",
            "SELECT id, strftime('%Y', start_date) + 1 AS y FROM o",
            "WITH s AS (SELECT strftime('%Y', '2024-01-01') AS y) SELECT y + 1 AS ny FROM s",
            "WITH s AS (SELECT CAST(strftime('%Y', '2024-01-01') AS INTEGER) AS y) SELECT y + 1 AS ny FROM s",
        ):
            with self.subTest(q=q):
                self.assertEqual(self.passes(q), reference(q))
        q = 'SELECT id, CAST(substr(start_date, 1, 4) AS INTEGER) AS y FROM o'
        self.assertEqual(self.passes(q, ['explicit-text-cast']), reference(q))

    def test_gap2_explicit_truncation_twin_flagged(self):  # rc22-fail
        wrong = "SELECT id, CAST(strftime('%Y-%m', start_date) AS INTEGER) AS ym FROM o"
        right = "SELECT id, CAST(strftime('%Y%m', start_date) AS INTEGER) AS ym FROM o"
        self.assertNotEqual(self.passes(wrong, ['explicit-text-cast']), self.passes(right))

    def test_gap2_implicit_text_and_declared_text_twins_refused(self):
        for q in ("SELECT strftime('%Y-%m', start_date) + 0 AS ym FROM o",
                  'SELECT upper(code) + 0 AS c FROM o', 'SELECT CAST(code AS INTEGER) AS c FROM o'):
            with self.subTest(q=q):
                self.refused(q)

    def test_gap4_order_alias_twin_and_control(self):  # rc22-fail
        wrong = 'SELECT lower(code) AS code FROM o ORDER BY code LIMIT 3'
        right = 'SELECT lower(code) AS code_out FROM o ORDER BY code LIMIT 3'
        self.assertNotEqual(self.passes(wrong, ['alias-order']), self.passes(right))
        intended = 'SELECT lower(code) AS code_out FROM o ORDER BY lower(code) LIMIT 3'
        self.assertEqual(self.passes(wrong, ['alias-order']), self.passes(intended))

    def test_gap4_group_alias_twin_refused_and_repaired(self):
        self.refused('SELECT lower(code) AS code, count(*) AS n FROM o GROUP BY code')
        q = 'SELECT lower(code) AS code_out, count(*) AS n FROM o GROUP BY lower(code)'
        self.assertEqual(self.passes(q), reference(q))

    def test_gap5_literal_text_cast_twin_refused(self):  # rc22-fail
        wrong = ("WITH w AS (SELECT CASE WHEN code = 'A' THEN 'amount' END AS v FROM o) "
                 'SELECT sum(CAST(v AS REAL)) AS s FROM w')
        right = wrong.replace("THEN 'amount'", 'THEN amount')
        self.refused(wrong)
        self.assertNotEqual(reference(wrong), self.passes(right))

    def test_gap5_numeric_and_text_cast_controls(self):
        q = "WITH w AS (SELECT CASE WHEN code = 'A' THEN '5' END AS v FROM o) SELECT sum(CAST(v AS REAL)) AS s FROM w"
        self.assertEqual(self.passes(q), [(5.0,)])
        q = "WITH w AS (SELECT 'amount' AS v FROM o) SELECT CAST(v AS TEXT) AS t FROM w"
        self.assertEqual(self.passes(q), reference(q))

    def test_gap6_quoted_count_twins_refused(self):  # rc22-fail
        for wrong, right in (("SELECT count('amount') AS n FROM o", 'SELECT count(amount) AS n FROM o'),
                             ("SELECT count(NULLIF('code', '')) AS n FROM o", "SELECT count(NULLIF(code, '')) AS n FROM o")):
            with self.subTest(q=wrong):
                self.refused(wrong)
                self.assertNotEqual(reference(wrong), self.passes(right))

    def test_gap6_row_count_controls(self):
        self.assertEqual(self.passes('SELECT count(*) AS n FROM o'), [(4,)])
        self.assertEqual(self.passes('SELECT count(1) AS n FROM o', ['literal-aggregate']), [(4,)])

    def test_cosmetic_exponent_literal_control(self):  # rc22-fail
        for literal in ('1e3', '1E+3', '-2e-2'):
            q = f"SELECT amount * CAST('{literal}' AS REAL) AS r FROM o"
            self.assertEqual(self.passes(q, ['column-free-cast']), reference(f'SELECT amount * {literal} AS r FROM o'))
        q = "SELECT amount * '1e3' AS r FROM o"
        self.assertEqual(self.passes(q, ['quoted-number']), reference('SELECT amount * 1000 AS r FROM o'))

    def test_cosmetic_exponent_mistake_twin_refused(self):
        for literal in ('rate', '1e', '1e3units'):
            self.refused(f"SELECT amount * CAST('{literal}' AS REAL) AS r FROM o")
