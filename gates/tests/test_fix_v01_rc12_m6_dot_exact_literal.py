"""rc12 (review recheck v11, M6): dot folders traced and hashed, exact output text, literal paths the trace never saw.

v11 found on rc11: (N4) tracing skipped dot folders, so an edit to .settings/fmt.json that changed an identifier from
"1.50" to "1.5" kept the hash, and the recorded-output and expected-result comparisons (numbers by value) still passed;
(R2) a file read only on a branch the fixtures never take was neither hashed nor refused. rc12 (owner decisions): dot
folders and dot files inside the project are traced and hashed (only .git and the interpreter's bytecode caches and
package libraries are skipped); the gate's run must reproduce the recorded output exactly as text; a check may declare
text_output_columns, compared exactly as text with the expected result; a project file named by a literal path in the
producer, its helpers or the code it loaded that no traced run opened is refused unless declared in producer.reads
(hashed, data tables included) or producer.helpers. Synthetic files in temporary folders only. Tests marked rc11-fail
fail on rc11 (43ec493) and pass on rc12; unmarked tests are controls."""
# rc13 (review recheck v12): explicit types, no inference. Gate calls go through fixture_project.run_typed / typed, which
# write out in the test's contract the declarations this test left implicit (undeclared input columns were text and
# undeclared output columns were compared by value on rc4-rc12); the gate itself now refuses any missing declaration.
from __future__ import annotations

import shutil
import tempfile
import unittest

from gates import check_contract as CC
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_rc11_m6_traced import PY, PY_IO, R_IO, RP, _Base

FMT_PY = ("import csv, json, os\n"
          "cfg = json.load(open(CFG))\n"
          "rows = list(csv.DictReader(open(os.environ['GATE_TABLE_orders'], newline='')))\n"
          "with open(os.environ['GATE_OUTPUT'], 'w', newline='') as fh:\n"
          "    w = csv.writer(fh); w.writerow(['label'])\n"
          "    for r in rows:\n"
          "        if float(r['amount']) < 0:\n"
          "            w.writerow([format(float(r['amount']) + 0.5, '.%df' % cfg['digits'])])\n")


class DotFolders(_Base):
    def test_v11_n4_reproduction_dot_folder_config_is_traced(self):                     # rc11-fail
        F.wt(self.r, ".settings/fmt.json", '{"t": 0}')
        F.wt(self.r, PY, "import json\nT = json.load(open('.settings/fmt.json'))['t']\n" + PY_IO)
        self.refused_outside(PY, ".settings/fmt.json")
        self.stale_after_edit(PY, ".settings/fmt.json", '{"t": 1}', reads=[".settings"])

    def test_dot_folder_in_the_producer_folder_is_hashed(self):                         # rc11-fail
        F.wt(self.r, "analysis/checks/.cfg/t.json", '{"t": 0}')
        F.wt(self.r, PY, "import json\nT = json.load(open('analysis/checks/.cfg/t.json'))['t']\n" + PY_IO)
        # rc15 (review recheck v14): a settings file is declared in producer.reads before it is read; undeclared it is refused
        self.assertIn("without declaring them", self.check(PY) or "")
        self.stale_after_edit(PY, "analysis/checks/.cfg/t.json", '{"t": 1}', reads=["analysis/checks/.cfg/t.json"])

    def test_r_dot_file_is_traced(self):                                                # rc11-fail
        F.wt(self.r, ".limits", "0\n")
        F.wt(self.r, RP, "T <- as.numeric(readLines('.limits'))\n" + R_IO)
        self.refused_outside(RP, ".limits")

    def test_git_folder_is_not_hashed(self):
        F.wt(self.r, ".git/HEAD", "ref: refs/heads/main\n")
        F.wt(self.r, PY, "T = 0\nopen('.git/HEAD').read()\n" + PY_IO)
        self.assertIsNone(self.check(PY))


class ExactOutputs(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc12exact-")
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        self.t_rows, self.t_none = w("neg_in.csv", "order_id,amount\no1,1\no2,10\n"), w("pos_in.csv", "order_id,amount\no1,5\n")
        F.wt(self.r, "analysis/checks/fmt.json", '{"digits": 2}')
        F.wt(self.r, PY, FMT_PY.replace("CFG", "'analysis/checks/fmt.json'").replace("< 0", "< 2"))

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def check(self, recorded, expected, tout=None):
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        sha = [CC.traced_closure(self.r, PY, {"orders": t["path"]})["sha"] for t in (self.t_rows, self.t_none)]
        runs = [{"tables": {"orders": self.t_rows}, "output": w("out/rows.csv", recorded),
                 "expected": w("exp_rows.csv", expected), "producer_sha256": sha[0]},
                {"tables": {"orders": self.t_none}, "output": w("out/none.csv", "label\n"),
                 "expected": w("exp_none.csv", "label\n"), "producer_sha256": sha[1]}]
        # rc15 (review recheck v14): the settings file fmt.json is declared in producer.reads (an undeclared settings file is refused)
        x = {"id": "C_lab", "rule": "label small amounts", "columns": ["label"],
             "producer": {"path": PY, "reads": ["analysis/checks/fmt.json"]},
             "kind": "check", "fixture_outputs": runs}
        if tout is not None:
            x["text_output_columns"] = tout
        return CC._producer_problem(self.r, F.typed(self.r, x), None, None)[0]

    def test_control_exact_outputs_pass(self):
        self.assertIsNone(self.check("label\n1.50\n", "label\n1.50\n", ["label"]))

    def test_v11_n4_reproduction_recorded_output_compared_exactly(self):                # rc11-fail
        p = self.check("label\n1.5\n", "label\n1.5\n") or ""
        self.assertIn("differs from the recorded output", p)

    def test_text_output_column_compared_exactly_with_expected(self):                   # rc11-fail
        self.assertIsNone(self.check("label\n1.50\n", "label\n1.5\n"))         # undeclared: numbers by value
        p = self.check("label\n1.50\n", "label\n1.5\n", ["label"]) or ""
        self.assertIn("differs from the expected result", p)
        self.assertIn("compared exactly as text", p)

    def test_text_output_columns_must_name_output_columns(self):                        # rc11-fail
        self.assertIn("not output columns", self.check("label\n1.50\n", "label\n1.50\n", ["nope"]) or "")
        self.assertIn("must be a list", self.check("label\n1.50\n", "label\n1.50\n", "label") or "")

    def test_sql_producer_text_output_columns(self):                                    # rc11-fail
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        t1, t2 = w("c1.csv", "code\n1.50\nAB\n"), w("c2.csv", "code\nAB\n")
        x = {"id": "C_sql", "kind": "check", "text_output_columns": ["code"], "fixture_runs": [
            {"tables": {"c": t1}, "expected": w("ce1.csv", "code\n1.5\n"), "text_columns": ["c.code"]},
            {"tables": {"c": t2}, "expected": w("ce2.csv", "code\n"), "text_columns": ["c.code"]}]}
        q = "SELECT code FROM c WHERE LENGTH(code) = 4"
        self.assertIn("differs from the expected result", CC.sql_result_problem(self.r, F.typed(self.r, x), q, "sql/c.sql") or "")
        x["fixture_runs"][0]["expected"] = w("ce1b.csv", "code\n1.50\n")
        self.assertIsNone(CC.sql_result_problem(self.r, F.typed(self.r, x), q, "sql/c.sql"))


class LiteralPathsTheTraceNeverSaw(_Base):
    BRANCH = ("import json, os\nT = 0\n"
              "if os.environ.get('NEVER_ON_FIXTURES'):\n    T = json.load(open('shared/limits.json'))['t']\n")

    def test_v11_r2_reproduction_untaken_branch_literal_is_refused(self):               # rc11-fail
        F.wt(self.r, PY, self.BRANCH + PY_IO)
        p = self.check(PY) or ""
        self.assertIn("is not declared", p)               # rc17: hashed is not declared (message reworded)
        self.assertIn("shared/limits.json", p)

    def test_declared_untaken_branch_file_is_hashed(self):
        F.wt(self.r, PY, self.BRANCH + PY_IO)
        self.stale_after_edit(PY, "shared/limits.json", '{"t": 1}', reads=["shared/limits.json"])

    def test_declared_fixture_lookup_on_an_untaken_branch_is_hashed(self):              # rc11-fail
        F.wt(self.r, "fixtures/limits.csv", "t\n0\n")
        F.wt(self.r, PY, self.BRANCH.replace("json.load(open('shared/limits.json'))['t']",
                                             "float(open('fixtures/limits.csv').read().split()[1])") + PY_IO)
        # rc16 (review recheck v15, M6 N5): a file of rows that is not a run table is refused even when declared
        self.assertIn("a file of rows that is not one of the run's typed tables", self.check(PY) or "")
        self.assertIn("a file of rows", self.check(PY, reads=["fixtures/limits.csv"]) or "")

    def test_r_untaken_branch_literal_is_refused(self):                                 # rc11-fail
        F.wt(self.r, RP, "T <- 0\nif (nzchar(Sys.getenv('NEVER_ON_FIXTURES'))) T <- read.csv('shared/limits.csv')$t\n" + R_IO)
        self.assertIn("a file of rows", self.check(RP) or "")                         # rc16 (N5): rows, not settings

    def test_literal_that_is_read_and_unrelated_drafts_do_not_refuse(self):
        F.wt(self.r, "analysis/checks/draft.py", "open('shared/limits.json')\n")
        F.wt(self.r, PY, "import json\nT = json.load(open('shared/limits.json'))['t']\n" + PY_IO)
        self.assertIsNone(self.check(PY, reads=["shared/limits.json"]))


if __name__ == "__main__":
    unittest.main()
