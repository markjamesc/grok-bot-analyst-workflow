"""rc8 (review recheck v07, M6): the producer hash is declared, not traced.

rc7 traced source()/import calls for the hash: an import followed from a package lost the script's own folder (a helper
beside the script, imported by pkg/rules.py, was left out, so editing it kept stale outputs accepted), and with a computed
dependency every script in the folder was parsed, so an unrelated unfinished draft with source('retired.R') blocked a
valid producer. rc8: producer_sha256 is taken over the producer, every code file under its folder tree, every file in
producer.helpers and every code file under the contract's declared helper_roots. Parsing only warns, never refuses.
A producer in the project root is refused (its folder tree would be the whole project). Synthetic files only. Tests marked
rc7-fail fail on rc7 (9fe3873) and pass on rc8."""
from __future__ import annotations

import contextlib
import io
import shutil
import tempfile
import unittest

from gates import check_contract as CC
from gates.tests import fixture_project as F


class FolderHash(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc8m6-")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def check(self, prod, sha, helpers=None):
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        t_rows, t_none = w("neg_in.csv", "order_id,amount\no1,-5\no2,10\n"), w("pos_in.csv", "order_id,amount\no1,5\n")
        e_rows, e_none = w("neg_exp.csv", "order_id,amount\no1,-5\n"), w("pos_exp.csv", "order_id,amount\n")
        runs = [{"tables": {"orders": t_rows}, "output": w("out/rows.csv", "order_id,amount\no1,-5\n"), "expected": e_rows,
                 "producer_sha256": sha},
                {"tables": {"orders": t_none}, "output": w("out/none.csv", "order_id,amount\n"), "expected": e_none,
                 "producer_sha256": sha}]
        p = {"path": prod}
        if helpers is not None:
            p["helpers"] = helpers
        x = {"id": "C_neg", "rule": "flag negative amounts", "producer": p, "columns": ["order_id", "amount"],
             "kind": "check", "fixture_outputs": runs}
        return CC._producer_problem(self.r, x, None)[0]

    def test_v07_reproduction_helper_beside_the_script_imported_from_a_package(self):   # rc7-fail
        prod = "analysis/checks/flag.py"
        F.wt(self.r, prod, "import pkg.rules\nrows = pkg.rules.check(orders)  # order_id amount\n")
        F.wt(self.r, "analysis/checks/pkg/__init__.py", "")
        F.wt(self.r, "analysis/checks/pkg/rules.py", "import helpers\ndef check(d):\n    return helpers.neg(d)\n")
        F.wt(self.r, "analysis/checks/helpers.py", "def neg(d):\n    return [r for r in d if r['amount'] < 0]\n")
        sha, files, prob = CC.producer_closure(self.r, prod)
        self.assertIsNone(prob)
        self.assertIn("analysis/checks/helpers.py", files)
        self.assertIsNone(self.check(prod, sha))
        F.wt(self.r, "analysis/checks/helpers.py", "def neg(d):\n    return [r for r in d if r['amount'] <= 0]\n")
        self.assertIn("stale", self.check(prod, sha) or "")

    def test_v07_reproduction_unrelated_draft_does_not_block(self):                      # rc7-fail
        prod = "analysis/prod.R"
        # rc10 (review recheck v09, M6): a computed load or read is refused unless producer.reads is declared; this test is about the unrelated draft, so the load is written literally
        F.wt(self.r, prod, "source('h.R')\nflags <- neg(orders)  # order_id amount\n")
        F.wt(self.r, "analysis/h.R", "neg <- function(d) subset(d, amount < 0)\n")
        F.wt(self.r, "analysis/old_draft.R", "source('retired.R')\n")
        sha, files, prob = CC.producer_closure(self.r, prod, ["analysis/h.R"])
        self.assertIsNone(prob)
        self.assertIn("analysis/old_draft.R", files)
        self.assertIsNone(self.check(prod, sha, ["analysis/h.R"]))
        F.wt(self.r, "analysis/old_draft.R", "source('retired.R')\nx <- 2\n")       # the draft only changes the hash
        self.assertIn("stale", self.check(prod, sha, ["analysis/h.R"]) or "")

    def test_nested_folder_files_are_hashed_without_any_import(self):                    # rc7-fail
        prod = "analysis/checks/flag.R"
        F.wt(self.r, prod, "flags <- subset(orders, amount < 0)  # order_id amount\n")
        F.wt(self.r, "analysis/checks/lib/deep/util.R", "u <- 1\n")
        sha, files, prob = CC.producer_closure(self.r, prod)
        self.assertIn("analysis/checks/lib/deep/util.R", files)
        F.wt(self.r, "analysis/checks/lib/deep/util.R", "u <- 2\n")
        self.assertNotEqual(CC.producer_closure(self.r, prod)[0], sha)

    def test_helper_roots_are_hashed(self):                                              # rc7-fail
        prod = "analysis/checks/flag.R"
        F.wt(self.r, prod, "flags <- subset(orders, amount < 0)  # order_id amount\n")
        F.wt(self.r, "R/shared/common.R", "k <- 1\n")
        sha, files, prob = CC.producer_closure(self.r, prod, None, ["R/shared"])
        self.assertIsNone(prob)
        self.assertIn("R/shared/common.R", files)
        F.wt(self.r, "R/shared/common.R", "k <- 2\n")
        self.assertNotEqual(CC.producer_closure(self.r, prod, None, ["R/shared"])[0], sha)
        self.assertIn("not a folder", CC.producer_closure(self.r, prod, None, ["R/none"])[2])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CC.main(["closure", self.r, prod, "--helper-root", "R/shared"])
        self.assertEqual(rc, 0)
        self.assertIn("R/shared/common.R", buf.getvalue())

    def test_producer_in_the_project_root_is_refused(self):                              # rc7-fail
        F.wt(self.r, "flag.R", "flags <- subset(orders, amount < 0)  # order_id amount\n")
        sha, files, prob = CC.producer_closure(self.r, "flag.R")
        self.assertIsNone(sha)
        self.assertIn("project root", prob)

    def test_parsing_only_warns(self):                                                   # rc7-fail
        prod = "analysis/checks/flag.R"
        F.wt(self.r, prod, "source('../../shared.R')\nsource(file.path(d, 'x.R'))\nsource('gone.R')\n")
        F.wt(self.r, "shared.R", "s <- 1\n")
        # rc9 (review recheck v08, M6): a literal load outside the hashed files is refused unless declared; missing loads
        # only warn. rc10 (review recheck v09, M6): a computed load or read is refused unless producer.reads is declared.
        self.assertIn("shared.R", CC.producer_closure(self.r, prod)[2] or "")
        self.assertIn("computed path", CC.producer_closure(self.r, prod, ["shared.R"])[2] or "")
        sha, files, prob = CC.producer_closure(self.r, prod, ["shared.R"], None, ["analysis/checks"])
        self.assertIsNone(prob)
        w = " ".join(CC.closure_warnings(self.r, prod, ["shared.R"], files))
        self.assertNotIn("computed path", w)
        self.assertIn("not found", w)


if __name__ == "__main__":
    unittest.main()
