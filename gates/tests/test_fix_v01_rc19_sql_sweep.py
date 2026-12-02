"""rc19 (review recheck v18, SQL F1 / F2 / F5 and the residuals; owner rulings of 2026-11-30, 8:47 PM CT): generated
sweeps of every rc19 SQL rule. Each expected outcome is computed here from the rule, not from the gate.

- POSITIONAL: a number (bare, in one or two brackets) in ORDER BY / GROUP BY of a query and ORDER BY of a compound is
  refused ("write the column"); a number in a window ORDER BY is a constant and passes.
- ALIAS: a GROUP BY / ORDER BY name that is both an output alias and an input column is refused ("rename the alias");
  an alias equal to the same bare column, and an alias that is not an input column, pass.
- DATES: every date function x every time-value modifier ('unixepoch', 'julianday', 'auto', any case) is refused; every
  date function x a non-literal modifier (a column, a concatenation, a number) is refused; ordinary modifiers pass.
- QUOTED: a quoted literal at every number site is refused; the same site with the unquoted number passes.
- AGGREGATES: every aggregate over a number, text or NULL literal is refused; over a column it passes; count(*) passes.
- DEDUP: SELECT DISTINCT, UNION, INTERSECT, EXCEPT and agg(DISTINCT) over MIXED and UNKNOWN columns are refused; over
  NUMBER and TEXT columns they pass; UNION ALL is not a deduplication site.
- UNKNOWN: an unknown value against a number, a text and another unknown at every comparison site, at every number
  site and at every order site is refused; the CAST repair passes.
- JSON: json_extract / ->> are refused at order and number sites and their CAST AS REAL / AS TEXT repairs pass;
  json_quote is text.
An allowed query must run on the fixture. Tests marked rc18-fail fail on rc18 (07a9dc9) and pass on rc19."""
from __future__ import annotations

import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import sql_preflight as SP


def _t(h, rows):
    return (h, [dict(zip(h, r)) for r in rows])


T = {"o": _t(["id", "code", "amount", "t"], [["a", "5", "10", "2026-01-05"], ["b", "Z", "3", "2026-01-06"],
                                              ["c", "010", "10", "2026-01-07"], ["d", "10", "1", "2026-02-01"]]),
     "j": _t(["id", "payload"], [["a", "{\"n\": 10}"], ["b", "{\"n\": 9}"], ["c", "{\"n\": 100}"]])}
NUM, TXT = ["o.amount"], ["o.id", "o.code", "o.t", "j.id", "j.payload"]


def run(q):
    return R22.sql_run(q, T, NUM, TXT)


def _rc22_in_flags(q, phrase):
    """rc22 (REFUSE and FLAG): the query is still stopped (another refusal, or SQLite itself refuses to run it) and the
    expected message is still emitted, as a named flag of the same query"""
    from gates import sql_preflight as _SP
    _h, _p, fl = _SP.run_on_fixture_flags(q, T, NUM, TXT)
    return any(x in f for f in fl for x in (phrase if isinstance(phrase, tuple) else (phrase,)))


class _Sweep(unittest.TestCase):
    def sweep(self, cases):
        """cases: [(query, expect_refused, phrase or None)]; returns the list of disagreements"""
        bad = []
        for q, refuse, phrase in cases:
            h, p = run(q)
            if refuse and h is not None:
                bad.append(("passed", q))
            elif refuse and phrase and not _rc22_in_flags(q, phrase) and not any(f in (p or "") for f in (phrase if isinstance(phrase, tuple) else (phrase,))):
                bad.append(("wrong message", q, p))
            elif not refuse and h is None:
                bad.append(("refused", q, p))
        return bad


POS_FORMS = ["{n}", "({n})", "(({n}))"]


class Positional(_Sweep):
    def test_positional_terms_refused(self):                                              # rc18-fail
        cases = []
        for n in ("1", "2"):
            for f in POS_FORMS:
                t = f.format(n=n)
                cases += [(f"SELECT id, amount FROM o ORDER BY {t}", True, "write the column"),
                          (f"SELECT id, amount FROM o ORDER BY id, {t} DESC", True, "write the column"),
                          (f"SELECT id, count(*) AS c FROM o GROUP BY {t}", True, "write the column"),
                          (f"SELECT id, amount FROM o UNION SELECT id, amount FROM o ORDER BY {t}", True,
                           "write the column"),
                          (f"WITH w AS (SELECT id, amount FROM o ORDER BY {t}) SELECT id FROM w", True,
                           "write the column")]
        self.assertEqual(self.sweep(cases), [])

    def test_controls_columns_and_window_constants_pass(self):
        cases = [("SELECT id, amount FROM o ORDER BY amount", False, None),
                 ("SELECT id, amount FROM o ORDER BY (amount)", False, None),
                 ("SELECT id, count(*) AS c FROM o GROUP BY id", False, None),
                 ("SELECT id, row_number() OVER (ORDER BY 1) AS r FROM o ORDER BY id", False, None),
                 ("SELECT id, amount FROM o UNION SELECT id, amount FROM o ORDER BY id", False, None)]
        self.assertEqual(self.sweep(cases), [])


class AliasClash(_Sweep):
    EXPRS = ["upper(code)", "lower(id)", "amount + 1", "CAST(amount AS TEXT)", "trim(code)"]

    def test_alias_that_is_an_input_column_refused(self):                                 # rc18-fail
        cases = []
        for e in self.EXPRS:
            for col in ("code", "id", "amount"):
                cases += [(f"SELECT {e} AS {col} FROM o ORDER BY {col}", True, "rename the alias"),
                          (f"SELECT {e} AS {col}, count(*) AS n FROM o GROUP BY {col}", True, "rename the alias")]
        self.assertEqual(self.sweep(cases), [])

    def test_controls(self):
        cases = []
        for e in self.EXPRS:
            cases += [(f"SELECT {e} AS x_out FROM o ORDER BY x_out", False, None),
                      (f"SELECT {e} AS x_out, count(*) AS n FROM o GROUP BY x_out", False, None)]
        cases += [("SELECT code AS code FROM o ORDER BY code", False, None),
                  ("SELECT o.code AS code FROM o ORDER BY code", False, None),
                  ("SELECT upper(code) AS code_out FROM o ORDER BY code", False, None)]
        self.assertEqual(self.sweep(cases), [])


DATE_FUNCS = {"date": "date(t{m})", "time": "time(t{m})", "datetime": "datetime(t{m})", "julianday": "julianday(t{m})",
              "unixepoch": "unixepoch(t{m})", "strftime": "strftime('%Y', t{m})"}


class DateModifiers(_Sweep):
    def test_time_value_modifiers_refused(self):                                          # rc18-fail
        cases = []
        for fn, f in DATE_FUNCS.items():
            for m in ("'unixepoch'", "'julianday'", "'auto'", "'UnixEpoch'", "' auto '"):
                cases.append((f"SELECT {f.format(m=', ' + m)} AS d FROM o", True, "time-value modifier"))
                cases.append((f"SELECT {f.format(m=', ' + chr(39) + '+1 day' + chr(39) + ', ' + m)} AS d FROM o",
                              True, "time-value modifier"))
        self.assertEqual(self.sweep(cases), [])

    def test_non_literal_modifiers_refused(self):                                         # rc18-fail
        cases = []
        for fn, f in DATE_FUNCS.items():
            for m in ("code", "'+' || amount || ' days'", "amount", "1", "upper('+1 day')", "NULL"):
                cases.append((f"SELECT {f.format(m=', ' + m)} AS d FROM o", True, "not a literal"))
        self.assertEqual(self.sweep(cases), [])

    def test_controls(self):
        cases = []
        for fn, f in DATE_FUNCS.items():
            for m in ("", ", '+1 day'", ", 'start of month'", ", 'start of month', '+1 month', '-1 day'", ", 'utc'",
                      ", 'weekday 0'"):
                cases.append((f"SELECT {f.format(m=m)} AS d FROM o", False, None))
        cases.append(("SELECT datetime(2440587.5 + 1700000000 / 86400.0) AS d", False, None))
        self.assertEqual(self.sweep(cases), [])


QUOTED_SITES = {
    "limit": ("SELECT id FROM o LIMIT {v}", "LIMIT"), "offset": ("SELECT id FROM o LIMIT 2 OFFSET {v}", "LIMIT"),
    "substr start": ("SELECT substr(code, {v}) AS s FROM o", "SUBSTR"),
    "substr length": ("SELECT substr(code, 1, {v}) AS s FROM o", "SUBSTR"),
    "printf %d": ("SELECT printf('%d', {v}) AS s FROM o", None), "printf %f": ("SELECT printf('%.1f', {v}) AS s FROM o", None),
    "abs": ("SELECT abs({v}) AS s FROM o", None), "round": ("SELECT round(amount, {v}) AS s FROM o", None),
    "plus": ("SELECT amount + {v} AS s FROM o", None), "times": ("SELECT {v} * amount AS s FROM o", None),
    "minus": ("SELECT -{v} AS s FROM o", None), "char": ("SELECT char({v}) AS s FROM o", None),
    "ntile": ("SELECT ntile({v}) OVER (ORDER BY id) AS s FROM o", None),
    "lag offset": ("SELECT lag(amount, {v}) OVER (ORDER BY id) AS s FROM o", None),
}


class QuotedNumbers(_Sweep):
    def test_quoted_literal_at_every_number_site_refused(self):                           # rc18-fail
        cases = [(q.format(v="'2'"), True, "quoted literal") for q, _ in QUOTED_SITES.values()]
        self.assertEqual(self.sweep(cases), [])

    def test_unquoted_controls_pass(self):
        cases = [(q.format(v="2"), False, None) for q, _ in QUOTED_SITES.values()]
        self.assertEqual(self.sweep(cases), [])


AGGS = ["sum", "avg", "total", "count", "min", "max", "group_concat"]


class AggregateLiterals(_Sweep):
    def test_aggregate_over_a_literal_refused(self):                                      # rc18-fail
        cases = []
        for a in AGGS:
            for lit in ("1", "0", "'amount'", "'x'", "2.5", "NULL", "(1)"):
                cases.append((f"SELECT {a}({lit}) AS v FROM o", True, "applied to the literal"))
        self.assertEqual(self.sweep(cases), [])

    def test_controls(self):
        cases = [("SELECT count(*) AS v FROM o", False, None)]
        for a in AGGS:
            col = "code" if a == "group_concat" else "amount"
            cases.append((f"SELECT {a}({col}) AS v FROM o", False, None))
        cases.append(("SELECT max(amount, 1) AS v FROM o", False, None))      # the scalar two-argument max
        self.assertEqual(self.sweep(cases), [])


MIXED = ["coalesce(amount, '0')", "iif(amount > 1, amount, 'n')", "CASE WHEN amount > 1 THEN amount ELSE 'n' END"]
UNKNOWN = ["zeroblob(1)", "randomblob(2)", "CAST(amount AS BLOB)", "unhex('41')"]
# rc20 (review recheck v19, N1 / N4): a column-free value is refused at order sites as a constant term and in a CAST as a
# column-free value; the CAST repairs are checked on unknowns that name a column
UNKNOWN_COL = ["CAST(amount AS BLOB)", "unhex(amount)", "zeroblob(amount)"]
COLUMN_FREE = ("type the check cannot prove", "names no column")
NUMBER = ["amount", "coalesce(amount, 0)", "length(code)", "CAST(coalesce(amount, '0') AS REAL)"]
TEXT = ["code", "upper(code)", "coalesce(code, '')", "CAST(coalesce(amount, '0') AS TEXT)"]
DEDUP = {"select distinct": "SELECT DISTINCT {x} AS v FROM o",
         "union": "SELECT {x} AS v FROM o UNION SELECT {x} FROM o",
         "intersect": "SELECT {x} AS v FROM o INTERSECT SELECT {x} FROM o",
         "except": "SELECT {x} AS v FROM o EXCEPT SELECT {x} FROM o",
         "count distinct": "SELECT count(DISTINCT {x}) AS v FROM o",
         "group_concat distinct": "SELECT group_concat(DISTINCT {x}) AS v FROM o",
         "distinct in a cte": "WITH w AS (SELECT DISTINCT {x} AS v FROM o) SELECT count(*) AS n FROM w"}


class Dedup(_Sweep):
    def test_mixed_and_unknown_at_dedup_sites_refused(self):                              # rc18-fail
        cases = [(q.format(x=x), True, None) for q in DEDUP.values() for x in MIXED + UNKNOWN]
        self.assertEqual(self.sweep(cases), [])

    def test_controls_typed_columns_and_union_all(self):
        cases = [(q.format(x=x), False, None) for q in DEDUP.values() for x in NUMBER + TEXT]
        cases += [(f"SELECT {x} AS v FROM o UNION ALL SELECT {x} FROM o", False, None) for x in MIXED]
        self.assertEqual(self.sweep(cases), [])


COMPARE = {"=": "SELECT id FROM o WHERE {x} = {y}", "<": "SELECT id FROM o WHERE {x} < {y}",
           "<>": "SELECT id FROM o WHERE {y} <> {x}", "between": "SELECT id FROM o WHERE {x} BETWEEN {y} AND {y}",
           "in": "SELECT id FROM o WHERE {x} IN ({y})", "case when": "SELECT CASE {x} WHEN {y} THEN 1 END AS c FROM o",
           "is": "SELECT id FROM o WHERE {x} IS {y}"}
NUMBER_SITES = {"plus": "SELECT {x} + 1 AS v FROM o", "abs": "SELECT abs({x}) AS v FROM o",
                "sum": "SELECT sum({x}) AS v FROM o", "printf %d": "SELECT printf('%d', {x}) AS v FROM o",
                "limit": "SELECT id FROM o LIMIT {x}", "where": "SELECT id FROM o WHERE {x}",
                "substr start": "SELECT substr(code, {x}) AS v FROM o"}
ORDER_SITES = {"order by": "SELECT id FROM o ORDER BY {x}", "group by": "SELECT count(*) AS n FROM o GROUP BY {x}",
               "partition by": "SELECT row_number() OVER (PARTITION BY {x}) AS r FROM o",
               "window order": "SELECT row_number() OVER (ORDER BY {x}) AS r FROM o",
               "min": "SELECT min({x}) AS v FROM o"}


class Unknown(_Sweep):
    def test_unknown_next_to_a_number_text_or_unknown_refused(self):                      # rc18-fail
        cases = []
        for x in UNKNOWN:
            for y in ("amount", "5", "'5'", "code", "zeroblob(2)"):
                for q in COMPARE.values():
                    cases.append((q.format(x=x, y=y), True, "type the check cannot prove"))
        self.assertEqual(self.sweep(cases), [])

    def test_unknown_at_number_and_order_sites_refused(self):                             # rc18-fail
        cases = [(q.format(x=x), True, "type the check cannot prove" if "amount" in x else COLUMN_FREE)
                 for q in list(NUMBER_SITES.values()) + list(ORDER_SITES.values()) for x in UNKNOWN]
        self.assertEqual(self.sweep(cases), [])

    def test_cast_repairs_pass(self):
        cases = []
        for x in UNKNOWN_COL:
            cases.append((f"SELECT id FROM o WHERE CAST({x} AS REAL) = amount", False, None))
            cases.append((f"SELECT id FROM o WHERE CAST({x} AS TEXT) = code", False, None))
            cases.append((f"SELECT id FROM o ORDER BY CAST({x} AS TEXT)", False, None))
        for x in UNKNOWN:                        # rc20: a CAST of a column-free unknown is refused
            if "amount" not in x:
                cases.append((f"SELECT id FROM o WHERE CAST({x} AS REAL) = amount", True, "casts a value that names no column"))
        self.assertEqual(self.sweep(cases), [])

    def test_unknown_message_names_operand_and_cast(self):                                # rc18-fail
        h, p = run("SELECT id FROM o WHERE zeroblob(1) = 5")
        self.assertIsNone(h)
        self.assertIn("zeroblob(1)", p)
        self.assertIn("CAST(", p)


JSON = ["json_extract('{\"n\": 1}', '$.n')", "('{\"n\": 1}' ->> '$.n')"]
JSON_COL = ["json_extract(payload, '$.n')", "(payload ->> '$.n')"]


class JsonValues(_Sweep):
    def test_json_value_refused_at_order_and_number_sites(self):
        cases = [(q.format(x=x), True, ("can be text or a number", "names no column")) for x in JSON
                 for q in list(ORDER_SITES.values()) + ["SELECT {x} + 1 AS v FROM o", "SELECT sum({x}) AS v FROM o"]]
        self.assertEqual(self.sweep(cases), [])

    def test_json_value_cast_repairs_pass(self):                                          # rc18-fail
        cases = []
        for x in JSON_COL:                       # a JSON value from a declared text column (the F5 regression)
            for c in (f"CAST({x} AS REAL)", f"CAST({x} AS INTEGER)"):
                cases += [(q.format(x=c).replace(" FROM o", " FROM j"), False, None) for q in ORDER_SITES.values()]
                cases += [(f"SELECT {c} + 1 AS v FROM j", False, None), (f"SELECT sum({c}) AS v FROM j", False, None)]
        for x in JSON:                           # rc20 (review recheck v19, N4): a CAST of literal JSON names no column
            for c in (f"CAST({x} AS REAL)", f"CAST({x} AS INTEGER)", f"CAST({x} AS TEXT)"):
                cases += [(f"SELECT {c} + 1 AS v FROM o", True, "casts a value that names no column"),
                          (f"SELECT id FROM o WHERE {c} = amount", True, "casts a value that names no column")]
        self.assertEqual(self.sweep(cases), [])

    def test_json_quote_is_text(self):                                                    # rc18-fail
        cases = [("SELECT id FROM o WHERE json_quote(code) = '\"5\"'", False, None),
                 ("SELECT id FROM o WHERE json_quote(amount) > 5", True, "text is compared"),
                 ("SELECT id FROM o WHERE json_quote(code) = amount", True, "compared"),
                 ("SELECT id FROM o ORDER BY json_quote(code)", False, None)]
        self.assertEqual(self.sweep(cases), [])


if __name__ == "__main__":
    unittest.main()
