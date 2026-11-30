"""rc6 (review recheck v05, M6): producer_sha256 covers the producer and every local file it runs as code.

rc5 hashed the producer file alone, so a validation script that sources a helper (R source(), a Python local import)
kept passing on outputs recorded before the helper changed. rc6: the hash is taken over the producer, the local files it
sources or imports (recursively) and any declared producer.helpers; a dependency that cannot be resolved (a computed
source() path, a missing file, a relative import with no file, exec / dynamic import of a computed name) fails the
check. With no local dependency the hash is the file's own sha256 (records from rc5 stay valid).
Synthetic files in a temporary folder only. Tests marked rc5-fail fail on rc5 (5ad97c3) and pass on rc6."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

from gates import check_contract as CC
from gates.tests import fixture_project as F

HELPER_R = "analysis/checks/helpers.R"
HBODY = "neg <- function(d) subset(d, amount < 0)[, c('order_id', 'amount')]\n"
PBODY_R = ("source('analysis/checks/helpers.R')\nflags <- neg(orders)\n"
           "write.csv(flags, out, row.names = FALSE)  # order_id amount\n")
PROD_R = "analysis/checks/flag_negative.R"
PROD_PY = "analysis/checks/flag_negative.py"
PBODY_PY = ("from helpers_py import neg\nimport csv, os\nrows = neg(orders)  # order_id amount\n")


class _Base(unittest.TestCase):
    PROD, BODY = PROD_R, PBODY_R

    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc6m6-")
        F.wt(self.r, HELPER_R, HBODY)
        F.wt(self.r, "analysis/checks/helpers_py.py", "def neg(d):\n    return [r for r in d if r['amount'] < 0]\n")
        F.wt(self.r, self.PROD, self.BODY)
        self.t_rows = F.wt(self.r, "fixtures/neg_in.csv", "order_id,amount\no1,-5\no2,10\n")
        self.t_none = F.wt(self.r, "fixtures/pos_in.csv", "order_id,amount\no1,5\n")
        self.e_rows = F.wt(self.r, "fixtures/neg_exp.csv", "order_id,amount\no1,-5\n")
        self.e_none = F.wt(self.r, "fixtures/pos_exp.csv", "order_id,amount\n")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def closure(self, helpers=None):
        sha, files, prob = CC.producer_closure(self.r, self.PROD, helpers)
        self.assertIsNone(prob)
        return sha

    def warnings(self, helpers=None):
        """rc8: dependency tracing only warns; the hash still forms."""
        sha, files, prob = CC.producer_closure(self.r, self.PROD, helpers)
        self.assertIsNone(prob)
        return " ".join(CC.closure_warnings(self.r, self.PROD, helpers, files))

    def check(self, sha, helpers=None):
        prod = {"path": self.PROD}
        if helpers is not None:
            prod["helpers"] = helpers
        runs = []
        for tab, out, exp, n in ((self.t_rows, "order_id,amount\no1,-5\n", self.e_rows, "rows"),
                                 (self.t_none, "order_id,amount\n", self.e_none, "none")):
            o = F.wt(self.r, f"fixtures/outputs/{n}.csv", out)
            runs.append({"tables": {"orders": tab}, "output": o, "expected": exp, "producer_sha256": sha})
        x = {"id": "C_neg", "rule": "flag negative amounts", "producer": prod, "columns": ["order_id", "amount"],
             "kind": "check", "fixture_outputs": runs}
        return CC._producer_problem(self.r, x, None)[0]


class RSource(_Base):
    def test_closure_hash_passes(self):
        self.assertIsNone(self.check(self.closure()))

    def test_edited_sourced_helper_makes_the_output_stale(self):                         # rc5-fail
        sha = self.closure()
        F.wt(self.r, HELPER_R, HBODY.replace("amount < 0", "amount <= 0"))
        p = self.check(sha)
        self.assertIsNotNone(p)
        self.assertIn("stale", p)

    def test_old_file_only_hash_is_stale_when_there_are_dependencies(self):              # rc5-fail
        p = self.check(F.sha(os.path.join(self.r, self.PROD)))
        self.assertIsNotNone(p)
        self.assertIn("stale", p)

    # rc8 (review recheck v07, M6): a missing or computed dependency is a WARNING, never a refusal (the hash covers the
    # producer's folder tree, declared helpers and helper roots)
    def test_missing_sourced_file_warns(self):
        os.remove(os.path.join(self.r, HELPER_R))
        self.assertIn("not found", self.warnings())
        self.assertIsNone(self.check(self.closure()))

    # rc10 (review recheck v09, M6): a computed load or read is refused unless producer.reads is declared
    def test_computed_source_path_is_refused_unless_reads_declared(self):
        F.wt(self.r, self.PROD, PBODY_R.replace("source('analysis/checks/helpers.R')", "source(file.path(d, 'helpers.R'))"))
        self.assertIn("computed path", CC.producer_closure(self.r, self.PROD)[2] or "")
        self.assertIsNone(CC.producer_closure(self.r, self.PROD, None, None, ["analysis/checks"])[2])

    def test_parse_text_of_read_code_is_refused_unless_reads_declared(self):
        F.wt(self.r, self.PROD, "eval(parse(text = readLines('analysis/checks/helpers.R')))\nflags <- neg(orders)  # order_id amount\n")
        self.assertIn("computed code", CC.producer_closure(self.r, self.PROD)[2] or "")
        self.assertIsNone(CC.producer_closure(self.r, self.PROD, None, None, ["analysis/checks/helpers.R"])[2])

    def test_source_relative_to_the_producer_folder_resolves(self):
        F.wt(self.r, self.PROD, PBODY_R.replace("analysis/checks/helpers.R", "helpers.R"))
        sha, files, prob = CC.producer_closure(self.r, self.PROD)
        self.assertIsNone(prob)
        self.assertIn(HELPER_R, files)

    def test_commented_source_is_ignored(self):
        F.wt(self.r, self.PROD, "# source('gone.R')\nflags <- subset(orders, amount < 0)  # order_id amount\n")
        self.assertEqual(self.warnings(), "")                                            # rc8: no warning


class PythonImport(_Base):
    PROD, BODY = PROD_PY, PBODY_PY

    def test_edited_imported_module_makes_the_output_stale(self):                        # rc5-fail
        sha = self.closure()
        F.wt(self.r, "analysis/checks/helpers_py.py", "def neg(d):\n    return [r for r in d if r['amount'] <= 0]\n")
        p = self.check(sha)
        self.assertIsNotNone(p)
        self.assertIn("stale", p)

    def test_external_modules_are_not_dependencies(self):
        sha, files, prob = CC.producer_closure(self.r, self.PROD)
        self.assertIsNone(prob)
        self.assertIn("analysis/checks/helpers_py.py", files)                           # rc8: the whole folder tree
        self.assertEqual(self.warnings(), "")                                            # csv, os: no warning

    def test_unresolvable_relative_import_warns(self):                                   # rc8: warning only
        F.wt(self.r, self.PROD, "from .missing import neg\nrows = neg(orders)  # order_id amount\n")
        self.assertIn("relative import", self.warnings())

    def test_dynamic_import_is_refused_unless_reads_declared(self):                      # rc10 (review recheck v09, M6): a computed load or read is refused unless producer.reads is declared
        F.wt(self.r, self.PROD, "import importlib\nm = importlib.import_module(name)\nrows = m.neg(orders)  # order_id amount\n")
        self.assertIn("computed module name", CC.producer_closure(self.r, self.PROD)[2] or "")
        self.assertIsNone(CC.producer_closure(self.r, self.PROD, None, None, ["analysis/checks"])[2])


class DeclaredHelpers(_Base):
    BODY = "flags <- subset(orders, amount < 0)  # order_id amount\n"

    def test_declared_helper_is_hashed(self):                                            # rc5-fail
        F.wt(self.r, "analysis/checks/lookup.csv", "k,v\na,1\n")
        sha = self.closure(["analysis/checks/lookup.csv"])
        self.assertIsNone(self.check(sha, ["analysis/checks/lookup.csv"]))
        F.wt(self.r, "analysis/checks/lookup.csv", "k,v\na,2\n")
        self.assertIn("stale", self.check(sha, ["analysis/checks/lookup.csv"]) or "")

    def test_missing_declared_helper_fails(self):                                        # rc5-fail
        p = self.check(F.sha(os.path.join(self.r, self.PROD)), ["analysis/checks/nope.R"])
        self.assertIsNotNone(p)
        self.assertIn("declared helper", p)

    def test_hash_lists_every_hashed_file(self):
        # rc8: the hash is always taken over the sorted "path  sha256" lines of the hashed files
        import hashlib
        sha, files, prob = CC.producer_closure(self.r, self.PROD)
        lines = "\n".join(f"{f}  {F.sha(os.path.join(self.r, f))}" for f in files)
        self.assertEqual(sha, hashlib.sha256(lines.encode("utf-8")).hexdigest())

    def test_closure_command(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CC.main(["closure", self.r, self.PROD])
        self.assertEqual(rc, 0)
        self.assertEqual(buf.getvalue().splitlines()[0], self.closure())


if __name__ == "__main__":
    unittest.main()
