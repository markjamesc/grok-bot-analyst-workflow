"""rc24.1 (owner ruling of 2026-12-02, 03:15 CT, KL-S1): a numeric strftime date part compared with a number is
refused (SQLite compares that text with a number by storage class: text is greater than every number). Arithmetic and
an explicit CAST(... AS INTEGER) still pass. Tests marked rc24-fail fail on rc24 (06e5dc1)."""
import unittest

from gates.tests.test_fix_v01_rc23_sql import run, reference


MSG = "CAST(strftime"


class DatePartComparison(unittest.TestCase):
    def refused(self, query):
        header, problem, flags = run(query)
        self.assertIsNone(header, problem)
        self.assertIn(MSG, problem or "")

    def passes(self, query):
        header, rows, flags = run(query)
        self.assertIsNotNone(header, rows)
        self.assertEqual(flags, [])
        self.assertEqual(list(map(tuple, rows)), reference(query))

    def test_kl_s1_shapes_refused_direct_cte_subquery(self):  # rc24-fail
        for op, rhs in ((">", "2023"), ("=", "2024")):
            for query in (
                f"SELECT id FROM o WHERE strftime('%Y', start_date) {op} {rhs}",
                f"WITH s AS (SELECT strftime('%Y', start_date) AS y FROM o) SELECT y FROM s WHERE y {op} {rhs}",
                f"SELECT y FROM (SELECT strftime('%Y', start_date) AS y FROM o) WHERE y {op} {rhs}",
            ):
                with self.subTest(query=query):
                    self.refused(query)

    def test_kl_s1_in_and_between_refused(self):  # rc24-fail
        for query in (
            "SELECT id FROM o WHERE strftime('%Y', start_date) IN (2024)",
            "SELECT id FROM o WHERE strftime('%Y', start_date) BETWEEN 2023 AND 2025",
            "WITH s AS (SELECT strftime('%Y', start_date) AS y FROM o) SELECT y FROM s WHERE y IN (2024)",
            "SELECT y FROM (SELECT strftime('%Y', start_date) AS y FROM o) WHERE y BETWEEN 2023 AND 2025",
        ):
            with self.subTest(query=query):
                self.refused(query)

    def test_cast_comparisons_and_arithmetic_still_pass(self):
        for query in (
            "SELECT id FROM o WHERE CAST(strftime('%Y', start_date) AS INTEGER) > 2023",
            "SELECT id FROM o WHERE CAST(strftime('%Y', start_date) AS INTEGER) = 2024",
            "WITH s AS (SELECT strftime('%Y', start_date) AS y FROM o) SELECT CAST(y AS INTEGER) + 1 AS ny FROM s",
            "WITH s AS (SELECT strftime('%Y', start_date) AS y FROM o) SELECT y + 1 AS ny FROM s",
            "SELECT CAST(y AS INTEGER) > 2023 AS r FROM (SELECT strftime('%Y', start_date) AS y FROM o)",
            "SELECT id FROM o WHERE CAST(strftime('%Y', start_date) AS INTEGER) IN (2024)",
            "SELECT id FROM o WHERE CAST(strftime('%Y', start_date) AS INTEGER) BETWEEN 2023 AND 2025",
        ):
            with self.subTest(query=query):
                self.passes(query)
