"""rc10 (review recheck v09, M6): a computed path, and code or config under fixtures/ or data/, fail closed.

v09 found on rc9: (1) a producer reading a file through a path built at run time (Path('shared') / 'limits.json') was not
refused and the file was not hashed, so an honest omission kept stale outputs accepted; (2) every file under fixtures/
and data/ was exempt, so code or config there (source('fixtures/helpers.R'), a lookup in fixtures/limits.json) could
change without making recorded outputs stale. rc10: any load or file read whose path is computed at run time is refused
unless the producer declares `producer.reads` (every file or folder the path can reach; hashed, except data tables under
fixtures/ and data/); under fixtures/ and data/ only data tables (.csv, .tsv, .sqlite, .sqlite3, .db, .parquet) are inputs,
and any other file the producer names or loads is refused unless declared in producer.helpers (which hashes it). An unused
literal path string still refuses until declared (by design, v09 F6). Synthetic files only. Tests marked rc9-fail fail on
rc9 (06c1492) and pass on rc10."""
from __future__ import annotations

import contextlib
import io
import shutil
import tempfile
import unittest

from gates import check_contract as CC
from gates.tests import fixture_project as F

PROD = "analysis/checks/flag.py"
RPROD = "analysis/checks/flag.R"


class ComputedPaths(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc10m6-")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def test_v09_reproduction_computed_python_path_is_refused_until_declared(self):     # rc9-fail
        F.wt(self.r, PROD, "from pathlib import Path\nimport json\nT = json.load(open(Path('shared') / 'limits.json'))\n")
        F.wt(self.r, "shared/limits.json", '{"t": 0}')
        sha, files, prob = CC.producer_closure(self.r, PROD)
        self.assertIsNone(sha)
        self.assertIn("computed at run time", prob)
        self.assertIn("producer.reads", prob)
        sha, files, prob = CC.producer_closure(self.r, PROD, None, None, ["shared"])
        self.assertIsNone(prob)
        self.assertIn("shared/limits.json", files)
        F.wt(self.r, "shared/limits.json", '{"t": 5}')
        self.assertNotEqual(CC.producer_closure(self.r, PROD, None, None, ["shared"])[0], sha)

    def test_computed_r_reads_are_refused_until_declared(self):                         # rc9-fail
        F.wt(self.r, "config/limits.csv", "t\n0\n")
        for body in ("lim <- read.csv(file.path('config', 'limits.csv'))\n",
                     "lim <- readLines(paste0(dir, '/limits.csv'))\n",
                     "lim <- jsonlite::fromJSON(p)\n"):
            F.wt(self.r, RPROD, body)
            self.assertIn("computed at run time", CC.producer_closure(self.r, RPROD)[2] or "", body)
            self.assertIsNone(CC.producer_closure(self.r, RPROD, None, None, ["config"])[2], body)

    def test_path_object_reads_are_checked(self):                                       # rc9-fail
        F.wt(self.r, "shared/t.txt", "x")
        F.wt(self.r, PROD, "from pathlib import Path\nT = Path(base, 't.txt').read_text()\n")
        self.assertIn("read_text", CC.producer_closure(self.r, PROD)[2] or "")
        F.wt(self.r, PROD, "from pathlib import Path\nT = Path('shared/t.txt').read_text()\n")
        self.assertIn("names shared/t.txt", CC.producer_closure(self.r, PROD)[2] or "")   # literal: refused until declared
        self.assertIsNone(CC.producer_closure(self.r, PROD, ["shared/t.txt"])[2])

    def test_computed_input_tables_need_reads_and_stay_unhashed(self):                  # rc9-fail
        F.wt(self.r, "fixtures/in.csv", "order_id,amount\n")
        F.wt(self.r, "fixtures/limits.json", "{}")
        F.wt(self.r, PROD, "import sys, csv\nrows = list(csv.reader(open(sys.argv[1])))  # order_id amount\n")
        self.assertIn("computed at run time", CC.producer_closure(self.r, PROD)[2] or "")
        sha, files, prob = CC.producer_closure(self.r, PROD, None, None, ["fixtures"])
        self.assertIsNone(prob)
        self.assertNotIn("fixtures/in.csv", files)                                        # a data table: an input
        self.assertIn("fixtures/limits.json", files)                                      # config under fixtures: hashed

    def test_followed_helper_computed_read_is_refused(self):                            # rc9-fail
        F.wt(self.r, PROD, "import shared_util\n")
        F.wt(self.r, "shared_util.py", "import pandas as pd\nT = pd.read_csv(where)\n")
        self.assertIn("read_csv", CC.producer_closure(self.r, PROD, ["shared_util.py"])[2] or "")

    def test_writes_and_literal_input_reads_are_not_refused(self):
        F.wt(self.r, "fixtures/in.csv", "order_id,amount\n")
        F.wt(self.r, PROD, "import csv\nrows = open('fixtures/in.csv')\nwith open(out, 'w') as fh:\n    fh.write('x')\n"
                           "open(out2, mode='a').close()\n")
        self.assertIsNone(CC.producer_closure(self.r, PROD)[2])
        F.wt(self.r, RPROD, "d <- read.csv('fixtures/in.csv')\nwrite.csv(d, out, row.names = FALSE)\n"
                            "con <- file(out, \"w\")\nclose(con)\n")
        self.assertIsNone(CC.producer_closure(self.r, RPROD)[2])

    def test_missing_loads_still_only_warn_and_computed_is_no_longer_a_warning(self):   # rc9-fail
        F.wt(self.r, RPROD, "source('gone.R')\nsource(file.path(d, 'x.R'))\n")
        F.wt(self.r, "analysis/checks/x.R", "x <- 1\n")
        sha, files, prob = CC.producer_closure(self.r, RPROD, None, None, ["analysis/checks"])
        self.assertIsNone(prob)
        w = " ".join(CC.closure_warnings(self.r, RPROD, None, files))
        self.assertIn("not found", w)
        self.assertNotIn("computed", w)

    def test_declared_read_must_exist(self):                                            # rc9-fail
        F.wt(self.r, PROD, "x = 1\n")
        self.assertIn("declared read 'nope'", CC.producer_closure(self.r, PROD, None, None, ["nope"])[2] or "")

    def test_closure_command_takes_reads(self):                                         # rc9-fail
        F.wt(self.r, "shared/limits.json", "{}")
        F.wt(self.r, PROD, "import json\nT = json.load(open(p))\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CC.main(["closure", self.r, PROD, "--reads", "shared"])
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertIn("shared/limits.json", buf.getvalue())


class InputFolders(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc10m6in-")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def test_v09_reproduction_config_under_fixtures_is_refused_until_declared(self):    # rc9-fail
        F.wt(self.r, "fixtures/limits.json", '{"t": 0}')
        F.wt(self.r, PROD, "import json\nT = json.load(open('fixtures/limits.json'))\n")
        self.assertIn("names fixtures/limits.json", CC.producer_closure(self.r, PROD)[2] or "")
        sha, files, prob = CC.producer_closure(self.r, PROD, ["fixtures/limits.json"])
        self.assertIsNone(prob)
        self.assertIn("fixtures/limits.json", files)
        F.wt(self.r, "fixtures/limits.json", '{"t": 5}')
        self.assertNotEqual(CC.producer_closure(self.r, PROD, ["fixtures/limits.json"])[0], sha)

    def test_v09_reproduction_code_under_fixtures_or_data_is_refused_until_declared(self):   # rc9-fail
        F.wt(self.r, "fixtures/helpers.R", "neg <- function(d) d\n")
        F.wt(self.r, "data/rules.yaml", "t: 0\n")
        F.wt(self.r, RPROD, "source(\"fixtures/helpers.R\")\nr <- yaml::read_yaml('data/rules.yaml')\n")
        prob = CC.producer_closure(self.r, RPROD)[2] or ""
        self.assertIn("names fixtures/helpers.R", prob)
        self.assertIn("names data/rules.yaml", prob)
        self.assertIsNone(CC.producer_closure(self.r, RPROD, ["fixtures/helpers.R", "data/rules.yaml"])[2])

    def test_data_tables_under_input_folders_stay_inputs(self):
        F.wt(self.r, "fixtures/neg_in.csv", "order_id,amount\n")
        F.wt(self.r, "data/frozen.csv", "x\n")
        F.wt(self.r, PROD, "rows = open('fixtures/neg_in.csv')\nsrc = 'data/frozen.csv'\n")
        sha, files, prob = CC.producer_closure(self.r, PROD)
        self.assertIsNone(prob)
        self.assertNotIn("data/frozen.csv", files)
        self.assertNotIn("fixtures/neg_in.csv", files)

    def test_unused_literal_path_string_refuses_until_declared_by_design(self):
        F.wt(self.r, "config/limits.csv", "t\n0\n")
        F.wt(self.r, PROD, 'OLD = "config/limits.csv"  # no longer read\nx = 1\n')
        self.assertIn("names config/limits.csv", CC.producer_closure(self.r, PROD)[2] or "")
        self.assertIsNone(CC.producer_closure(self.r, PROD, ["config/limits.csv"])[2])
        F.wt(self.r, PROD, "# was config/limits.csv\nx = 1\n")                        # a '#' comment is ignored
        self.assertIsNone(CC.producer_closure(self.r, PROD)[2])


class ContractUsesReads(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc10m6c-")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def check(self, sha, reads=None):
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        t_rows, t_none = w("neg_in.csv", "order_id,amount\no1,-5\no2,10\n"), w("pos_in.csv", "order_id,amount\no1,5\n")
        runs = [{"tables": {"orders": t_rows}, "output": w("out/rows.csv", "order_id,amount\no1,-5\n"),
                 "expected": w("neg_exp.csv", "order_id,amount\no1,-5\n"), "producer_sha256": sha},
                {"tables": {"orders": t_none}, "output": w("out/none.csv", "order_id,amount\n"),
                 "expected": w("pos_exp.csv", "order_id,amount\n"), "producer_sha256": sha}]
        p = {"path": PROD}
        if reads is not None:
            p["reads"] = reads
        x = {"id": "C_neg", "rule": "flag negative amounts", "producer": p, "columns": ["order_id", "amount"],
             "kind": "check", "fixture_outputs": runs}
        return CC._producer_problem(self.r, x, None)[0]

    def test_producer_reads_flows_into_the_contract_check(self):                        # rc9-fail
        F.wt(self.r, "shared/limits.json", '{"t": 0}')
        F.wt(self.r, PROD, "import json, sys\nT = json.load(open(sys.argv[2]))  # order_id amount\n")
        self.assertIn("producer.reads", self.check("0" * 64) or "")
        sha = CC.producer_closure(self.r, PROD, None, None, ["shared"])[0]
        self.assertIsNone(self.check(sha, ["shared"]))
        F.wt(self.r, "shared/limits.json", '{"t": 5}')
        self.assertIn("stale", self.check(sha, ["shared"]) or "")


if __name__ == "__main__":
    unittest.main()
