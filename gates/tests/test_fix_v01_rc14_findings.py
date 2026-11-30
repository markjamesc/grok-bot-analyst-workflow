"""rc14 (review recheck v13): Codex v13's findings and the gaps the rc14 sweeps found, as reproductions.

v13 found on rc13: (N1) an R helper loaded by an absolute source() on an untaken branch was not scanned, so its own
literal dependency stayed unbound; (N2) code > CAST(amount AS TEXT), text against text, was refused with a misleading
repair; (N3) a row value compared with a scalar subquery of matching width was refused as a width mismatch; (N4) a
parenthesised USING join with an alias lost its coalescing under *; (extract) a code producer reading an extra table
directly (not one of the run's declared tables) escaped the type declarations. The rc14 sweeps also found: replace() was
refused by the SELECT-only lint with no repair (it stays refused by the pinned guard; the
message now names a repair); equality or IN between a declared text column and a NUMERIC-affinity operand (a number
column, a numeric CAST, a subquery returning one) passed although SQLite then reads the text as a number ('010' = 10);
an ordering comparison against a subquery returning a number passed; a path joined from literal parts on an untaken
branch was not scanned; a file the producer only wrote (a log) named by such a join was refused as unread. Synthetic tables and files in temporary folders only. Tests marked rc13-fail fail on rc13
(78674f1) and pass on rc14; unmarked tests are controls."""
from __future__ import annotations

import unittest

from gates import sql_preflight as SP
from gates import sql_select_only as S
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_rc11_m6_traced import PY, PY_IO, R_IO, RP
from gates.tests.test_fix_v01_rc13_m6_types_literals import TYPES, _Typed


def _t(h, rows):
    return (h, [dict(zip(h, r)) for r in rows])


O = {"o": _t(["id", "code", "amount"], [["a", "5", "10"], ["b", "Z", "3"], ["c", "010", "10"]])}
NUM, TXT = ["o.amount"], ["o.id", "o.code"]
AB = {"a": _t(["id", "amount"], [["x", "1"]]), "b": _t(["id", "amount"], [["x", "1"]])}


class SqlFindings(unittest.TestCase):
    def test_n2_text_vs_text_cast_passes(self):                                         # rc13-fail
        r = SP.run_on_fixture("SELECT id FROM o WHERE code > CAST(amount AS TEXT)", O, NUM, TXT)
        self.assertIsNotNone(r[0], r)

    def test_n2_message_names_the_number_turned_into_text(self):                        # rc13-fail (wording)
        r = SP.run_on_fixture("SELECT id FROM o WHERE code > amount", O, NUM, TXT)
        self.assertIsNone(r[0])
        self.assertIn("CAST(n AS TEXT)", r[1])

    def test_n3_row_equals_scalar_subquery_of_matching_width(self):                      # rc13-fail
        r = SP.run_on_fixture("SELECT id FROM a WHERE (id, amount) = (SELECT id, amount FROM b)", AB,
                              ["a.amount", "b.amount"], ["a.id", "b.id"])
        self.assertEqual(r, (["id"], [["x"]]))

    def test_row_width_mismatch_still_refused(self):
        r = SP.run_on_fixture("SELECT id FROM a WHERE (id, amount) = (SELECT id FROM b)", AB,
                              ["a.amount", "b.amount"], ["a.id", "b.id"])
        self.assertIsNone(r[0])
        self.assertIn("same number of values", r[1])

    def test_n4_parenthesised_using_join_with_alias(self):                               # rc13-fail
        t = {"a": _t(["id"], [["1"]]), "b": _t(["id"], [["1"]])}
        r = SP.run_on_fixture("WITH w(id) AS (SELECT * FROM (a JOIN b USING(id)) AS j) SELECT id FROM w", t, (),
                              ["a.id", "b.id"])
        self.assertEqual(r, (["id"], [["1"]]))

    def test_sweep_equality_with_a_number_column_is_refused(self):                       # rc13-fail
        # SQLite applies NUMERIC affinity to the text side: '010' = 10 would match row c
        for q in ("SELECT id FROM o WHERE code = amount", "SELECT id FROM o WHERE code IN (SELECT amount FROM o)",
                  "SELECT id FROM o WHERE code = CAST(amount AS INTEGER)"):
            r = SP.run_on_fixture(q, O, NUM, TXT)
            self.assertIsNone(r[0], q)
            self.assertIn("o.code declared as text but used as a number", r[1])

    def test_text_equality_with_literals_and_text_still_passes(self):
        # rc16 (review recheck v15, SQL N1): "code = 10" is refused now (a number literal is not provably text): code = '10' is the form
        for q in ("SELECT id FROM o WHERE code = '10'", "SELECT id FROM o WHERE code IN ('5', '010')",
                  "SELECT id FROM o WHERE code = CAST(amount AS TEXT)"):
            self.assertIsNotNone(SP.run_on_fixture(q, O, NUM, TXT)[0], q)

    def test_sweep_ordering_against_a_numeric_subquery_is_refused(self):                 # rc13-fail
        r = SP.run_on_fixture("SELECT id FROM o WHERE code > (SELECT AVG(amount) FROM o)", O, NUM, TXT)
        self.assertIsNone(r[0])
        self.assertIn("o.code", r[1])

    def test_sweep_pinned_replace_guard_names_a_repair(self):                            # rc13-fail (wording)
        # rc15 (review recheck v14): supersedes "replace() stays refused": owner decision, replace() is allowed (a read-only text
        # function); REPLACE INTO stays refused (test_replace_statement_still_refused, test_fix_v01_rc15_findings.py)
        self.assertEqual(S.lint("SELECT REPLACE(code, 'a', 'b') FROM o"), [])
        self.assertIn("'REPLACE']", " ".join(S.lint("REPLACE INTO o VALUES (1)")))

    def test_forbidden_word_names_the_quoting_repair(self):                              # rc13-fail (wording)
        self.assertIn('write it in double quotes, e.g. "comment"', " ".join(S.lint("SELECT comment FROM o")))

    def test_replace_statement_still_refused(self):
        self.assertTrue(S.lint("REPLACE INTO o VALUES (1)"))
        self.assertTrue(S.lint("WITH x AS (SELECT 1) INSERT OR REPLACE INTO o SELECT * FROM x"))


class CosmeticDeadCode(unittest.TestCase):
    def test_superseded_probe_helpers_are_removed(self):                                 # rc13-fail
        for n in ("reads_digits_as_numbers", "text_use_problems", "text_declaration_fits", "_numeric_literals",
                  "_associated_literals", "spelling_collisions", "text_function_only"):
            self.assertFalse(hasattr(SP, n), n)


class ProducerFindings(_Typed):
    HEAD_R = "T <- 0\nif (Sys.getenv('NEVER_ON_FIXTURES') != '') {\n  "

    def test_n1_absolute_r_source_helper_chain_is_scanned(self):                         # rc13-fail
        F.wt(self.r, "analysis/checks/rare.R", "K <- read.csv('shared/limits.csv')\n")
        F.wt(self.r, RP, self.HEAD_R + f"source('{self.r}/analysis/checks/rare.R')\n}}\n" + R_IO)
        p = self.typed(RP) or ""
        self.assertIn("rare.R names shared/limits.csv", p)

    def test_n1_absolute_python_helper_load_is_scanned(self):                            # rc13-fail
        F.wt(self.r, "analysis/checks/rare.py", "import json\nK = json.load(open('shared/limits.json'))\n")
        F.wt(self.r, PY, "import os, runpy\nT = 0\nif os.environ.get('NEVER_ON_FIXTURES'):\n"
                         f"    runpy.run_path('{self.r}/analysis/checks/rare.py')\n" + PY_IO)
        p = self.typed(PY) or ""
        self.assertIn("rare.py names shared/limits.json", p)

    def test_sweep_literal_parts_join_is_scanned(self):                                  # rc13-fail
        F.wt(self.r, PY, "import os, json\nT = 0\nif os.environ.get('NEVER_ON_FIXTURES'):\n"
                         "    T = json.load(open(os.path.join('shared', 'limits.json')))['t']\n" + PY_IO)
        self.assertIn("shared/limits.json", self.typed(PY) or "")

    def test_sweep_joined_write_only_log_is_not_refused(self):
        # writes are not reads: the log exists after the run, but the traced runs only opened it for writing
        F.wt(self.r, PY, "import os\nT = 0\nos.makedirs('logs', exist_ok=True)\n"
                         "open(os.path.join('logs', 'run.txt'), 'w').write('x')\n" + PY_IO)
        self.assertIsNone(self.typed(PY))

    def test_extract_read_directly_is_refused(self):                                     # rc13-fail
        F.wt(self.r, "fixtures/lookup.csv", "t\n0\n")
        F.wt(self.r, PY, "import csv\nT = float(next(csv.DictReader(open('fixtures/lookup.csv')))['t'])\n" + PY_IO)
        p = self.typed(PY) or ""
        self.assertIn("convert each to a CSV under fixtures/", p)                       # rc15 (review recheck v14): the convert repair
        self.assertIn("fixtures/lookup.csv", p)

    def test_extract_declared_as_a_run_table_passes(self):
        lk = F.wt(self.r, "fixtures/lookup.csv", "t\n0\n")
        F.wt(self.r, PY, "import csv, os\nT = float(next(csv.DictReader(open(os.environ['GATE_TABLE_lookup'])))['t'])\n"
                         + PY_IO)
        prod = PY
        import gates.check_contract as CC
        sha = [CC.traced_closure(self.r, prod, {"orders": t["path"], "lookup": lk["path"]})["sha"]
               for t in (self.t_rows, self.t_none)]
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        runs = [{"tables": {"orders": self.t_rows, "lookup": lk}, "output": w("out/rows.csv", "order_id,amount\no1,-5\n"),
                 "expected": w("neg_exp.csv", "order_id,amount\no1,-5.0\n"), "producer_sha256": sha[0]},
                {"tables": {"orders": self.t_none, "lookup": lk}, "output": w("out/none.csv", "order_id,amount\n"),
                 "expected": w("pos_exp.csv", "order_id,amount\n"), "producer_sha256": sha[1]}]
        x = {"id": "C_neg", "rule": "flag negative amounts", "producer": {"path": prod}, "columns": ["order_id", "amount"],
             "kind": "check", "fixture_outputs": runs, **TYPES, "numeric_columns": TYPES["numeric_columns"] + ["lookup.t"]}
        self.assertIsNone(CC._producer_problem(self.r, x, None, None)[0])


if __name__ == "__main__":
    unittest.main()
