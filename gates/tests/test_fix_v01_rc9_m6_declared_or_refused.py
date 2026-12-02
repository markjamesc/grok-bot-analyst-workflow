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
# rc13 (review recheck v12): explicit types, no inference. Gate calls go through fixture_project.run_typed / typed, which
# write out in the test's contract the declarations this test left implicit (undeclared input columns were text and
# undeclared output columns were compared by value on rc4-rc12); the gate itself now refuses any missing declaration.
from __future__ import annotations

import shutil
import tempfile
import unittest

from gates import check_contract as CC
from gates.tests import fixture_project as F

PROD = "analysis/checks/flag.py"
# rc11 (review recheck v10, M6): the gate runs producers under file tracing; checked producers are runnable (table from
# GATE_TABLE_orders, output to GATE_OUTPUT) and producer_sha256 is the traced hash of each run.
PY_IO = ("import csv, os\norders = list(csv.DictReader(open(os.environ['GATE_TABLE_orders'], newline='')))\n"
         "rows = [r for r in orders if float(r['amount']) < T]\n"
         "with open(os.environ['GATE_OUTPUT'], 'w', newline='') as fh:\n"
         "    w = csv.DictWriter(fh, ['order_id', 'amount']); w.writeheader(); w.writerows(rows)\n")


class DeclaredOrRefused(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc9m6-")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def tables(self):
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        return w("neg_in.csv", "order_id,amount\no1,-5\no2,10\n"), w("pos_in.csv", "order_id,amount\no1,5\n")

    def recorded(self, helpers=None, roots=None):
        """rc11: the traced producer_sha256 of each run (rows run, no-rows run)."""
        return [F.traced_sha(self.r, PROD, {"orders": t}, helpers, roots) for t in self.tables()]

    def check(self, sha, helpers=None, roots=None, reads=None):
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        sha = sha if isinstance(sha, list) else [sha, sha]
        t_rows, t_none = self.tables()
        runs = [{"tables": {"orders": t_rows}, "output": w("out/rows.csv", "order_id,amount\no1,-5\n"),
                 "expected": w("neg_exp.csv", "order_id,amount\no1,-5\n"), "producer_sha256": sha[0]},
                {"tables": {"orders": t_none}, "output": w("out/none.csv", "order_id,amount\n"),
                 "expected": w("pos_exp.csv", "order_id,amount\n"), "producer_sha256": sha[1]}]
        p = {"path": PROD}
        if helpers is not None:
            p["helpers"] = helpers
        if reads is not None:
            p["reads"] = reads
        x = {"id": "C_neg", "rule": "flag negative amounts", "producer": p, "columns": ["order_id", "amount"],
             "kind": "check", "fixture_outputs": runs}
        return CC._producer_problem(self.r, F.typed(self.r, x), None, roots)[0]

    def test_v08_reproduction_data_file_under_a_helper_root_is_hashed(self):             # rc8-fail
        F.wt(self.r, PROD, "import json\nT = json.load(open('shared/lookup.json'))['t']  # order_id amount\n" + PY_IO)
        F.wt(self.r, "shared/lookup.json", '{"t": 0}')
        _s, files, prob = CC.producer_closure(self.r, PROD, None, ["shared"])
        self.assertIsNone(prob)
        self.assertIn("shared/lookup.json", files)
        sha = self.recorded(None, ["shared"])                                            # rc11: traced hashes
        # rc15 (review recheck v14): a settings file under a helper root is declared in producer.reads; undeclared it is refused
        self.assertIn("without declaring them", self.check(sha, roots=["shared"]) or "")
        d = ["shared/lookup.json"]
        self.assertIsNone(self.check(sha, roots=["shared"], reads=d))
        F.wt(self.r, "shared/lookup.json", '{"t": 5}')
        self.assertIn("stale", self.check(sha, roots=["shared"], reads=d) or "")

    def test_data_file_in_the_producer_folder_is_hashed(self):                          # rc8-fail
        F.wt(self.r, PROD, "import json\nT = json.load(open('analysis/checks/limits.json'))  # order_id amount\n")
        F.wt(self.r, "analysis/checks/limits.json", '{"t": 0}')
        sha, files, prob = CC.producer_closure(self.r, PROD)
        self.assertIsNone(prob)
        self.assertIn("analysis/checks/limits.json", files)

    def test_v08_reproduction_undeclared_outside_helper_is_refused(self):                # rc8-fail
        # rc11 (review recheck v10, M6): the static naming is an advisory hint; the traced read outside is refused
        F.wt(self.r, PROD, "import os, sys\nsys.path.insert(0, os.getcwd())\nimport shared_util\nT = shared_util.T\n" + PY_IO)
        F.wt(self.r, "shared_util.py", "T = 0\n")
        sha, files, prob = CC.producer_closure(self.r, PROD)
        self.assertIsNone(prob)
        self.assertIn("names shared_util.py", " ".join(CC.closure_warnings(self.r, PROD, None, files)))
        p = self.check(self.recorded()) or ""
        self.assertIn("outside its folder", p)
        self.assertIn("shared_util.py", p)
        sha = self.recorded(["shared_util.py"])
        self.assertIsNone(self.check(sha, helpers=["shared_util.py"]))
        F.wt(self.r, "shared_util.py", "T = 5\n")
        self.assertIn("stale", self.check(sha, helpers=["shared_util.py"]) or "")

    def test_literal_paths_outside_are_refused_in_r_and_python(self):                    # rc8-fail
        F.wt(self.r, "config/limits.csv", "t\n0\n")
        # rc11 (review recheck v10, M6): an advisory hint statically; the traced read outside is refused until declared
        rp = "analysis/checks/flag.R"
        F.wt(self.r, rp, "lim <- read.csv(\"config/limits.csv\")  # 'not/a/file'\n")
        self.assertIsNone(CC.producer_closure(self.r, rp)[2])
        self.assertIn("config/limits.csv", " ".join(CC.closure_warnings(self.r, rp, None, CC.producer_closure(self.r, rp)[1])))
        self.assertEqual(F.traced(self.r, rp, {})["outside"], ["config/limits.csv"])
        self.assertEqual(F.traced(self.r, rp, {}, ["config/limits.csv"])["outside"], [])
        F.wt(self.r, PROD, "LIM = open('config/limits.csv').read()\n")
        self.assertEqual(F.traced(self.r, PROD, {})["outside"], ["config/limits.csv"])
        self.assertEqual(F.traced(self.r, PROD, {}, None, ["config"])["outside"], [])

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
        # rc10 (review recheck v09, M6): a computed load or read is refused unless producer.reads is declared
        # rc11 (review recheck v10, M6): both are advisory hints; tracing decides
        sha, files, prob = CC.producer_closure(self.r, PROD, ["shared_util.py"])
        self.assertIsNone(prob)
        w = " ".join(CC.closure_warnings(self.r, PROD, ["shared_util.py"], files))
        self.assertIn("more/t.json", w)
        self.assertIn("computed", w)


if __name__ == "__main__":
    unittest.main()
