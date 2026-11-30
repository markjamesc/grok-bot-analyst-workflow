"""rc9 (review recheck v08, M6): every file under a hashed location is hashed, and a file the producer names outside the
hashed files is refused unless declared.

v08 found on rc8: (1) `helper_roots` hashed only code files, though the role docs allow data there, so a JSON lookup under
a declared helper root could change without making recorded outputs stale; (2) an undeclared helper outside the
producer's folder (literally imported) was only a PASS warning, so an honest omission kept stale outputs accepted. rc9:
the producer's folder tree and every helper root are hashed in full (code and data); the producer, its declared helpers
and what they load literally are read, and any project file they name (source()/import or a literal path string) outside
the hashed files is refused unless declared in producer.helpers or put under helper_roots. Files under fixtures/ and
data/ are inputs and are not hashed. Computed loads stay warnings. Synthetic files only. Tests marked rc8-fail fail on
rc8 (c46fd7f) and pass on rc9."""
from __future__ import annotations

import shutil
import tempfile
import unittest

from gates import check_contract as CC
from gates.tests import fixture_project as F

PROD = "analysis/checks/flag.py"


class DeclaredOrRefused(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc9m6-")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def check(self, sha, helpers=None, roots=None):
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        t_rows, t_none = w("neg_in.csv", "order_id,amount\no1,-5\no2,10\n"), w("pos_in.csv", "order_id,amount\no1,5\n")
        runs = [{"tables": {"orders": t_rows}, "output": w("out/rows.csv", "order_id,amount\no1,-5\n"),
                 "expected": w("neg_exp.csv", "order_id,amount\no1,-5\n"), "producer_sha256": sha},
                {"tables": {"orders": t_none}, "output": w("out/none.csv", "order_id,amount\n"),
                 "expected": w("pos_exp.csv", "order_id,amount\n"), "producer_sha256": sha}]
        p = {"path": PROD}
        if helpers is not None:
            p["helpers"] = helpers
        x = {"id": "C_neg", "rule": "flag negative amounts", "producer": p, "columns": ["order_id", "amount"],
             "kind": "check", "fixture_outputs": runs}
        return CC._producer_problem(self.r, x, None, roots)[0]

    def test_v08_reproduction_data_file_under_a_helper_root_is_hashed(self):             # rc8-fail
        F.wt(self.r, PROD, "import json\nT = json.load(open('shared/lookup.json'))['t']  # order_id amount\n")
        F.wt(self.r, "shared/lookup.json", '{"t": 0}')
        sha, files, prob = CC.producer_closure(self.r, PROD, None, ["shared"])
        self.assertIsNone(prob)
        self.assertIn("shared/lookup.json", files)
        self.assertIsNone(self.check(sha, roots=["shared"]))
        F.wt(self.r, "shared/lookup.json", '{"t": 5}')
        self.assertIn("stale", self.check(sha, roots=["shared"]) or "")

    def test_data_file_in_the_producer_folder_is_hashed(self):                          # rc8-fail
        F.wt(self.r, PROD, "import json\nT = json.load(open('analysis/checks/limits.json'))  # order_id amount\n")
        F.wt(self.r, "analysis/checks/limits.json", '{"t": 0}')
        sha, files, prob = CC.producer_closure(self.r, PROD)
        self.assertIsNone(prob)
        self.assertIn("analysis/checks/limits.json", files)

    def test_v08_reproduction_undeclared_outside_helper_is_refused(self):                # rc8-fail
        F.wt(self.r, PROD, "import shared_util\nrows = shared_util.neg(orders)  # order_id amount\n")
        F.wt(self.r, "shared_util.py", "def neg(d):\n    return d\n")
        sha, files, prob = CC.producer_closure(self.r, PROD)
        self.assertIsNone(sha)
        self.assertIn("names shared_util.py", prob)
        self.assertIn("outside the hashed files", self.check("0" * 64) or "")
        sha, files, prob = CC.producer_closure(self.r, PROD, ["shared_util.py"])
        self.assertIsNone(prob)
        self.assertIsNone(self.check(sha, helpers=["shared_util.py"]))
        F.wt(self.r, "shared_util.py", "def neg(d):\n    return []\n")
        self.assertIn("stale", self.check(sha, helpers=["shared_util.py"]) or "")

    def test_literal_paths_outside_are_refused_in_r_and_python(self):                    # rc8-fail
        F.wt(self.r, "config/limits.csv", "t\n0\n")
        F.wt(self.r, "analysis/checks/flag.R", "lim <- read.csv(\"config/limits.csv\")  # 'not/a/file'\n")
        self.assertIn("config/limits.csv", CC.producer_closure(self.r, "analysis/checks/flag.R")[2] or "")
        self.assertIsNone(CC.producer_closure(self.r, "analysis/checks/flag.R", ["config/limits.csv"])[2])
        F.wt(self.r, PROD, "LIM = open('config/limits.csv').read()\n")
        self.assertIn("config/limits.csv", CC.producer_closure(self.r, PROD)[2] or "")
        self.assertIsNone(CC.producer_closure(self.r, PROD, None, ["config"])[2])

    def test_inputs_and_unrelated_drafts_do_not_block(self):
        F.wt(self.r, "fixtures/neg_in.csv", "order_id,amount\n")
        F.wt(self.r, "data/frozen.csv", "x\n")
        F.wt(self.r, "other.R", "x <- 1\n")
        F.wt(self.r, PROD, "import csv\nrows = open('fixtures/neg_in.csv')\nsrc = 'data/frozen.csv'\n")
        F.wt(self.r, "analysis/checks/old_draft.R", "source('other.R')\nsource('retired.R')\n")
        sha, files, prob = CC.producer_closure(self.r, PROD)
        self.assertIsNone(prob)
        self.assertIn("analysis/checks/old_draft.R", files)
        self.assertNotIn("data/frozen.csv", files)

    def test_followed_helpers_are_read_too_and_computed_loads_warn(self):               # rc8-fail
        F.wt(self.r, PROD, "import shared_util\n")
        F.wt(self.r, "shared_util.py", "import importlib\nm = importlib.import_module(name)\nT = open('more/t.json')\n")
        F.wt(self.r, "more/t.json", "{}")
        self.assertIn("more/t.json", CC.producer_closure(self.r, PROD, ["shared_util.py"])[2] or "")
        # rc10 (review recheck v09, M6): a computed load or read is refused unless producer.reads is declared
        self.assertIn("computed", CC.producer_closure(self.r, PROD, ["shared_util.py", "more/t.json"])[2] or "")
        sha, files, prob = CC.producer_closure(self.r, PROD, ["shared_util.py", "more/t.json"], None, ["more"])
        self.assertIsNone(prob)


if __name__ == "__main__":
    unittest.main()
