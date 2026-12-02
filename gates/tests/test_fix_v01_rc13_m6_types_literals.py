"""rc13 (review recheck v12, M6): explicit types on code producers; literal paths found recursively and when absolute.

v12 found on rc12: (A6) an output column with no text declaration compared "1.50" equal to "1.5"; (A3) an absolute
project path on an untaken branch was skipped, and a helper in the producer's folder imported only on an untaken branch
was never scanned, so its own literal dependency outside the hashed files stayed unbound. rc13 (owner decisions): every
column of a code producer's input tables and every output column is declared numeric or text (missing: refused; text
compared exactly, numeric by value); the literal-path scan follows statically discovered helpers (a literal import or
source()) recursively and reads absolute paths inside the project like relative ones. Synthetic files in temporary
folders only. Tests marked rc12-fail fail on rc12 (842495e) and pass on rc13; unmarked tests are controls."""
from __future__ import annotations

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import check_contract as CC
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_rc11_m6_traced import PY, PY_IO, R_IO, RP, _Base

TYPES = {"numeric_columns": ["orders.amount"], "text_columns": ["orders.order_id"],
         "numeric_output_columns": ["amount"], "text_output_columns": ["order_id"]}


class _Typed(_Base):
    def typed(self, prod, drop=(), reads=None, outputs=None):
        sha = self.recorded(prod, reads=reads)
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        outs = outputs or ("order_id,amount\no1,-5\n", "order_id,amount\n")
        runs = [{"tables": {"orders": self.t_rows}, "output": w("out/rows.csv", outs[0]),
                 "expected": w("neg_exp.csv", "order_id,amount\no1,-5.0\n"), "producer_sha256": sha[0]},
                {"tables": {"orders": self.t_none}, "output": w("out/none.csv", outs[1]),
                 "expected": w("pos_exp.csv", "order_id,amount\n"), "producer_sha256": sha[1]}]
        p = {"path": prod, **({"reads": reads} if reads is not None else {})}
        x = {"id": "C_neg", "rule": "flag negative amounts", "producer": p, "columns": ["order_id", "amount"],
             "kind": "check", "fixture_outputs": runs, **{k: v for k, v in TYPES.items() if k not in drop}}
        return R22.producer_problem(self.r, x, None, None)[0]


class CodeProducerTypes(_Typed):
    def setUp(self):
        super().setUp()
        F.wt(self.r, PY, "T = 0\n" + PY_IO)

    def test_declared_types_pass_numeric_output_by_value(self):
        self.assertIsNone(self.typed(PY))

    def test_missing_input_declaration_is_refused(self):                                # rc12-fail
        p = self.typed(PY, drop=("text_columns",)) or ""
        self.assertIn("columns without a declared type: ['orders.order_id']", p)

    def test_v12_a6_reproduction_missing_output_declaration_is_refused(self):           # rc12-fail
        p = self.typed(PY, drop=("numeric_output_columns",)) or ""
        self.assertIn("output columns without a declared type: ['amount']", p)
        self.assertIn("text_output_columns (identifiers", p)

    def test_no_output_declarations_at_all_is_refused(self):                            # rc12-fail
        p = self.typed(PY, drop=("numeric_output_columns", "text_output_columns")) or ""
        self.assertIn("without a declared type", p)


class LiteralPathsRecursiveAndAbsolute(_Typed):
    HEAD = "import json, os\nT = 0\nif os.environ.get('NEVER_ON_FIXTURES'):\n"

    def test_v12_a3_reproduction_absolute_project_path_is_refused(self):                # rc12-fail
        F.wt(self.r, PY, self.HEAD + f"    T = json.load(open({self.r + '/shared/limits.json'!r}))['t']\n" + PY_IO)
        p = self.typed(PY) or ""
        self.assertIn("is not declared", p)               # rc17: hashed is not declared (message reworded)
        self.assertIn("shared/limits.json", p)

    def test_v12_a3_reproduction_untaken_folder_helper_is_scanned(self):                # rc12-fail
        F.wt(self.r, "analysis/checks/rarehelp.py", "import json\nK = json.load(open('shared/limits.json'))['t']\n")
        F.wt(self.r, PY, self.HEAD + "    import rarehelp\n" + PY_IO)
        p = self.typed(PY) or ""
        self.assertIn("rarehelp.py names shared/limits.json", p)

    def test_r_source_chain_on_an_untaken_branch_is_scanned(self):                      # rc12-fail
        F.wt(self.r, "analysis/checks/rare.R", "K <- read.csv('shared/limits.csv')\n")
        F.wt(self.r, RP, "T <- 0\nif (Sys.getenv('NEVER_ON_FIXTURES') != '') source('analysis/checks/rare.R')\n" + R_IO)
        p = self.typed(RP) or ""
        self.assertIn("rare.R names shared/limits.csv", p)

    def test_declared_helper_dependency_passes(self):
        F.wt(self.r, "analysis/checks/rarehelp.py", "import json\nK = json.load(open('shared/limits.json'))['t']\n")
        F.wt(self.r, PY, self.HEAD + "    import rarehelp\n" + PY_IO)
        self.assertIsNone(self.typed(PY, reads=["shared/limits.json"]))

    def test_absolute_path_outside_the_project_is_refused(self):           # rc17: was ..._is_not_named
        # rc17 (review recheck v16, M6 F2): a read's literal path must name a declared run table or settings file; a
        # system file outside the project is neither, so open('/etc/hostname') is refused now
        F.wt(self.r, PY, self.HEAD + "    T = len(open('/etc/hostname').read())\n" + PY_IO)
        self.assertIn("not a file of the project", self.typed(PY) or "")


if __name__ == "__main__":
    import unittest
    unittest.main()
