"""rc17 (review recheck v16, SQL F1): the same-type rule as a generated sweep and a shape corpus.

SWEEP: every function in the gate's return-type table (FUNC_TYPES), as a sample call on the fixture table, against a
number operand (5) and a text operand ('x'), under every comparison site: = == != <> < <= > >= IS, IS NOT, BETWEEN, IN
and CASE ... WHEN. The expected decision is computed here from the test's own type for each sample (not from the gate):
same type passes; text against a number is refused; unknown is refused when the sample is derived from the declared
text column (code), otherwise allowed. An allowed query must run (or, for a function this SQLite build lacks, fail
for that reason and not for a type reason). EXPECTED_TYPES is the test's copy of the table; the gate's table must
equal it, and every table function has a sample (load_extension is excluded: it loads code).
SHAPES: F1 shapes (derived text through CTE, subquery, compound and VALUES columns, USING keys, CASE WHEN, IN,
window defaults) refused, and valid shapes that pass. Synthetic tables only. Tests marked rc16-fail fail on rc16
(9e00d9c) and pass on rc17.
rc18 (review recheck v17, owner rulings 1 and 5): EXPECTED_TYPES follows the rc18 JSON typing (json / json_object /
json_array / json_type / json_set ... text; json_valid / json_array_length / json_error_position number; json_extract
"mixed"; json_quote unknown as ruled); a value that can be text or a number ("mixed": coalesce(code, 0), json_extract)
is refused under every site whatever the operand; the valid shape "unknown not derived vs number" used json_extract,
which is now mixed: it moves to REFUSED and json_quote(amount) takes its place.
rc19 (review recheck v18; owner rulings of 2026-11-30, 8:47 PM CT): json_quote is text; unknown is refused next to
any typed operand (a number too), so expected_refused refuses unknown whatever the operand; the shapes that used
json_quote as unknown use unhex() (unknown) instead, and "unknown not derived vs number" moves to REFUSED."""
from __future__ import annotations

import sqlite3
import unittest

from gates import sql_preflight as SP
from gates.tests import rc22_outcome as R22
from gates import sql_tree as ST


def _t(h, rows):
    return (h, [dict(zip(h, r)) for r in rows])


T = {"o": _t(["id", "code", "amount"], [["a", "5", "10"], ["b", "Z", "3"], ["c", "010", "10"], ["d", "10", "1"]]),
     "p": _t(["id", "code", "amount"], [["a", "5", "2"], ["e", "Q", "4"]])}
NUM, TXT = ["o.amount", "p.amount"], ["o.id", "o.code", "p.id", "p.code"]
TYPE_MSG = ("computed from a text column", "declared as text but used as a number", "text is compared",
            "not provably text", "can be text or a number", "type the check cannot prove")   # rc18: two new messages

EXPECTED_TYPES = {}
EXPECTED_TYPES.update({f: "text" for f in (
    "upper", "lower", "trim", "ltrim", "rtrim", "replace", "quote", "hex", "char", "date", "time", "datetime",
    "strftime", "timediff", "typeof", "printf", "format", "group_concat", "string_agg", "soundex", "concat",
    "concat_ws", "unistr", "unistr_quote", "sqlite_version", "sqlite_source_id", "sqlite_compileoption_get")})
EXPECTED_TYPES.update({f: "num" for f in (
    "abs", "round", "ceil", "ceiling", "floor", "trunc", "sqrt", "pow", "power", "exp", "ln", "log", "log2", "log10",
    "mod", "sign", "sin", "cos", "tan", "asin", "acos", "atan", "atan2", "sinh", "cosh", "tanh", "asinh", "acosh",
    "atanh", "degrees", "radians", "pi", "sum", "avg", "total", "count", "length", "octet_length", "instr", "unicode",
    "random", "julianday", "unixepoch", "changes", "total_changes", "last_insert_rowid", "row_number", "rank",
    "dense_rank", "percent_rank", "cume_dist", "ntile", "median", "stdev", "variance", "percentile",
    "percentile_cont", "percentile_disc", "glob", "like", "sqlite_compileoption_used")})
EXPECTED_TYPES.update({f: "all" for f in ("coalesce", "ifnull", "min", "max", "any_value")})
EXPECTED_TYPES.update({f: "first" for f in ("nullif", "likely", "unlikely", "likelihood", "first_value", "last_value",
                                             "nth_value")})
EXPECTED_TYPES.update({"iif": "tail", "if": "tail", "lag": "lag", "lead": "lag", "substr": "textarg",
                       "substring": "textarg"})
# rc18: JSON typing (owner ruling 5)
EXPECTED_TYPES.update({f: "unknown" for f in ("zeroblob", "randomblob", "unhex", "jsonb", "jsonb_extract", "jsonb_array",
                                               "jsonb_object", "jsonb_set", "jsonb_insert", "jsonb_replace",
                                               "jsonb_remove", "jsonb_patch", "jsonb_group_array", "jsonb_group_object",
                                               "load_extension")})
EXPECTED_TYPES["json_quote"] = "text"                # rc19: owner ruling (SQLite returns text)
EXPECTED_TYPES.update({f: "text" for f in ("json", "json_object", "json_array", "json_type", "json_set", "json_insert",
                                            "json_replace", "json_remove", "json_patch", "json_pretty",
                                            "json_group_array", "json_group_object")})
EXPECTED_TYPES.update({f: "num" for f in ("json_valid", "json_array_length", "json_error_position")})
EXPECTED_TYPES.update({"json_extract": "mixed"})

W = " OVER (ORDER BY id)"
# (function, sample call, the sample's type, derived from the declared text column code)
SAMPLES = [
    ("upper", "upper(code)", "text", True), ("lower", "lower(code)", "text", True), ("trim", "trim(code)", "text", True),
    ("ltrim", "ltrim(code)", "text", True), ("rtrim", "rtrim(code)", "text", True),
    ("replace", "replace(code, 'a', 'b')", "text", True), ("quote", "quote(code)", "text", True),
    ("hex", "hex(code)", "text", True), ("char", "char(65)", "text", False), ("date", "date('2026-01-01')", "text", False),
    ("time", "time('12:00')", "text", False), ("datetime", "datetime('2026-01-01')", "text", False),
    ("strftime", "strftime('%Y', '2026-01-01')", "numeric-date-text", False),  # rc24: numeric date parts
    ("strftime", "strftime('%Y-%m', '2026-01-01')", "text", False),
    ("timediff", "timediff('2026-01-02', '2026-01-01')", "text", False), ("typeof", "typeof(code)", "text", True),
    ("printf", "printf('%s', code)", "text", True), ("format", "format('%s', code)", "text", True),
    ("group_concat", "group_concat(code)", "text", True), ("string_agg", "string_agg(code, ',')", "text", True),
    ("soundex", "soundex(code)", "text", True), ("concat", "concat(code, 'x')", "text", True),
    ("concat_ws", "concat_ws('-', code, 'x')", "text", True), ("unistr", "unistr('a')", "text", False),
    ("unistr_quote", "unistr_quote('a')", "text", False), ("sqlite_version", "sqlite_version()", "text", False),
    ("sqlite_source_id", "sqlite_source_id()", "text", False),
    ("sqlite_compileoption_get", "sqlite_compileoption_get(0)", "text", False),
    ("abs", "abs(amount)", "num", False), ("round", "round(amount)", "num", False), ("ceil", "ceil(amount)", "num", False),
    ("ceiling", "ceiling(amount)", "num", False), ("floor", "floor(amount)", "num", False),
    ("trunc", "trunc(amount)", "num", False), ("sqrt", "sqrt(amount)", "num", False), ("pow", "pow(amount, 2)", "num", False),
    ("power", "power(amount, 2)", "num", False), ("exp", "exp(1)", "num", False), ("ln", "ln(amount)", "num", False),
    ("log", "log(amount)", "num", False), ("log2", "log2(amount)", "num", False), ("log10", "log10(amount)", "num", False),
    ("mod", "mod(amount, 2)", "num", False), ("sign", "sign(amount)", "num", False), ("sin", "sin(amount)", "num", False),
    ("cos", "cos(amount)", "num", False), ("tan", "tan(amount)", "num", False), ("asin", "asin(0.5)", "num", False),
    ("acos", "acos(0.5)", "num", False), ("atan", "atan(amount)", "num", False), ("atan2", "atan2(amount, 1)", "num", False),
    ("sinh", "sinh(1)", "num", False), ("cosh", "cosh(1)", "num", False), ("tanh", "tanh(1)", "num", False),
    ("asinh", "asinh(1)", "num", False), ("acosh", "acosh(2)", "num", False), ("atanh", "atanh(0.5)", "num", False),
    ("degrees", "degrees(1)", "num", False), ("radians", "radians(1)", "num", False), ("pi", "pi()", "num", False),
    ("sum", "sum(amount)", "num", False), ("avg", "avg(amount)", "num", False), ("total", "total(amount)", "num", False),
    ("count", "count(*)", "num", False), ("length", "length(code)", "num", True),
    ("octet_length", "octet_length(code)", "num", True), ("instr", "instr(code, '1')", "num", True),
    ("unicode", "unicode(code)", "num", True), ("random", "random()", "num", False),
    ("julianday", "julianday('2026-01-01')", "num", False), ("unixepoch", "unixepoch('2026-01-01')", "num", False),
    ("changes", "changes()", "num", False), ("total_changes", "total_changes()", "num", False),
    ("last_insert_rowid", "last_insert_rowid()", "num", False), ("row_number", "row_number()" + W, "num", False),
    ("rank", "rank()" + W, "num", False), ("dense_rank", "dense_rank()" + W, "num", False),
    ("percent_rank", "percent_rank()" + W, "num", False), ("cume_dist", "cume_dist()" + W, "num", False),
    ("ntile", "ntile(2)" + W, "num", False), ("median", "median(amount)", "num", False),
    ("stdev", "stdev(amount)", "num", False), ("variance", "variance(amount)", "num", False),
    ("percentile", "percentile(amount, 50)", "num", False), ("percentile_cont", "percentile_cont(amount, 0.5)", "num", False),
    ("percentile_disc", "percentile_disc(amount, 0.5)", "num", False), ("glob", "glob('1*', code)", "num", True),
    ("like", "like('1%', code)", "num", True), ("sqlite_compileoption_used", "sqlite_compileoption_used('THREADSAFE')", "num", False),
    ("coalesce", "coalesce(code, 'x')", "text", True), ("coalesce", "coalesce(amount, 0)", "num", False),
    ("coalesce", "coalesce(code, 0)", "mixed", True), ("ifnull", "ifnull(code, 'x')", "text", True),
    ("ifnull", "ifnull(amount, 0)", "num", False), ("min", "min(code)", "text", True), ("min", "min(amount, 1)", "num", False),
    ("max", "max(code, 'a')", "text", True), ("max", "max(amount)", "num", False),
    ("any_value", "any_value(code)", "text", True),
    ("nullif", "nullif(code, 'x')", "text", True), ("nullif", "nullif(amount, 0)", "num", False),
    ("likely", "likely(code)", "text", True), ("unlikely", "unlikely(amount)", "num", False),
    ("likelihood", "likelihood(code, 0.5)", "text", True), ("first_value", "first_value(code)" + W, "text", True),
    ("last_value", "last_value(amount)" + W, "num", False), ("nth_value", "nth_value(code, 1)" + W, "text", True),
    ("iif", "iif(amount > 1, code, 'x')", "text", True), ("iif", "iif(amount > 1, amount, 0)", "num", False),
    ("if", "if(amount > 1, code, 'x')", "text", True),
    ("lag", "lag(code)" + W, "text", True), ("lag", "lag(code, 1, '0')" + W, "text", True),
    ("lag", "lag(amount, 1, 0)" + W, "num", False), ("lead", "lead(code, 1, 'z')" + W, "text", True),
    ("lead", "lead(amount)" + W, "num", False),
    ("substr", "substr(code, 1, 1)", "text", True), ("substr", "substr(zeroblob(2), 1, 1)", "unknown", False),
    ("substring", "substring(code, 1, 2)", "text", True),
    ("zeroblob", "zeroblob(1)", "unknown", False), ("randomblob", "randomblob(1)", "unknown", False),
    ("unhex", "unhex('41')", "unknown", False),
    # rc18: JSON typing (owner ruling 5)
    ("json", "json('{\"a\": 1}')", "text", False),
    ("jsonb", "jsonb('{\"a\": 1}')", "unknown", False), ("json_extract", "json_extract('{\"a\": 1}', '$.a')", "mixed", False),
    ("json_extract", "json_extract(code, '$')", "mixed", True),
    ("jsonb_extract", "jsonb_extract('{\"a\": 1}', '$.a')", "unknown", False), ("json_quote", "json_quote(code)", "text", True),
    ("json_array", "json_array(code)", "text", True), ("json_object", "json_object('k', amount)", "text", False),
    ("json_type", "json_type('{\"a\": 1}')", "text", False), ("json_group_array", "json_group_array(code)", "text", True),
    ("json_group_object", "json_group_object(id, amount)", "text", True),
    ("json_set", "json_set('{}', '$.a', 1)", "text", False), ("json_insert", "json_insert('{}', '$.a', 1)", "text", False),
    ("json_replace", "json_replace('{\"a\": 1}', '$.a', 2)", "text", False),
    ("json_remove", "json_remove('{\"a\": 1}', '$.a')", "text", False),
    ("json_patch", "json_patch('{}', '{\"a\": 1}')", "text", False), ("json_pretty", "json_pretty('{}')", "text", False),
    ("json_valid", "json_valid('{}')", "num", False), ("json_array_length", "json_array_length('[1]')", "num", False),
    ("json_error_position", "json_error_position('{}')", "num", False),
    ("jsonb_array", "jsonb_array(1)", "unknown", False), ("jsonb_object", "jsonb_object('a', 1)", "unknown", False),
    ("jsonb_set", "jsonb_set('{}', '$.a', 1)", "unknown", False), ("jsonb_insert", "jsonb_insert('{}', '$.a', 1)", "unknown", False),
    ("jsonb_replace", "jsonb_replace('{}', '$.a', 1)", "unknown", False), ("jsonb_remove", "jsonb_remove('{}', '$.a')", "unknown", False),
    ("jsonb_patch", "jsonb_patch('{}', '{}')", "unknown", False), ("jsonb_group_array", "jsonb_group_array(amount)", "unknown", False),
    ("jsonb_group_object", "jsonb_group_object(id, amount)", "unknown", True),
    # functions outside the table are unknown
    ("(not in the table)", "nosuch_fn(code)", "unknown", True), ("(not in the table)", "nosuch_fn(amount)", "unknown", False),
]
# lag / lead with a default of another type: refused by the window-default rule whatever the operand
ALWAYS_REFUSED = ["lag(code, 1, 0)" + W, "lead(code, 1, 0)" + W]
OPERANDS = (("5", "num"), ("'x'", "text"))
SITES = ("=", "==", "!=", "<>", "<", "<=", ">", ">=", "IS", "IS NOT", "BETWEEN", "IN", "CASE")


def sweep_query(call, opnd, site):
    if site == "BETWEEN":
        e = f"{call} BETWEEN {opnd} AND {opnd}"
    elif site == "IN":
        e = f"{call} IN ({opnd})"
    elif site == "CASE":
        e = f"CASE {call} WHEN {opnd} THEN 1 ELSE 0 END"
    else:
        e = f"{call} {site} {opnd}"
    return f"SELECT ({e}) AS r FROM o"


def expected_refused(kind, dt, okind):
    if kind == "numeric-date-text":
        return okind != "text"  # rc24.1 (KL-S1): comparison with a number is refused; text with text still passes
    if kind == "mixed":
        return True                               # rc18: text or a number is refused wherever its type matters
    if kind == okind:
        return False
    if kind in ("text", "num"):
        return True
    return True                                   # rc19: unknown is refused next to any typed operand


def _have():
    c = sqlite3.connect(":memory:")
    try:
        return {r[0] for r in c.execute("SELECT name FROM pragma_function_list")}
    finally:
        c.close()


class GeneratedSweep(unittest.TestCase):
    def test_gate_table_equals_the_tests_table(self):                                     # rc16-fail
        self.assertEqual(getattr(ST, "FUNC_TYPES", None), EXPECTED_TYPES)

    def test_every_table_function_has_a_sample(self):
        names = {s[0] for s in SAMPLES}
        self.assertEqual(sorted(f for f in EXPECTED_TYPES if f not in names), ["load_extension"])

    def test_every_function_against_a_number_and_a_text_operand_under_every_site(self):   # rc16-fail
        have, bad, n = _have(), [], 0
        for fn, call, kind, dt in SAMPLES:
            for opnd, okind in OPERANDS:
                for site in SITES:
                    q = sweep_query(call, opnd, site)
                    n += 1
                    h, p = SP.run_on_fixture(q, T, NUM, TXT)
                    typed = h is None and any(m in (p or "") for m in TYPE_MSG)
                    if expected_refused(kind, dt, okind):
                        if not typed:
                            bad.append(("should be refused", q, (p or "")[:120]))
                    else:
                        avail = fn in have                # a function this SQLite lacks fails for that reason
                        if typed:
                            bad.append(("type-refused but allowed", q, (p or "")[:160]))
                        elif avail and h is None:
                            bad.append(("allowed but did not run", q, (p or "")[:160]))
        self.assertGreaterEqual(n, len(SAMPLES) * 2 * len(SITES))
        self.assertEqual(bad, [])

    def test_mixed_window_defaults_are_refused_under_every_site(self):                    # rc16-fail
        bad = []
        for call in ALWAYS_REFUSED:
            for opnd, _k in OPERANDS:
                for site in SITES:
                    q = sweep_query(call, opnd, site)
                    h, p = SP.run_on_fixture(q, T, NUM, TXT)
                    if h is not None or not any(m in (p or "") for m in TYPE_MSG):
                        bad.append(q)
        self.assertEqual(bad, [])


REFUSED = {
    # rc18 (owner ruling 1/5): moved from VALID; json_extract can return text or a number
    "json_extract vs number column": "SELECT id FROM o WHERE json_extract('{\"a\": 1}', '$.a') = amount",
    "cte upper vs number": "WITH w AS (SELECT id, upper(code) AS k FROM o) SELECT id FROM w WHERE k > 1",
    "nested cte": "WITH a AS (SELECT id, lower(code) AS k FROM o), b AS (SELECT k AS j FROM a) SELECT j FROM b WHERE j = 1",
    "cte renamed columns": "WITH w(i, k) AS (SELECT id, trim(code) FROM o) SELECT i FROM w WHERE k < 3",
    "subquery column": "SELECT id FROM (SELECT id, upper(code) AS k FROM o) WHERE k BETWEEN 1 AND 2",
    "compound branch": "SELECT k FROM (SELECT upper(code) AS k FROM o UNION ALL SELECT 'x') WHERE k = 1",
    "values row": "SELECT column1 FROM (VALUES (upper('a')), ('b')) WHERE column1 = 1",
    "using key derived text vs number": "WITH a AS (SELECT upper(code) AS k FROM o), b AS (SELECT amount AS k FROM p) SELECT k FROM a JOIN b USING (k)",
    "on key derived text vs number": "SELECT o.id FROM o JOIN p ON upper(o.code) = p.amount",
    "case when derived": "SELECT CASE upper(code) WHEN 1 THEN 'y' ELSE 'n' END FROM o",
    "in list derived": "SELECT id FROM o WHERE upper(code) IN (1, 2)",
    "in subquery derived": "SELECT id FROM o WHERE upper(code) IN (SELECT amount FROM p)",
    "scalar subquery derived": "SELECT id FROM o WHERE (SELECT upper(code) FROM p LIMIT 1) > 2",
    "alias in order by not a comparison but where": "SELECT id, upper(code) AS k FROM o WHERE upper(code) >= 0",
    "lead default number": "SELECT lead(code, 1, 0) OVER (ORDER BY id) FROM o",
    "unknown derived vs text": "SELECT id FROM o WHERE unhex(code) = 'x'",               # rc19: json_quote is text
    "unknown not derived vs number": "SELECT id FROM o WHERE unhex(amount) = amount",    # rc19: moved from VALID
    "unknown cte derived vs literal": "WITH w AS (SELECT coalesce(code, 0) AS k FROM o) SELECT * FROM w WHERE k = 'a'",
    "cast blob of code": "SELECT id FROM o WHERE CAST(code AS BLOB) = 'a'",
    "quoted literal vs number column": "SELECT id FROM o WHERE amount = '10'",
    "number column vs text column": "SELECT o.id FROM o JOIN p ON o.amount = p.code",
    "concat vs number": "SELECT id FROM o WHERE code || '' = 10",
    "derived text in arithmetic": "SELECT id FROM o WHERE upper(code) + 0 > 5",
    "derived text in a numeric function": "SELECT abs(trim(code)) FROM o",
    "derived text as a truth value": "SELECT id FROM o WHERE upper(code)",
    "derived text cast to a number": "SELECT CAST(upper(code) AS INTEGER) FROM o",
    "derived cte column in arithmetic": "WITH w AS (SELECT upper(code) AS k FROM o) SELECT k * 2 FROM w",
    "recursive cte derived column": "WITH RECURSIVE r(n, k) AS (SELECT 1, 'a' UNION ALL SELECT n + 1, upper(k) FROM r WHERE n < 3) SELECT n FROM r WHERE k = 1",
    "alias used in where": "SELECT id, upper(code) AS k FROM o WHERE k = 1",
}
VALID = {
    "text literal": "SELECT id FROM o WHERE code = '10'",
    "derived text vs text": "SELECT id FROM o WHERE upper(code) = 'Z'",
    "cte derived text vs text": "WITH w AS (SELECT id, upper(code) AS k FROM o) SELECT id FROM w WHERE k > 'M'",
    "length vs number": "SELECT id FROM o WHERE length(code) = 3",
    "number vs number": "SELECT id FROM o WHERE amount BETWEEN 1 AND 5",
    "cast amount to text vs code": "SELECT id FROM o WHERE CAST(amount AS TEXT) = code",
    "lag text default": "SELECT id FROM (SELECT id, lag(code, 1, '') OVER (ORDER BY id) AS p FROM o) WHERE p = ''",
    "lag number default": "SELECT id FROM (SELECT id, lag(amount, 1, 0) OVER (ORDER BY id) AS p FROM o) WHERE p > 1",
    # rc19: "unknown not derived vs number" moved to REFUSED (unknown next to a number is refused, owner ruling)
    "text json_quote vs text": "SELECT id FROM o WHERE json_quote(code) = 'x'",
    "coalesce text": "SELECT id FROM o WHERE coalesce(code, '') = 'Z'",
    "using text keys": "SELECT id FROM o JOIN p USING (id, code)",
    "in subquery text": "SELECT id FROM o WHERE code IN (SELECT code FROM p)",
    "case text": "SELECT CASE code WHEN 'Z' THEN 1 ELSE 0 END FROM o",
    "null comparisons": "SELECT id FROM o WHERE upper(code) = NULL OR amount IS NULL OR code IS NOT NULL",
    "compound text": "SELECT k FROM (SELECT upper(code) AS k FROM o UNION ALL SELECT 'x') WHERE k = 'x'",
    "date text": "SELECT id FROM o WHERE date('2026-01-01') > '2025-12-31'",
    "count number": "SELECT count(*) FROM o HAVING count(*) > 1",
    "window rank number": "SELECT id FROM (SELECT id, rank() OVER (ORDER BY amount) AS r FROM o) WHERE r <= 2",
    "length arithmetic": "SELECT id FROM o WHERE length(code) + 1 > 2",
    "derived text in a truth comparison": "SELECT iif(upper(code) = 'Z', 1, 0) FROM o",
}


class Shapes(unittest.TestCase):
    def test_f1_shapes_are_refused(self):                                                 # rc16-fail
        bad = {}
        for n, q in REFUSED.items():
            h, p = R22.sql_run(q, T, NUM, TXT)
            if h is not None or not any(m in (p or "") for m in TYPE_MSG):
                bad[n] = (h, (p or "")[:160])
        self.assertEqual(bad, {})

    def test_valid_shapes_pass(self):
        bad = {}
        for n, q in VALID.items():
            h, p = SP.run_on_fixture(q, T, NUM, TXT)
            if h is None:
                bad[n] = (p or "")[:200]
        self.assertEqual(bad, {})


if __name__ == "__main__":
    unittest.main()
