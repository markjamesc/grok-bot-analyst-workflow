"""rc24: numeric date-text properties survive derived columns; other text stays refused.

rc24.1 (owner ruling of 2026-12-02, 03:15 CT, KL-S1): a comparison of numeric date text with a number is refused.
These controls keep arithmetic and explicit CAST; the comparison twins live in test_fix_v01_rc24_1_sql.py.
"""
import unittest
from gates.tests.test_fix_v01_rc23_sql import run, reference


class NumericDateText(unittest.TestCase):
    def passes(self, query):
        header, rows, flags = run(query)
        self.assertIsNotNone(header, rows)
        self.assertEqual(flags, [])
        self.assertEqual(list(map(tuple, rows)), reference(query))

    def test_cte_arithmetic_cast_comparison_controls(self):  # rc23-fail
        for expr in ('y + 1', 'CAST(y AS INTEGER) + 1', 'CAST(y AS INTEGER) > 2023', 'CAST(y AS INTEGER) = 2024'):
            self.passes("WITH s AS (SELECT strftime('%Y', start_date) AS y FROM o) SELECT " + expr + " AS ny FROM s")

    def test_subquery_controls(self):  # rc23-fail
        for expr in ('s.y + 1', 'CAST(s.y AS INTEGER)', 'CAST(s.y AS INTEGER) > 2023'):
            self.passes("SELECT " + expr + " AS ny FROM (SELECT strftime('%Y', start_date) AS y FROM o) AS s")

    def test_renamed_nested_cte_controls(self):  # rc23-fail
        self.passes("WITH s(y) AS (SELECT strftime('%Y', start_date) FROM o), t AS (SELECT y AS yr FROM s) SELECT yr + 1 AS ny FROM t")

    def test_text_date_twins_refused(self):
        for expr in ("strftime('%Y-%m', start_date)", 'substr(start_date,1,4)'):
            for query in (f'WITH s AS (SELECT {expr} AS y FROM o) SELECT y + 1 AS ny FROM s',
                          f'SELECT y + 1 AS ny FROM (SELECT {expr} AS y FROM o)'):
                header, problem, _ = run(query)
                self.assertIsNone(header)
                self.assertTrue(problem)

    def test_mixed_compound_cannot_inherit_numeric_property(self):
        query = "WITH s AS (SELECT strftime('%Y', start_date) AS y FROM o UNION ALL SELECT substr(start_date,1,4) FROM o) SELECT y+1 AS ny FROM s"
        self.assertIsNone(run(query)[0])

    def test_explicit_other_text_cast_stays_flagged(self):
        query = "WITH s AS (SELECT substr(start_date,1,4) AS y FROM o) SELECT CAST(y AS INTEGER) AS ny FROM s"
        header, rows, flags = run(query)
        self.assertIsNotNone(header, rows)
        self.assertTrue(any('explicit-text-cast' in f for f in flags))
