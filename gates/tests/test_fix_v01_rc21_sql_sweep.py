"""rc21 (review recheck v20, A1 / A4 / A5 / A6; owner ruling of 2026-11-30, 11:34 PM CT: refuse the whole construct
family with a named, correct repair, generate the siblings, and test every repair message by APPLYING the repair and
checking that the result matches the reference): generated sweeps. Expected outcomes come from the rule, not the gate.

- VALUE FORMS (A1): text in a value position of CASE / IIF / NULLIF / COALESCE / scalar min() / max() at every number
  site and inside CAST is refused; the same forms with a column or a number in the value position pass (conditional
  counts included). The repair the message names (THEN amount, not THEN 'amount') is applied and differs from the
  refused query on the fixture (the wrong-result twin).
- CONSTANT TERMS (A5): an uncorrelated subquery or EXISTS as an ORDER BY / GROUP BY term is refused (with LIMIT it
  picks rows by scan order: shown in SQLite); a correlated one with a qualified outer column passes; an unqualified
  outer reference is uncorrelated in SQLite (it binds to the inner table) and is refused with the "qualify" repair.
- ALIAS CLASH (A5): an alias that is also an input column, named inside CASE / IIF / COALESCE in GROUP BY / ORDER BY.
- COLLATE (A6): each collation at each site; the repair the message names is applied and matches SQLite's own
  collation result (compared as sets, as group counts by key, or as key sequences for ORDER BY).
- DATE REPAIRS (A4): a time value that is an expression (window, FILTER, aggregate, CASE) gets the CTE repair; the
  repaired query is built from the message and returns the same rows as the refused one, and passes the gate.
Tests marked rc20-fail fail on rc20 (00dd6f1) and pass on rc21."""
from __future__ import annotations

import sqlite3
import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import sql_preflight as SP
from gates.tests.test_fix_v01_rc20_sql_sweep import _calls


def _t(h, rows):
    return (h, [dict(zip(h, r)) for r in rows])


H = ["id", "code", "amount", "seconds"]
ROWS = [["a", "x", "10", "1700000000"], ["b", "X", "3", "1700086399"], ["c", "x ", "", "1600000000"],
        ["d", "y", "7", "1650000000"], ["e", "Y ", "1", "1660000000"], ["f", "z", "4", "1600000000"]]
T = {"o": _t(H, ROWS)}
NUM, TXT = ["o.amount", "o.seconds"], ["o.id", "o.code"]


def run(q):
    return R22.sql_run(q, T, NUM, TXT)


def rows(q):
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE o (id TEXT, code TEXT, amount NUMERIC, seconds NUMERIC)")
    c.executemany("INSERT INTO o VALUES (?,?,?,?)", [[r[0], r[1], r[2] or None, r[3]] for r in ROWS])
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
                bad.append(("wrong message", q, (p or "")[:220]))
            elif not refuse and h is None:
                bad.append(("refused", q, (p or "")[:220]))
        return bad


TEXT_VALUES = ["CASE WHEN code = 'x' THEN 'amount' END", "CASE WHEN amount > 1 THEN '5' ELSE '0' END",
               "CASE code WHEN 'x' THEN 'amount' ELSE 0 END", "iif(amount > 1, 'amount', 0)", "nullif('amount', code)",
               "max('amount', '0')", "min('5', '1')", "coalesce('amount', '0')",
               "CASE WHEN amount > 1 THEN amount ELSE 'n/a' END"]
GOOD_VALUES = ["CASE WHEN code = 'x' THEN 1 ELSE 0 END", "CASE WHEN code = 'x' THEN amount END",
               "CASE code WHEN 'x' THEN amount ELSE 0 END", "iif(amount > 1, amount, 0)", "nullif(amount, 0)",
               "max(amount, 0)", "min(amount, 5)", "coalesce(amount, 0)", "CASE WHEN amount > 1 THEN amount * 2 END"]
VALUE_SITES = ["SELECT sum({x}) AS v FROM o", "SELECT avg({x}) AS v FROM o", "SELECT total({x}) AS v FROM o",
               "SELECT id, amount + {x} AS v FROM o", "SELECT id, abs({x}) AS v FROM o",
               "SELECT id, round({x}, 1) AS v FROM o", "SELECT id FROM o WHERE {x} > 2",
               "SELECT sum({x}) OVER (ORDER BY id) AS v FROM o"]


class ValueForms(_Sweep):
    def test_the_wrong_result_twins(self):
        self.assertEqual(rows("SELECT sum(CASE WHEN code = 'x' THEN 'amount' END) FROM o"), [(0,)])
        self.assertEqual(rows("SELECT sum(CASE WHEN code = 'x' THEN amount END) FROM o"), [(10,)])
        self.assertEqual(rows("SELECT sum(max('amount', '0')) FROM o"), [(0.0,)])

    def test_text_in_a_value_position_refused_everywhere(self):                            # rc20-fail
        cases = [(s.format(x=x), True, None) for x in TEXT_VALUES for s in VALUE_SITES]
        self.assertEqual(self.sweep(cases), [])

    def test_text_in_a_value_position_inside_cast_refused(self):                          # rc20-fail
        cases = [(f"SELECT CAST({x} AS {t}) AS c FROM o", True, None) for x in TEXT_VALUES[:8]
                 for t in ("REAL", "INTEGER", "NUMERIC")]
        self.assertEqual(self.sweep(cases), [])

    def test_controls_columns_and_numbers_in_value_positions(self):
        cases = [(s.format(x=x), False, None) for x in GOOD_VALUES for s in VALUE_SITES]
        cases += [("SELECT count(CASE WHEN code = 'x' THEN 1 END) AS n FROM o", False, None),
                  ("SELECT sum(amount) / CAST((SELECT sum(amount) FROM o) AS REAL) AS share FROM o", False, None),
                  ("SELECT id, amount * 1.0 / (SELECT max(amount) FROM o) AS r FROM o", False, None)]
        self.assertEqual(self.sweep(cases), [])

    def test_the_named_repair_applied(self):                                              # rc20-fail
        q = "SELECT sum(CASE WHEN code = 'x' THEN 'amount' END) AS s FROM o"
        h, p = run(q)
        self.assertIsNone(h)
        self.assertIn("THEN amount, not THEN 'amount'", p)
        rq = q.replace("THEN 'amount'", "THEN amount")
        self.assertIsNotNone(run(rq)[0])
        self.assertNotEqual(rows(q), rows(rq))


CONST_TERMS = ["(SELECT max(amount) FROM o)", "(SELECT 1 FROM o LIMIT 1)", "EXISTS (SELECT 1 FROM o)",
               "(SELECT count(*) FROM o p WHERE p.amount > 1)", "(SELECT count(*) FROM o p WHERE p.code = code)"]
CORRELATED = ["(SELECT count(*) FROM o p WHERE p.code = o.code)", "(SELECT max(p.amount) FROM o p WHERE p.id = o.id)",
              "(SELECT count(*) FROM o p WHERE p.amount > o.amount)"]
TERM_SITES = ["SELECT id FROM o ORDER BY {t} DESC LIMIT 1", "SELECT id FROM o ORDER BY {t}, id LIMIT 2 OFFSET 1",
              "SELECT id FROM o ORDER BY {t}", "SELECT count(*) AS n FROM o GROUP BY {t}"]


class ConstantTerms(_Sweep):
    def test_the_wrong_result_twin(self):
        # a constant order lets LIMIT pick the first row by scan order, not the largest amount
        self.assertEqual(rows("SELECT id FROM o ORDER BY (SELECT max(amount) FROM o) DESC LIMIT 1"), [("a",)])
        self.assertNotEqual(rows("SELECT id FROM o ORDER BY (SELECT max(amount) FROM o p WHERE p.id <> 'a') DESC LIMIT 1"),
                            rows("SELECT id FROM o WHERE id <> 'a' ORDER BY amount DESC LIMIT 1"))
        # an unqualified outer column binds to the inner table: the subquery is the same for every row
        self.assertEqual(len(set(rows("SELECT (SELECT count(*) FROM o p WHERE p.code = code) FROM o"))), 1)

    def test_uncorrelated_terms_refused(self):                                             # rc20-fail
        cases = [(s.format(t=t), True, "names no column") for t in CONST_TERMS for s in TERM_SITES]
        self.assertEqual(self.sweep(cases), [])

    def test_correlated_terms_pass(self):
        cases = [(s.format(t=t), False, None) for t in CORRELATED for s in TERM_SITES]
        self.assertEqual(self.sweep(cases), [])

    def test_the_named_repairs_applied(self):                                             # rc20-fail
        h, p = run("SELECT id FROM o ORDER BY (SELECT count(*) FROM o p WHERE p.code = code) DESC, id LIMIT 2")
        self.assertIsNone(h)
        self.assertIn("(o.id, not id)", p)
        rq = "SELECT id FROM o ORDER BY (SELECT count(*) FROM o p WHERE p.code = o.code) DESC, id LIMIT 2"
        self.assertIsNotNone(run(rq)[0])
        ref = sorted(rows("SELECT id, (SELECT count(*) FROM o p WHERE p.code = o.code) AS n FROM o"), key=lambda r: (-r[1], r[0]))
        self.assertEqual(rows(rq), [(r[0],) for r in ref[:2]])
        rq2 = "SELECT id FROM o ORDER BY amount DESC LIMIT 1"
        self.assertIsNotNone(run(rq2)[0])
        self.assertEqual(rows(rq2), rows("SELECT id FROM o WHERE amount = (SELECT max(amount) FROM o)"))


CLASH_TERMS = ["CASE WHEN amount > 0 THEN code END", "iif(amount > 0, code, 'z')", "coalesce(code, 'z')",
               "CASE code WHEN 'x' THEN 1 ELSE 2 END", "CASE WHEN code = 'x' THEN 1 END"]


class AliasClash(_Sweep):
    def test_the_wrong_result_twin(self):
        got = rows("SELECT lower(code) AS code, count(*) FROM o GROUP BY CASE WHEN amount > 0 THEN code END")
        self.assertEqual(sum(1 for r in got if r[0] == "x"), 2)

    def test_alias_named_inside_a_case_arm_refused(self):                                  # rc20-fail
        cases = [(f"SELECT lower(code) AS code, count(*) AS n FROM o GROUP BY {t}", True, "both an output alias")
                 for t in CLASH_TERMS]
        cases += [(f"SELECT lower(code) AS code FROM o ORDER BY {t}", True, "both an output alias") for t in CLASH_TERMS]
        self.assertEqual(self.sweep(cases), [])

    def test_renamed_alias_passes(self):
        cases = [(f"SELECT lower(code) AS code_out, count(*) AS n FROM o GROUP BY {t}", False, None) for t in CLASH_TERMS]
        self.assertEqual(self.sweep(cases), [])


FN = {"NOCASE": "lower", "RTRIM": "rtrim"}


def _collate_cases(c):
    """(refused query, the repair its message names applied, how to compare)"""
    f = FN.get(c)
    if f is None:                                                             # BINARY: delete it
        k = lambda s: s.replace(" COLLATE BINARY", "")
        return [(q, k(q), "rows") for q in _collate_sites("BINARY")]
    return [
        (f"SELECT id FROM o WHERE code COLLATE {c} = 'x'", f"SELECT id FROM o WHERE {f}(code) = {f}('x')", "set"),
        (f"SELECT id FROM o WHERE code = 'x' COLLATE {c}", f"SELECT id FROM o WHERE {f}(code) = {f}('x')", "set"),
        (f"SELECT id FROM o WHERE code COLLATE {c} IN ('x', 'y')", f"SELECT id FROM o WHERE {f}(code) IN ({f}('x'), {f}('y'))", "set"),
        (f"SELECT id FROM o WHERE code COLLATE {c} <> 'y'", f"SELECT id FROM o WHERE {f}(code) <> {f}('y')", "set"),
        (f"SELECT a.id, b.id FROM o a JOIN o b ON a.code COLLATE {c} = b.code",
         f"SELECT a.id, b.id FROM o a JOIN o b ON {f}(a.code) = {f}(b.code)", "set"),
        (f"SELECT count(*) AS n FROM o GROUP BY code COLLATE {c}",
         f"SELECT count(*) AS n FROM o GROUP BY {f}(code)", "set"),
        (f"SELECT code COLLATE {c} AS k, count(*) AS n FROM o GROUP BY k",
         f"SELECT {f}(code) AS code_k, count(*) AS n FROM o GROUP BY code_k", "keyed"),
        (f"SELECT count(DISTINCT code COLLATE {c}) AS n FROM o", f"SELECT count(DISTINCT {f}(code)) AS n FROM o", "rows"),
        (f"SELECT code FROM o ORDER BY code COLLATE {c}, id", f"SELECT code FROM o ORDER BY {f}(code), id", "keyseq"),
        (f"SELECT code COLLATE {c} AS code FROM o", "SELECT code AS code FROM o", "rows"),
        (f"SELECT id FROM o WHERE code || id COLLATE {c} = 'XA '", f"SELECT id FROM o WHERE {f}(code || id) = {f}('XA ')", "set"),
        (f"SELECT id FROM o WHERE (code COLLATE {c}) = 'X '", f"SELECT id FROM o WHERE ({f}(code)) = {f}('X ')", "set"),
    ]


def _collate_sites(c):
    return [f"SELECT id FROM o WHERE code COLLATE {c} = 'x' ORDER BY id", f"SELECT id FROM o ORDER BY code COLLATE {c}, id",
            f"SELECT code, count(*) AS n FROM o GROUP BY code COLLATE {c} ORDER BY code",
            f"SELECT a.id AS ai, b.id AS bi FROM o a JOIN o b ON a.code COLLATE {c} = b.code ORDER BY ai, bi"]


class Collate(_Sweep):
    def test_each_collation_refused_with_its_own_repair(self):                            # rc20-fail
        bad = []
        for c, phrase in (("NOCASE", "write lower("), ("RTRIM", "write rtrim("), ("BINARY", "delete COLLATE BINARY")):
            for q, _rq, _how in _collate_cases(c):
                h, p = run(q)
                if h is not None:
                    bad.append(("passed", q))
                elif phrase not in p:
                    bad.append(("repair not named", q, p[:200]))
        self.assertEqual(bad, [])

    def test_every_named_repair_applied_matches_sqlite_collation(self):
        bad = []
        for c in ("NOCASE", "RTRIM", "BINARY"):
            for q, rq, how in _collate_cases(c):
                h, p = run(rq)
                if h is None:
                    bad.append(("repair refused", rq, (p or "")[:200]))
                    continue
                a, b = rows(q), rows(rq)
                f = FN.get(c, lambda s: s)
                if how == "set":
                    same = sorted(a) == sorted(b)
                elif how == "keyed":
                    fn = {"lower": str.lower, "rtrim": str.rstrip}.get(f, lambda s: s)
                    same = sorted((fn(k), n) for k, n in a) == sorted(b)
                elif how == "keyseq":
                    fn = {"lower": str.lower, "rtrim": str.rstrip}.get(f, lambda s: s)
                    same = [fn(r[0]) for r in a] == [fn(r[0]) for r in b]
                else:
                    same = a == b
                if not same:
                    bad.append(("repair differs", q, rq, a, b))
        self.assertEqual(bad, [])

    def test_the_output_key_repair_in_the_message_runs_for_any_operand(self):             # rc20-fail
        import re
        bad = []
        for c in ("NOCASE", "RTRIM"):
            for x in ("code", "o.code", "'x'", "lower(code)", "trim(code)", "code || id"):
                q = f"SELECT {x} COLLATE {c} AS k, count(*) AS n FROM o GROUP BY k"
                h, p = run(q)
                m = re.search(r"to output the key write (.+) AS (\S+) and group", p or "")
                if h is not None or not m:
                    bad.append(("no output-key repair", q, (p or "")[:200]))
                    continue
                rq = f"SELECT {m.group(1)} AS {m.group(2)}, count(*) AS n FROM o GROUP BY {m.group(2)}"
                f = {"NOCASE": str.lower, "RTRIM": str.rstrip}[c]
                try:
                    a, b = rows(q), rows(rq)
                except sqlite3.Error as e:
                    bad.append(("repair is not valid SQL", rq, str(e)))
                    continue
                if sorted((f(k), n) for k, n in a) != sorted(b):
                    bad.append(("repair differs", q, rq, a, b))
                if run(rq)[0] is None:
                    bad.append(("repair refused", rq, run(rq)[1][:200]))
        self.assertEqual(bad, [])


DATE_OPERANDS = {
    "max(seconds) OVER (PARTITION BY code)": "SELECT id, max(seconds) OVER (PARTITION BY code) AS t FROM o",
    "max(seconds) FILTER (WHERE amount > 1) OVER ()": "SELECT id, max(seconds) FILTER (WHERE amount > 1) OVER () AS t FROM o",
    "CASE WHEN amount > 1 THEN seconds END": "SELECT id, CASE WHEN amount > 1 THEN seconds END AS t FROM o",
    "seconds + 3600": "SELECT id, seconds + 3600 AS t FROM o",
}
DATE_SHAPES = {"strftime": "strftime('%Y-%m-%d %H', {v}, 'unixepoch')", "date": "date({v}, 'unixepoch')",
               "datetime": "datetime({v}, 'unixepoch', '+1 day')", "julianday": "julianday({v}, 'unixepoch')"}


class DateRepairs(_Sweep):
    def test_expression_time_values_get_the_cte_repair_and_it_is_exact(self):            # rc20-fail
        bad = []
        for v, cte in DATE_OPERANDS.items():
            for fn, shape in DATE_SHAPES.items():
                q = f"SELECT id, {shape.format(v=v)} AS d FROM o ORDER BY id"
                h, p = run(q)
                if h is not None:
                    bad.append(("passed", q))
                    continue
                if "first name it in a CTE" not in p:
                    bad.append(("no CTE repair", q, p[:250]))
                    continue
                calls = _calls(p, fn)
                if not calls:
                    bad.append(("no repair named", q, p[:250]))
                    continue
                rq = f"WITH w AS ({cte}) SELECT id, {calls[0]} AS d FROM w ORDER BY id"
                if rows(q) != rows(rq):
                    bad.append(("repair differs", q, rq, rows(q), rows(rq)))
                h2, p2 = run(rq)
                if h2 is None:
                    bad.append(("repair refused", rq, (p2 or "")[:200]))
        self.assertEqual(bad, [])

    def test_the_rc20_message_dropped_over(self):
        # the rc20 repair, applied, turned one row per input row into one row in total
        self.assertEqual(len(rows("SELECT strftime('%Y', 2440587.5 + max(seconds) / 86400.0) FROM o")), 1)
        self.assertEqual(len(rows("SELECT strftime('%Y', max(seconds) OVER (PARTITION BY code), 'unixepoch') FROM o")), 6)

    def test_aggregate_operand_repair_via_grouped_cte(self):                              # rc20-fail
        q = "SELECT code, date(max(seconds), 'unixepoch') AS d FROM o GROUP BY code ORDER BY code"
        h, p = run(q)
        self.assertIsNone(h)
        calls = _calls(p, "date")
        self.assertTrue(calls, p)
        rq = f"WITH w AS (SELECT code, max(seconds) AS t FROM o GROUP BY code) SELECT code, {calls[0]} AS d FROM w ORDER BY code"
        self.assertEqual(rows(q), rows(rq))
        self.assertIsNotNone(run(rq)[0])


if __name__ == "__main__":
    unittest.main()
