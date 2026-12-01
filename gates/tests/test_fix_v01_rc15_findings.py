"""rc15 (review recheck v14): the v14 findings as reproductions, each with its wrong-result twin.

v14 found on rc14: (A1) a compound subquery was judged by its first SELECT only, so SELECT '' ... UNION ALL SELECT amount
let a text column be ordered against a number; (A2) code = (SELECT * FROM n) and a USING/NATURAL key that is text on one
side and a number on the other were not typed; (A3) a row-value subquery inside redundant brackets was refused as a width
mismatch; (A4) os.path.join('shared', 'limits.json',) with a trailing comma escaped the literal scan; (A5) a file the
fixture runs only wrote (a cache) and real runs read on another branch was neither refused nor hashed; (A6) a table in
.json or .csv.gz read directly was traced but never typed; (A7) a directly read .tsv was told to become a run table,
which accepts CSV files only. Owner decision (rc15): replace() is allowed in the SELECT-only guard; every write stays
refused. Owner ruling (rc15): fail closed; a change that accepts more (A3, A4's formatting, replace(), write-only
literals) comes with a test that the wrong-result twin is still refused. Synthetic tables and files only. Tests marked
rc14-fail fail on rc14 (dce140f) and pass on rc15; unmarked tests are controls."""
from __future__ import annotations

import unittest

from gates import sql_preflight as SP
from gates import sql_select_only as S
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_rc11_m6_traced import PY, PY_IO
from gates.tests.test_fix_v01_rc13_m6_types_literals import _Typed


def _t(h, rows):
    return (h, [dict(zip(h, r)) for r in rows])


T = {"o": _t(["id", "code", "amount"], [["a", "5", "10"], ["b", "Z", "3"], ["c", "010", "10"]]),
     "n": _t(["amount"], [["10"]]), "b": _t(["id", "amount"], [["a", "10"]]), "m": _t(["k"], [["10"]])}
NUM, TXT = ["o.amount", "n.amount", "b.amount", "m.k"], ["o.id", "o.code", "b.id"]


def run(q):
    return SP.run_on_fixture(q, T, NUM, TXT)


class SqlFindings(unittest.TestCase):
    def assertRefusedFor(self, q, col="o.code", what="declared as text but used as a number"):
        r = run(q)
        self.assertIsNone(r[0], q)
        self.assertIn(f"{col} {what}", r[1])
        return r[1]

    def test_a1_every_branch_of_a_compound_subquery_is_judged(self):                     # rc14-fail
        self.assertRefusedFor("SELECT id FROM o WHERE code > (SELECT '' WHERE 0 UNION ALL SELECT amount FROM n)")
        self.assertRefusedFor("SELECT id FROM o WHERE code > (VALUES (10))")

    def test_a1_sibling_computed_number_through_a_cte(self):                              # rc14-fail
        self.assertRefusedFor("WITH c AS (SELECT amount + 0 AS x FROM n) SELECT id FROM o, c WHERE code > c.x")

    def test_a1_text_branches_still_pass(self):
        # rc19: positional ORDER BY is refused (owner ruling); the compound orders by its column name
        self.assertIsNotNone(run("SELECT id FROM o WHERE code > (SELECT 'A' AS k UNION ALL SELECT MIN(code) FROM o "
                                 "ORDER BY k LIMIT 1)")[0])

    def test_a2_star_in_a_compared_subquery_is_refused_with_list_the_columns(self):      # rc14-fail
        r = run("SELECT id FROM o WHERE code = (SELECT * FROM n)")
        self.assertIsNone(r[0])
        self.assertIn("SELECT * inside a subquery used in a comparison: list the columns", r[1])

    def test_a2_star_repair_is_typed(self):
        # following the repair (list the column) exposes the number column, which is then refused
        self.assertRefusedFor("SELECT id FROM o WHERE code = (SELECT amount FROM n)")

    def test_exists_with_star_still_passes(self):
        self.assertIsNotNone(run("SELECT id FROM o WHERE EXISTS (SELECT * FROM n)")[0])

    def test_a2_using_and_natural_keys_are_typed_like_on(self):                           # rc14-fail
        for q in ("SELECT id FROM (SELECT id, code AS k FROM o) JOIN m USING (k)",
                  "SELECT id FROM (SELECT id, code AS k FROM o) NATURAL JOIN m"):
            msg = self.assertRefusedFor(q)
            self.assertIn("USING/NATURAL join key k with a number column", msg)
            self.assertIn("join with ON instead of USING/NATURAL", msg)

    def test_a2_using_repair_passes_and_text_keys_pass(self):
        self.assertIsNotNone(run("SELECT x.id FROM (SELECT id, code AS k FROM o) x JOIN m ON x.k = CAST(m.k AS TEXT)")[0])
        self.assertIsNotNone(run("SELECT b.amount FROM o JOIN b USING (id)")[0])

    def test_a2_sibling_case_when_is_typed_like_equality(self):                           # rc14-fail
        self.assertRefusedFor("SELECT CASE code WHEN amount THEN 1 ELSE 0 END AS x FROM o")

    def test_a3_redundant_brackets_around_a_row_subquery(self):                           # rc14-fail
        self.assertEqual(run("SELECT id FROM b WHERE (id, amount) = ((SELECT id, amount FROM b))"), (["id"], [["a"]]))

    def test_a3_twin_brackets_do_not_hide_a_number(self):                                 # rc14-fail
        self.assertRefusedFor("SELECT id FROM o WHERE (code, id) = ((SELECT amount, id FROM b))")
        r = run("SELECT id FROM b WHERE (id, amount) = ((SELECT id FROM b))")
        self.assertIsNone(r[0])
        self.assertIn("same number of values", r[1])


class ReplaceAllowed(unittest.TestCase):
    def test_replace_function_is_allowed(self):                                           # rc14-fail
        for q in ("SELECT replace(code, '0', '') AS c FROM o", "SELECT REPLACE (code, 'a', 'b') FROM o",
                  "SELECT id FROM o WHERE 1 OR replace(code, 'x', 'y') = code"):
            self.assertEqual(S.lint(q), [], q)
        self.assertIsNotNone(run("SELECT replace(code, '0', '') AS c FROM o")[0])

    def test_twin_every_write_named_after_replace_is_refused(self):
        for q in ("REPLACE INTO o VALUES (1)", "REPLACE INTO o (id) VALUES ('x')", "INSERT OR REPLACE INTO o VALUES (1)",
                  "UPDATE OR REPLACE o SET id = 'x'", "WITH x AS (SELECT 1) REPLACE INTO o (id) SELECT * FROM x",
                  "WITH x AS (SELECT 1) INSERT OR REPLACE INTO o SELECT * FROM x", "SELECT 1; REPLACE INTO o VALUES (1)",
                  "CREATE TABLE z (a TEXT UNIQUE ON CONFLICT REPLACE)", "SELECT id FROM o ON CONFLICT REPLACE"):
            self.assertTrue(S.lint(q), q)

    def test_twin_engine_authorizer_refuses_a_replace_write(self):
        # the second layer: even past the lint, the read-only authorizer denies the write
        import sqlite3
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE o (id TEXT)")
        con.set_authorizer(S._authorizer)
        with self.assertRaises(sqlite3.DatabaseError):
            con.execute("REPLACE INTO o VALUES ('x')")
        self.assertEqual(con.execute("SELECT replace('a-b', '-', '')").fetchall(), [("ab",)])


class ProducerFindings(_Typed):
    HEAD = "import os, json\nT = 0\nif os.environ.get('NEVER_ON_FIXTURES'):\n"

    def test_a4_trailing_comma_join_is_scanned(self):                                     # rc14-fail
        F.wt(self.r, "shared/limits.json", '{"t": 0}')
        F.wt(self.r, PY, self.HEAD + "    T = json.load(open(os.path.join('shared', 'limits.json',)))['t']\n" + PY_IO)
        self.assertIn("names shared/limits.json", self.typed(PY) or "")

    def test_a5_cache_written_on_fixtures_and_read_on_another_branch_is_refused(self):    # rc14-fail
        F.wt(self.r, PY, "import os, json\nT = 0\nos.makedirs('cache', exist_ok=True)\n"
                         "if os.environ.get('NEVER_ON_FIXTURES'):\n    T = json.load(open('cache/limits.json'))['t']\n"
                         "else:\n    json.dump({'t': 0}, open('cache/limits.json', 'w'))\n" + PY_IO)
        self.assertIn("names cache/limits.json", self.typed(PY) or "")

    def test_a5_written_only_log_is_not_a_read(self):
        F.wt(self.r, PY, "import os\nT = 0\nos.makedirs('logs', exist_ok=True)\n"
                         "open(os.path.join('logs', 'run.txt'), 'w').write('x')\n" + PY_IO)
        self.assertIsNone(self.typed(PY))

    def test_a5_twin_a_written_log_also_named_as_a_read_is_refused(self):                 # rc14-fail
        F.wt(self.r, PY, "import os\nT = 0\nos.makedirs('logs', exist_ok=True)\n"
                         "open(os.path.join('logs', 'run.txt'), 'w').write('x')\n"
                         "if os.environ.get('NEVER_ON_FIXTURES'):\n    T = len(open('logs/run.txt').read())\n" + PY_IO)
        self.assertIn("names logs/run.txt", self.typed(PY) or "")

    def test_a6_json_and_compressed_tables_read_directly_are_refused(self):               # rc14-fail
        F.wt(self.r, "fixtures/lookup.json", '[{"t": 0}]')
        F.wt(self.r, PY, "import json\nT = json.load(open('fixtures/lookup.json'))[0]['t']\n" + PY_IO)
        p = self.typed(PY) or ""
        self.assertIn("read ['fixtures/lookup.json'] directly", p)
        self.assertIn("convert each to a CSV under fixtures/", p)

    def test_a7_tsv_refusal_names_a_repair_that_works(self):                              # rc14-fail
        F.wt(self.r, "fixtures/lookup.tsv", "t\n0\n")
        F.wt(self.r, PY, "import csv\nT = float(next(csv.DictReader(open('fixtures/lookup.tsv'), delimiter='\\t'))['t'])\n"
             + PY_IO)
        p = self.typed(PY) or ""
        self.assertIn("convert each to a CSV under fixtures/ if it is not one, add it to the run's tables", p)


if __name__ == "__main__":
    unittest.main()
