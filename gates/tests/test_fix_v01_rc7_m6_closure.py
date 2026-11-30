"""rc7 (review recheck v06, M6): the dependency hash follows what Python and R really run.

rc6 resolved `from pkg.rules import check` to pkg/rules.py only (Python also runs pkg/__init__.py), looked a module up
from the project root before the producer's folder (a script's own folder comes first), and refused every computed
dependency even when the producer listed its helpers. rc7: package __init__.py files are hashed; a module or relative
path found both from the producer's folder and from the root is hashed in both places; a computed dependency is accepted
when `producer.helpers` lists the files it loads, and then every code file under the producer's folder is hashed too.
Synthetic files in a temporary folder only. Tests marked rc6-fail fail on rc6 (417bf77) and pass on rc7."""
from __future__ import annotations

import shutil
import tempfile
import unittest

from gates import check_contract as CC
from gates.tests import fixture_project as F

PROD = "analysis/checks/flag.py"


class Closure(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc7m6-")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def closure(self, prod=PROD, helpers=None):
        return CC.producer_closure(self.r, prod, helpers)

    def test_package_init_is_hashed(self):                                               # rc6-fail
        F.wt(self.r, PROD, "from pkg.rules import check\nrows = check(orders)\n")
        F.wt(self.r, "analysis/checks/pkg/__init__.py", "LIMIT = 0\n")
        F.wt(self.r, "analysis/checks/pkg/rules.py", "def check(d):\n    return d\n")
        sha, files, prob = self.closure()
        self.assertIsNone(prob)
        self.assertIn("analysis/checks/pkg/__init__.py", files)
        F.wt(self.r, "analysis/checks/pkg/__init__.py", "LIMIT = 5\n")
        self.assertNotEqual(self.closure()[0], sha)

    def test_module_in_producer_folder_and_root_both_hashed(self):                       # rc6-fail
        F.wt(self.r, PROD, "import helpers\nrows = helpers.neg(orders)\n")
        F.wt(self.r, "helpers.py", "def neg(d):\n    return d\n")
        F.wt(self.r, "analysis/checks/helpers.py", "def neg(d):\n    return []\n")
        # rc8: a root module is hashed when declared; rc9 (review recheck v08, M6): undeclared, it is refused
        # rc11 (review recheck v10, M6): an advisory hint only; the traced run decides what is read
        self.assertIsNone(self.closure()[2])
        self.assertIn("names helpers.py", " ".join(CC.closure_warnings(self.r, PROD, None, self.closure()[1])))
        sha, files, prob = self.closure(helpers=["helpers.py"])
        self.assertIsNone(prob)
        self.assertIn("analysis/checks/helpers.py", files)
        self.assertIn("helpers.py", files)
        F.wt(self.r, "analysis/checks/helpers.py", "def neg(d):\n    return [1]\n")
        self.assertNotEqual(self.closure(helpers=["helpers.py"])[0], sha)

    def test_r_source_found_in_both_places_hashes_both(self):                            # rc6-fail
        rp = "analysis/checks/flag.R"
        F.wt(self.r, rp, "source('helpers.R')\nflags <- neg(orders)\n")
        F.wt(self.r, "helpers.R", "neg <- function(d) d\n")
        F.wt(self.r, "analysis/checks/helpers.R", "neg <- function(d) d[0, ]\n")
        sha, files, prob = self.closure(rp, ["helpers.R"])                              # rc8: the root file declared
        self.assertIsNone(prob)
        self.assertEqual(sorted(files), ["analysis/checks/flag.R", "analysis/checks/helpers.R", "helpers.R"])

    def test_computed_source_with_declared_helpers_is_accepted_and_hashes_the_folder(self):   # rc6-fail
        rp = "analysis/checks/flag.R"
        F.wt(self.r, rp, "source(file.path(here, 'rules.R'))\nflags <- neg(orders)\n")
        F.wt(self.r, "analysis/checks/rules.R", "neg <- function(d) d\n")
        F.wt(self.r, "analysis/checks/other.R", "x <- 1\n")
        # rc10 (review recheck v09, M6): a computed load or read is refused unless producer.reads is declared
        # rc11 (review recheck v10, M6): no longer refused statically; the traced run hashes what it loads
        self.assertIsNone(self.closure(rp, ["analysis/checks/rules.R"])[2])
        rd = lambda: CC.producer_closure(self.r, rp, ["analysis/checks/rules.R"], None, ["analysis/checks/rules.R"])
        sha, files, prob = rd()
        self.assertIsNone(prob)
        self.assertIn("analysis/checks/other.R", files)
        F.wt(self.r, "analysis/checks/other.R", "x <- 2\n")
        self.assertNotEqual(rd()[0], sha)

    # rc8 (review recheck v07, M6): parsing only warns; the hash always forms over the folder tree
    # rc11 (review recheck v10, M6): supersedes the rc10 refusal: an advisory hint; tracing decides
    def test_computed_source_without_reads_is_only_a_hint(self):
        rp = "analysis/checks/flag.R"
        F.wt(self.r, rp, "source(file.path(here, 'rules.R'))\n")
        sha, files, prob = self.closure(rp)
        self.assertIsNone(prob)
        self.assertIn("advisory", " ".join(CC.closure_warnings(self.r, rp, None, files)))

    def test_missing_literal_dependency_warns(self):
        rp = "analysis/checks/flag.R"
        F.wt(self.r, rp, "source('gone.R')\n")
        F.wt(self.r, "analysis/checks/rules.R", "x <- 1\n")
        sha, files, prob = self.closure(rp, ["analysis/checks/rules.R"])
        self.assertIsNone(prob)
        self.assertIn("not found", " ".join(CC.closure_warnings(self.r, rp, ["analysis/checks/rules.R"], files)))


if __name__ == "__main__":
    unittest.main()
