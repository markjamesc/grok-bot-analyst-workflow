"""rc6 (review recheck v05, M6): producer_sha256 covers the producer and every local file it runs as code.

rc5 hashed the producer file alone, so a validation script that sources a helper (R source(), a Python local import)
kept passing on outputs recorded before the helper changed. rc6: the hash is taken over the producer, the local files it
sources or imports (recursively) and any declared producer.helpers; a dependency that cannot be resolved (a computed
source() path, a missing file, a relative import with no file, exec / dynamic import of a computed name) fails the
check. With no local dependency the hash is the file's own sha256 (records from rc5 stay valid).
Synthetic files in a temporary folder only. Tests marked rc5-fail fail on rc5 (5ad97c3) and pass on rc6."""
# rc13 (review recheck v12): explicit types, no inference. Gate calls go through fixture_project.run_typed / typed, which
# write out in the test's contract the declarations this test left implicit (undeclared input columns were text and
# undeclared output columns were compared by value on rc4-rc12); the gate itself now refuses any missing declaration.
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import check_contract as CC
from gates.tests import fixture_project as F

HELPER_R = "analysis/checks/helpers.R"
HBODY = "neg <- function(d) subset(d, amount < 0)[, c('order_id', 'amount')]\n"
# rc11 (review recheck v10, M6): runnable producers (the gate runs them under file tracing): the table comes from
# GATE_TABLE_orders and the output goes to GATE_OUTPUT; producer_sha256 is the traced hash of each run.
R_IN = "orders <- read.csv(Sys.getenv('GATE_TABLE_orders'))\n"
R_OUT = "write.csv(flags, Sys.getenv('GATE_OUTPUT'), row.names = FALSE)  # order_id amount\n"
PBODY_R = "source('analysis/checks/helpers.R')\n" + R_IN + "flags <- neg(orders)\n" + R_OUT
PROD_R = "analysis/checks/flag_negative.R"
PROD_PY = "analysis/checks/flag_negative.py"
PY_IO = ("orders = list(csv.DictReader(open(os.environ['GATE_TABLE_orders'], newline='')))\n"
         "rows = neg(orders)  # order_id amount\n"
         "with open(os.environ['GATE_OUTPUT'], 'w', newline='') as fh:\n"
         "    w = csv.DictWriter(fh, ['order_id', 'amount']); w.writeheader(); w.writerows(rows)\n")
PBODY_PY = "from helpers_py import neg\nimport csv, os\n" + PY_IO
PY_HELPER = "def neg(d):\n    return [r for r in d if float(r['amount']) < 0]\n"


class _Base(unittest.TestCase):
    PROD, BODY = PROD_R, PBODY_R

    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc6m6-")
        F.wt(self.r, HELPER_R, HBODY)
        F.wt(self.r, "analysis/checks/helpers_py.py", PY_HELPER)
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

    def recorded(self, helpers=None):
        """rc11: the producer_sha256 of each run, as trace-run records it (rows run, no-rows run)."""
        return [F.traced_sha(self.r, self.PROD, {"orders": t}, helpers) for t in (self.t_rows, self.t_none)]

    def check(self, sha, helpers=None):
        """sha: one value for both runs, or a list per run (rc11: recorded())."""
        prod = {"path": self.PROD}
        if helpers is not None:
            prod["helpers"] = helpers
        runs = []
        shas = sha if isinstance(sha, list) else [sha, sha]
        for (tab, out, exp, n), s_ in zip(((self.t_rows, "order_id,amount\no1,-5\n", self.e_rows, "rows"),
                                           (self.t_none, "order_id,amount\n", self.e_none, "none")), shas):
            o = F.wt(self.r, f"fixtures/outputs/{n}.csv", out)
            runs.append({"tables": {"orders": tab}, "output": o, "expected": exp, "producer_sha256": s_})
        x = {"id": "C_neg", "rule": "flag negative amounts", "producer": prod, "columns": ["order_id", "amount"],
             "kind": "check", "fixture_outputs": runs}
        return R22.producer_problem(self.r, F.typed(self.r, x), None)[0]


class RSource(_Base):
    def test_closure_hash_passes(self):
        self.assertIsNone(self.check(self.recorded()))                                  # rc11: traced hashes

    def test_edited_sourced_helper_makes_the_output_stale(self):                         # rc5-fail
        sha = self.recorded()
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
    # rc11 (review recheck v10, M6): the gate runs the producer, so a missing sourced file makes the run fail
    def test_missing_sourced_file_warns(self):
        os.remove(os.path.join(self.r, HELPER_R))
        self.assertIn("not found", self.warnings())
        self.assertIn("failed when the gate ran it", self.check(self.recorded()) or "")

    # rc11 (review recheck v10, M6): supersedes the rc10 refusal: a computed load is an advisory hint and the traced
    # run hashes the file it really loaded
    def test_computed_source_path_is_traced(self):
        F.wt(self.r, self.PROD, "d <- 'analysis/checks'\n" +
             PBODY_R.replace("source('analysis/checks/helpers.R')", "source(file.path(d, 'helpers.R'))"))
        self.assertIsNone(CC.producer_closure(self.r, self.PROD)[2])
        self.assertIn("advisory", self.warnings())
        self.assertIn(HELPER_R, F.traced(self.r, self.PROD, {"orders": self.t_rows})["reads"])
        # rc16 (review recheck v15, M6 N4): a path built from a variable was refused. rc17 (review recheck v16, M6 F2):
        # source() is on the read-call list and d is bound once, to a literal, so the path resolves to the hashed helper
        self.assertIsNone(self.check(self.recorded()))
        # bound twice (or to a value with no literal source), it is refused
        F.wt(self.r, self.PROD, "d <- 'analysis/checks'\nif (FALSE) d <- 'x'\n" +
             PBODY_R.replace("source('analysis/checks/helpers.R')", "source(file.path(d, 'helpers.R'))"))
        self.assertIn("reads a file through a path the gate does not allow", self.check(self.recorded()) or "")

    def test_parse_text_of_read_code_is_traced(self):
        F.wt(self.r, self.PROD, "eval(parse(text = readLines('analysis/checks/helpers.R')))\n" + R_IN +
             "flags <- neg(orders)\n" + R_OUT)
        self.assertIsNone(CC.producer_closure(self.r, self.PROD)[2])
        self.assertIn(HELPER_R, F.traced(self.r, self.PROD, {"orders": self.t_rows})["reads"])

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
        sha = self.recorded()                                                            # rc11: traced hashes
        F.wt(self.r, "analysis/checks/helpers_py.py", PY_HELPER.replace("< 0", "<= 0"))
        p = self.check(sha)
        self.assertIsNotNone(p)
        self.assertIn("stale", p)

    def test_external_modules_are_not_dependencies(self):
        sha, files, prob = CC.producer_closure(self.r, self.PROD)
        self.assertIsNone(prob)
        self.assertIn("analysis/checks/helpers_py.py", files)                           # rc8: the whole folder tree
        self.assertEqual(self.warnings(), "")                                            # csv, os: no warning

    def test_unresolvable_relative_import_warns(self):                                   # rc8: warning only
        F.wt(self.r, self.PROD, "from .missing import neg\nimport csv, os\n" + PY_IO)
        self.assertIn("relative import", self.warnings())

    # rc11 (review recheck v10, M6): supersedes the rc10 refusal: an advisory hint, and tracing hashes the module
    def test_dynamic_import_is_traced(self):
        F.wt(self.r, self.PROD, "import importlib, csv, os\nname = 'helpers' + '_py'\nneg = importlib.import_module(name).neg\n"
             + PY_IO)
        self.assertIsNone(CC.producer_closure(self.r, self.PROD)[2])
        self.assertIn("computed module name", self.warnings())
        self.assertIn("analysis/checks/helpers_py.py", F.traced(self.r, self.PROD, {"orders": self.t_rows})["reads"])
        self.assertIsNone(self.check(self.recorded()))


class DeclaredHelpers(_Base):
    BODY = R_IN + "flags <- subset(orders, amount < 0)[, c('order_id', 'amount')]\n" + R_OUT

    def test_declared_helper_is_hashed(self):                                            # rc5-fail
        F.wt(self.r, "analysis/checks/lookup.csv", "k,v\na,1\n")
        sha = self.recorded(["analysis/checks/lookup.csv"])                              # rc11: traced hashes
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
