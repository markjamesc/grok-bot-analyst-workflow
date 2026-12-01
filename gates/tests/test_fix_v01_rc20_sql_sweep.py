"""rc20 (review recheck v19, SQL N1 / N4 / N5; owner ruling of 2026-11-30, 9:40 PM CT: for every real (a) refuse the
whole construct family with a named repair, and generate the sibling forms): generated sweeps. Each expected outcome is
computed here from the rule, not from the gate.

- CONSTANT TERMS: a query or compound ORDER BY / GROUP BY term that names no column (+1, -1, 1 + 0, CAST(1 AS INTEGER),
  'x', NULL, random(), abs(-1), (SELECT 1)) is refused; SQLite reads a signed integer as a position (shown here).
- COLLATE: every collation at every site (output column, comparison, ORDER BY, GROUP BY, join key) is refused; the
  lower() repair with its own alias passes; an alias that is the same bare column passes.
- COLUMN-FREE VALUES: a CAST of any value that names no column (NULL excepted), an aggregate over any value that names
  no column, and column-free text at every number site are refused; column-free numbers (julianday('2026-01-01'),
  abs(-2)) at number sites, CAST(count(*) ...) and CAST(NULL ...) pass.
- DATE REPAIRS: every date function x every time-value modifier x extra modifiers is refused, and the exact call the
  message names, run in SQLite, returns what the refused call returned on epoch-second / Julian-day data, and passes
  the gate.
Tests marked rc19-fail fail on rc19 (3d16655) and pass on rc20."""
from __future__ import annotations

import re
import sqlite3
import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import sql_preflight as SP


def _t(h, rows):
    return (h, [dict(zip(h, r)) for r in rows])


ROWS = [["a", "x", "10", "1700000000", "2460263.5"], ["b", "X", "3", "1700086399", "2460000.25"],
        ["c", "y", "", "1600000000", "2459000.75"]]
T = {"o": _t(["id", "code", "amount", "seconds", "jd"], ROWS)}
NUM, TXT = ["o.amount", "o.seconds", "o.jd"], ["o.id", "o.code"]


def run(q):
    return R22.sql_run(q, T, NUM, TXT)


def sqlite_rows(q):
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE o (id TEXT, code TEXT, amount NUMERIC, seconds NUMERIC, jd NUMERIC)")
    c.executemany("INSERT INTO o VALUES (?,?,?,?,?)", [[r[0], r[1], r[2] or None, r[3], r[4]] for r in ROWS])
    try:
        return [tuple(r) for r in c.execute(q)]
    finally:
        c.close()


def _rc22_in_flags(q, phrase):
    """rc22 (REFUSE and FLAG): the query is still stopped (another refusal, or SQLite itself refuses to run it) and the
    expected message is still emitted, as a named flag of the same query"""
    from gates import sql_preflight as _SP
    _h, _p, fl = _SP.run_on_fixture_flags(q, T, NUM, TXT)
    return any(x in f for f in fl for x in (phrase if isinstance(phrase, tuple) else (phrase,)))


class _Sweep(unittest.TestCase):
    def sweep(self, cases):
        bad = []
        for q, refuse, phrase in cases:
            h, p = run(q)
            if refuse and h is not None:
                bad.append(("passed", q))
            elif refuse and phrase and not _rc22_in_flags(q, phrase) and phrase not in (p or ""):
                bad.append(("wrong message", q, (p or "")[:200]))
            elif not refuse and h is None:
                bad.append(("refused", q, (p or "")[:200]))
        return bad


CONSTANTS = ["+1", "-1", "+2", "1 + 0", "2 * 1", "CAST(1 AS INTEGER)", "'x'", "NULL", "random()", "abs(-1)",
             "(SELECT 1)", "(+1)", "length('ab')"]
TERM_SITES = ["SELECT id, amount FROM o ORDER BY {t}", "SELECT id, amount FROM o ORDER BY id, {t}",
              "SELECT id, count(*) AS n FROM o GROUP BY {t}",
              "SELECT id, amount FROM o UNION SELECT id, amount FROM o ORDER BY {t}",
              "WITH w AS (SELECT id FROM o ORDER BY {t}) SELECT id FROM w"]


class ConstantTerms(_Sweep):
    def test_sqlite_reads_a_signed_integer_as_a_position(self):
        self.assertEqual(sqlite_rows("SELECT coalesce(amount, '0') AS v FROM o ORDER BY +1"),
                         sqlite_rows("SELECT coalesce(amount, '0') AS v FROM o ORDER BY 1"))

    def test_constant_terms_refused(self):                                                # rc19-fail
        cases = [(s.format(t=c), True, "names no column") for c in CONSTANTS for s in TERM_SITES
                 if not (c == "-1" and "UNION" in s)]
        self.assertEqual(self.sweep(cases), [])

    def test_controls_columns_aggregates_windows(self):
        cases = [("SELECT id, amount FROM o ORDER BY amount + 0", False, None),
                 ("SELECT id, count(*) AS n FROM o GROUP BY id ORDER BY count(*) DESC", False, None),
                 ("SELECT id, count(*) AS n FROM o GROUP BY id ORDER BY n", False, None),
                 ("SELECT id, row_number() OVER (ORDER BY +1) AS r FROM o ORDER BY id", False, None),
                 ("SELECT id FROM o ORDER BY abs(amount)", False, None)]
        self.assertEqual(self.sweep(cases), [])

    def test_a_column_inside_a_case_arm_names_a_column(self):                     # rc19-fail
        # rc20: the column walk enters CASE arms, so a CASE that reads a column is judged by its type, not as a constant
        for site in ("SELECT id FROM o ORDER BY {x}", "SELECT count(*) AS n FROM o GROUP BY {x}"):
            h, p = run(site.format(x="CASE WHEN amount > 1 THEN amount ELSE 'n' END"))
            self.assertIsNone(h)
            self.assertIn("can be text or a number", p)
            self.assertNotIn("names no column", p)
            self.assertIsNotNone(run(site.format(x="CASE WHEN amount > 1 THEN 1 ELSE 0 END"))[0])
            h, p = run(site.format(x="CASE WHEN 1 THEN 'a' ELSE 'b' END"))
            self.assertIsNone(h)
            self.assertIn("names no column", p)


COLLATIONS = ["NOCASE", "BINARY", "RTRIM"]
COLLATE_SITES = ["SELECT code COLLATE {c} AS k FROM o", "SELECT id FROM o WHERE code COLLATE {c} = 'x'",
                 "SELECT id FROM o WHERE code = 'x' COLLATE {c}", "SELECT id FROM o ORDER BY code COLLATE {c}",
                 "SELECT count(*) AS n FROM o GROUP BY code COLLATE {c}",
                 "SELECT code COLLATE {c} AS code, count(*) AS n FROM o GROUP BY code",
                 "SELECT a.id FROM o a JOIN o b ON a.code COLLATE {c} = b.code",
                 "SELECT id FROM o WHERE code IN ('x' COLLATE {c})"]


class Collate(_Sweep):
    def test_the_wrong_result_twin(self):
        # the v19 shape groups x and X apart although the alias says NOCASE
        self.assertEqual(len(sqlite_rows("SELECT code COLLATE NOCASE AS code, count(*) FROM o GROUP BY code")), 3)

    def test_collate_refused_everywhere(self):                                            # rc19-fail
        cases = [(s.format(c=c), True, "COLLATE is not accepted") for c in COLLATIONS for s in COLLATE_SITES]
        self.assertEqual(self.sweep(cases), [])

    def test_controls_lower_repair_and_same_column_alias(self):
        cases = [("SELECT lower(code) AS code_k, count(*) AS n FROM o GROUP BY code_k", False, None),
                 ("SELECT id FROM o WHERE lower(code) = 'x'", False, None),
                 ("SELECT code AS code FROM o ORDER BY code", False, None),
                 ("SELECT (code) AS code FROM o ORDER BY code", False, None),
                 ("SELECT o.code AS code FROM o ORDER BY code", False, None)]
        self.assertEqual(self.sweep(cases), [])
        self.assertEqual(len(sqlite_rows("SELECT lower(code) AS code_k, count(*) FROM o GROUP BY code_k")), 2)


FREE_VALUES = ["'amount'", "'5'", "5", "2.5", "trim('amount')", "upper('2')", "'1' || '0'", "1 + 0", "abs(-2)",
               "(SELECT 1)", "julianday('2026-01-01')", "x'41'"]
CAST_TYPES = ["REAL", "INTEGER", "NUMERIC", "TEXT", "BLOB"]
AGGS = ["sum", "avg", "total", "count", "min", "max", "group_concat"]
FREE_TEXT = ["trim('amount')", "upper('2')", "'1' || '0'", "substr('12', 1)", "replace('3', 'x', '')",
             "printf('%d', 2)", "lower('5')"]
FREE_NUM = ["julianday('2026-01-01')", "abs(-2)", "length('ab')", "2"]
NUMBER_SITES = ["SELECT amount + {x} AS v FROM o", "SELECT abs({x}) AS v FROM o", "SELECT id FROM o LIMIT {x}",
                "SELECT substr(code, {x}) AS v FROM o", "SELECT printf('%d', {x}) AS v FROM o",
                "SELECT round(amount, {x}) AS v FROM o", "SELECT -({x}) AS v FROM o"]


class ColumnFree(_Sweep):
    def test_the_wrong_result_twins(self):
        self.assertEqual(sqlite_rows("SELECT sum(CAST('amount' AS REAL)) FROM o"), [(0.0,)])
        self.assertEqual(sqlite_rows("SELECT sum(trim('amount')) FROM o"), [(0.0,)])

    def test_cast_of_a_column_free_value_refused(self):                                   # rc19-fail
        # rc22 (review recheck v21, N6): a CAST of numbers only gives exactly those numbers and passes; its wrong twin
        # (CAST(5 AS REAL) where CAST(amount AS REAL) was meant) is caught by the comparison
        # (test_fix_v01_rc22_flags.WrongResultTwins.test_numeric_cast)
        num = {"5", "2.5", "1 + 0", "abs(-2)", "(SELECT 1)", "julianday('2026-01-01')"}
        cases = [(f"SELECT CAST({v} AS {t}) AS c FROM o", v not in num, "names no column") for v in FREE_VALUES for t in CAST_TYPES]
        cases += [(f"SELECT id FROM o WHERE CAST({v} AS REAL) > amount", v not in num, "names no column") for v in FREE_VALUES]
        self.assertEqual(self.sweep(cases), [])

    def test_aggregate_over_a_column_free_value_refused(self):                            # rc19-fail
        cases = [(f"SELECT {a}({v}) AS s FROM o", True, None) for a in AGGS
                 for v in ["trim('amount')", "CAST('amount' AS REAL)", "1 + 0", "abs(-1)", "upper('x')", "(1)", "-1",
                           "(SELECT 1)"]]
        cases += [(f"SELECT sum({v}) OVER (ORDER BY id) AS s FROM o", True, None) for v in ["trim('a')", "1 + 0"]]
        self.assertEqual(self.sweep(cases), [])

    def test_column_free_text_at_every_number_site_refused(self):                         # rc19-fail
        cases = [(s.format(x=x), True, None) for x in FREE_TEXT for s in NUMBER_SITES]
        self.assertEqual(self.sweep(cases), [])

    def test_controls(self):
        cases = [(s.format(x=x), False, None) for x in FREE_NUM for s in NUMBER_SITES
                 if not (x.startswith("julianday") and "LIMIT" in s)]          # LIMIT needs an integer (engine error)
        cases += [("SELECT CAST(count(*) AS REAL) AS n FROM o", False, None),
                  ("SELECT CAST(NULL AS REAL) AS n FROM o", False, None),
                  ("SELECT CAST(amount AS INTEGER) AS n FROM o", False, None),
                  ("SELECT sum(amount) * 1.0 / count(*) AS r FROM o", False, None),
                  ("SELECT julianday('2026-01-01') - julianday(seconds, 'start of day') AS d FROM o", False, None)]
        self.assertEqual(self.sweep(cases), [])


DATE_FUNCS = {"date": "date({v}{m})", "time": "time({v}{m})", "datetime": "datetime({v}{m})",
              "julianday": "julianday({v}{m})", "unixepoch": "unixepoch({v}{m})", "strftime": "strftime('%Y-%m-%d %H', {v}{m})"}
EXTRA = [("", ""), ("", ", '+1 day'"), ("", ", 'start of month'"), ("", ", '+2 hours', 'start of day'")]


def _calls(msg, fn):
    """every call of fn the message tells the analyst to write (balanced brackets)"""
    out, i = [], 0
    while True:
        i = msg.find(f"write {fn}(", i)
        if i < 0:
            return out
        j = i + len("write ")
        depth, k = 0, j
        while k < len(msg):
            if msg[k] == "(":
                depth += 1
            elif msg[k] == ")":
                depth -= 1
                if depth == 0:
                    break
            k += 1
        out.append(msg[j:k + 1])
        i = k


class DateRepairs(_Sweep):
    def check(self, mod, col, which):
        bad = []
        for fn, f in DATE_FUNCS.items():
            for pre, post in EXTRA:
                q = f"SELECT {f.format(v=col, m=', ' + repr(mod).replace(chr(34), chr(39)) + post)} AS d FROM o ORDER BY id"
                h, p = run(q)
                if h is not None:
                    bad.append(("passed", q))
                    continue
                calls = _calls(p, fn)
                if len(calls) <= which:
                    bad.append(("no repair named", q, p[:300]))
                    continue
                rq = f"SELECT {calls[which]} AS d FROM o ORDER BY id"
                want, got = sqlite_rows(q), sqlite_rows(rq)
                if want != got:
                    bad.append(("repair differs", q, rq, want, got))
                h2, p2 = run(rq)
                if h2 is None:
                    bad.append(("repair refused", rq, (p2 or "")[:200]))
        return bad

    def test_unixepoch_repair_is_exact(self):                                             # rc19-fail
        self.assertEqual(self.check("unixepoch", "seconds", 0), [])

    def test_julianday_repair_is_exact(self):                                             # rc19-fail
        self.assertEqual(self.check("julianday", "jd", 0), [])

    def test_auto_repairs_name_both_units(self):                                          # rc19-fail
        self.assertEqual(self.check("auto", "seconds", 0), [])

    def test_the_v19_strftime_recipe_was_wrong(self):
        self.assertNotEqual(sqlite_rows("SELECT strftime('%Y', seconds, 'unixepoch') FROM o ORDER BY id"),
                            sqlite_rows("SELECT strftime(2440587.5 + seconds / 86400.0) FROM o ORDER BY id"))


if __name__ == "__main__":
    unittest.main()
