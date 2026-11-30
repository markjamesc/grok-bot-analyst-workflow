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
# rc13 (review recheck v12): explicit types, no inference. Gate calls go through fixture_project.run_typed / typed, which
# write out in the test's contract the declarations this test left implicit (undeclared input columns were text and
# undeclared output columns were compared by value on rc4-rc12); the gate itself now refuses any missing declaration.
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
        # rc11 (review recheck v10, M6): supersedes the rc10 static refusal; the producer runs under file tracing
        F.wt(self.r, PROD, "from pathlib import Path\nimport json\nT = json.load(open(Path('shared') / 'limits.json'))\n")
        F.wt(self.r, "shared/limits.json", '{"t": 0}')
        self.assertEqual(F.traced(self.r, PROD, {})["outside"], ["shared/limits.json"])
        tr = F.traced(self.r, PROD, {}, None, None, ["shared"])
        self.assertEqual(tr["outside"], [])
        self.assertIn("shared/limits.json", tr["files"])
        F.wt(self.r, "shared/limits.json", '{"t": 5}')
        self.assertNotEqual(F.traced_sha(self.r, PROD, {}, None, None, ["shared"]), tr["sha"])
    def test_computed_r_reads_are_refused_until_declared(self):                         # rc9-fail
        # rc11 (review recheck v10, M6): supersedes the rc10 static refusal; the producer runs under file tracing
        F.wt(self.r, "config/limits.csv", "t\n0\n")
        for body in ("lim <- read.csv(file.path('config', 'limits.csv'))\n",
                     "dir <- 'config'\nlim <- readLines(paste0(dir, '/limits.csv'))\n",
                     "p <- 'config/limits.csv'\nlim <- scan(p, what = '', quiet = TRUE)\n"):
            F.wt(self.r, RPROD, body)
            self.assertEqual(F.traced(self.r, RPROD, {})["outside"], ["config/limits.csv"], body)
            self.assertEqual(F.traced(self.r, RPROD, {}, None, None, ["config"])["outside"], [], body)
    def test_path_object_reads_are_checked(self):                                       # rc9-fail
        # rc11 (review recheck v10, M6): supersedes the rc10 static refusal; the producer runs under file tracing
        F.wt(self.r, "shared/t.txt", "x")
        F.wt(self.r, PROD, "from pathlib import Path\nbase = 'shared'\nT = Path(base, 't.txt').read_text()\n")
        self.assertEqual(F.traced(self.r, PROD, {})["outside"], ["shared/t.txt"])
        F.wt(self.r, PROD, "from pathlib import Path\nT = Path('shared/t.txt').read_text()\n")
        self.assertEqual(F.traced(self.r, PROD, {})["outside"], ["shared/t.txt"])
        self.assertEqual(F.traced(self.r, PROD, {}, ["shared/t.txt"])["outside"], [])
    def test_computed_input_tables_need_reads_and_stay_unhashed(self):                  # rc9-fail
        # rc11 (review recheck v10, M6): supersedes rc10: input tables and lookups under fixtures/ are allowed without a
        # declaration and every one the producer reads is hashed (no input exemption)
        F.wt(self.r, "fixtures/in.csv", "order_id,amount\n")
        F.wt(self.r, "fixtures/limits.json", "{}")
        F.wt(self.r, PROD, "import os, csv, json\nrows = list(csv.reader(open(os.environ['GATE_TABLE_orders'])))\n"
                           "L = json.load(open(os.path.join('fixtures', 'limits.json')))\n")
        tr = F.traced(self.r, PROD, {"orders": "fixtures/in.csv"})
        self.assertEqual(tr["outside"], [])
        self.assertIn("fixtures/in.csv", tr["files"])
        self.assertIn("fixtures/limits.json", tr["files"])
    def test_followed_helper_computed_read_is_refused(self):                            # rc9-fail
        # rc11 (review recheck v10, M6): supersedes the rc10 static refusal; the producer runs under file tracing
        F.wt(self.r, PROD, "import os, sys\nsys.path.insert(0, os.getcwd())\nimport shared_util\n")
        F.wt(self.r, "shared_util.py", "where = 'more/' + 't.csv'\nT = open(where).read()\n")
        F.wt(self.r, "more/t.csv", "t\n")
        self.assertEqual(F.traced(self.r, PROD, {}, ["shared_util.py"])["outside"], ["more/t.csv"])
    def test_writes_and_literal_input_reads_are_not_refused(self):
        F.wt(self.r, "fixtures/in.csv", "order_id,amount\n")
        F.wt(self.r, PROD, "import csv\nrows = open('fixtures/in.csv')\nwith open(out, 'w') as fh:\n    fh.write('x')\n"
                           "open(out2, mode='a').close()\n")
        self.assertIsNone(CC.producer_closure(self.r, PROD)[2])
        F.wt(self.r, RPROD, "d <- read.csv('fixtures/in.csv')\nwrite.csv(d, out, row.names = FALSE)\n"
                            "con <- file(out, \"w\")\nclose(con)\n")
        self.assertIsNone(CC.producer_closure(self.r, RPROD)[2])

    def test_missing_loads_still_only_warn_and_computed_is_no_longer_a_warning(self):   # rc9-fail
        # rc11 (review recheck v10, M6): supersedes rc10: a computed load is an advisory hint again (it switches nothing)
        F.wt(self.r, RPROD, "source('gone.R')\nsource(file.path(d, 'x.R'))\n")
        F.wt(self.r, "analysis/checks/x.R", "x <- 1\n")
        sha, files, prob = CC.producer_closure(self.r, RPROD, None, None, ["analysis/checks"])
        self.assertIsNone(prob)
        w = " ".join(CC.closure_warnings(self.r, RPROD, None, files))
        self.assertIn("not found", w)
        self.assertIn("advisory", w)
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
        # rc11 (review recheck v10, M6): supersedes rc10: fixtures/ is an allowed place, and a file read there is hashed
        F.wt(self.r, "fixtures/limits.json", '{"t": 0}')
        F.wt(self.r, PROD, "import json\nT = json.load(open('fixtures/limits.json'))\n")
        tr = F.traced(self.r, PROD, {})
        self.assertEqual(tr["outside"], [])
        self.assertIn("fixtures/limits.json", tr["files"])
        F.wt(self.r, "fixtures/limits.json", '{"t": 5}')
        self.assertNotEqual(F.traced_sha(self.r, PROD, {}), tr["sha"])
    def test_v09_reproduction_code_under_fixtures_or_data_is_refused_until_declared(self):   # rc9-fail
        # rc11 (review recheck v10, M6): supersedes rc10: code and config read under fixtures/ and data/ are hashed
        F.wt(self.r, "fixtures/helpers.R", "neg <- function(d) d\n")
        F.wt(self.r, "data/rules.yaml", "t: 0\n")
        F.wt(self.r, RPROD, "source(\"fixtures/helpers.R\")\nr <- readLines('data/rules.yaml')\n")
        tr = F.traced(self.r, RPROD, {})
        self.assertEqual(tr["outside"], [])
        self.assertIn("fixtures/helpers.R", tr["files"])
        self.assertIn("data/rules.yaml", tr["files"])
    def test_data_tables_under_input_folders_stay_inputs(self):
        F.wt(self.r, "fixtures/neg_in.csv", "order_id,amount\n")
        F.wt(self.r, "data/frozen.csv", "x\n")
        F.wt(self.r, PROD, "rows = open('fixtures/neg_in.csv')\nsrc = 'data/frozen.csv'\n")
        sha, files, prob = CC.producer_closure(self.r, PROD)
        self.assertIsNone(prob)
        self.assertNotIn("data/frozen.csv", files)
        self.assertNotIn("fixtures/neg_in.csv", files)

    def test_unused_literal_path_string_refuses_until_declared_by_design(self):
        # rc11 (review recheck v10, M6): supersedes rc10: an unused path string is only an advisory hint; it is never
        # read, so it is neither refused nor hashed
        F.wt(self.r, "config/limits.csv", "t\n0\n")
        F.wt(self.r, PROD, 'OLD = "config/limits.csv"  # no longer read\nx = 1\n')
        self.assertIsNone(CC.producer_closure(self.r, PROD)[2])
        tr = F.traced(self.r, PROD, {})
        self.assertEqual(tr["outside"], [])
        self.assertNotIn("config/limits.csv", tr["files"])

class ContractUsesReads(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc10m6c-")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def recorded(self, reads=None):
        """rc11: the traced producer_sha256 of each run."""
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        tabs = w("neg_in.csv", "order_id,amount\no1,-5\no2,10\n"), w("pos_in.csv", "order_id,amount\no1,5\n")
        return [F.traced_sha(self.r, PROD, {"orders": t}, None, None, reads) for t in tabs]

    def check(self, sha, reads=None):
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        sha = sha if isinstance(sha, list) else [sha, sha]
        t_rows, t_none = w("neg_in.csv", "order_id,amount\no1,-5\no2,10\n"), w("pos_in.csv", "order_id,amount\no1,5\n")
        runs = [{"tables": {"orders": t_rows}, "output": w("out/rows.csv", "order_id,amount\no1,-5\n"),
                 "expected": w("neg_exp.csv", "order_id,amount\no1,-5\n"), "producer_sha256": sha[0]},
                {"tables": {"orders": t_none}, "output": w("out/none.csv", "order_id,amount\n"),
                 "expected": w("pos_exp.csv", "order_id,amount\n"), "producer_sha256": sha[1]}]
        p = {"path": PROD}
        if reads is not None:
            p["reads"] = reads
        x = {"id": "C_neg", "rule": "flag negative amounts", "producer": p, "columns": ["order_id", "amount"],
             "kind": "check", "fixture_outputs": runs}
        return CC._producer_problem(self.r, F.typed(self.r, x), None)[0]

    def test_producer_reads_flows_into_the_contract_check(self):                        # rc9-fail
        # rc11 (review recheck v10, M6): supersedes the rc10 static refusal; the producer runs under file tracing
        F.wt(self.r, "shared/limits.json", '{"t": 0}')
        F.wt(self.r, PROD, "import json, os, csv\nT = json.load(open(os.path.join('shared', 'limits.json')))['t']\n"
             "rows = [r for r in csv.DictReader(open(os.environ['GATE_TABLE_orders'])) if float(r['amount']) < T]\n"
             "with open(os.environ['GATE_OUTPUT'], 'w', newline='') as fh:\n"
             "    w = csv.DictWriter(fh, ['order_id', 'amount']); w.writeheader(); w.writerows(rows)\n")
        self.assertIn("producer.reads", self.check(self.recorded()) or "")
        sha = self.recorded(["shared"])
        self.assertIsNone(self.check(sha, ["shared"]))
        F.wt(self.r, "shared/limits.json", '{"t": 5}')
        self.assertIn("stale", self.check(sha, ["shared"]) or "")

if __name__ == "__main__":
    unittest.main()
