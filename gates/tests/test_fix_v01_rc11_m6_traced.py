"""rc11 (review recheck v10, M6): the gate runs the producer under OS-level file tracing.

v10 found on rc10: (A1) declaring any producer.reads silenced every computed-path check, so an incomplete list let an
undeclared read through; (A2) reads written in ways the fixed read-function lists did not know ((Path('shared') /
'limits.json').read_text(), p.read_text(), R read.csv(sep = ',', file = p), an aliased reader) were neither refused nor
hashed; (A3) a lookup under fixtures/ (fixtures/limits.csv) was an exempt input and unhashed; (minor) a computed write
(Path(out).open('w')) was refused. rc11: the gate runs the producer (Python or R) on each fixture run under strace
(open, openat, openat2, with descriptor decoding), hashes every project file it opened for reading (code, config and data,
input tables too) together with the static files, refuses a read outside the producer's folder, helper_roots, fixtures/,
data/, producer.helpers and producer.reads, ignores write-only opens and system, library, interpreter and temporary paths,
compares the output of the gate's run with the recorded output, and refuses when tracing is unavailable. Static checks are
advisory hints. Synthetic files in temporary folders only. Tests marked rc10-fail fail on rc10 (2a12d2a) and pass on rc11;
unmarked tests are controls."""
# rc13 (review recheck v12): explicit types, no inference. Gate calls go through fixture_project.run_typed / typed, which
# write out in the test's contract the declarations this test left implicit (undeclared input columns were text and
# undeclared output columns were compared by value on rc4-rc12); the gate itself now refuses any missing declaration.
from __future__ import annotations

import contextlib
import io
import os
import shutil
import tempfile
import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import check_contract as CC
from gates.tests import fixture_project as F

PY = "analysis/checks/flag.py"
RP = "analysis/checks/flag.R"
PY_IO = ("import csv, os\n"
         "orders = list(csv.DictReader(open(os.environ['GATE_TABLE_orders'], newline='')))\n"
         "rows = [r for r in orders if float(r['amount']) < T]\n"
         "with open(os.environ['GATE_OUTPUT'], 'w', newline='') as fh:\n"
         "    w = csv.DictWriter(fh, ['order_id', 'amount']); w.writeheader(); w.writerows(rows)\n")
R_IO = ("orders <- read.csv(Sys.getenv('GATE_TABLE_orders'))\n"
        "write.csv(orders[orders$amount < T, c('order_id', 'amount')], Sys.getenv('GATE_OUTPUT'), row.names = FALSE)\n")


class _Base(unittest.TestCase):
    def setUp(self):
        self.r = tempfile.mkdtemp(prefix="rc11m6-")
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        self.t_rows, self.t_none = w("neg_in.csv", "order_id,amount\no1,-5\no2,10\n"), w("pos_in.csv", "order_id,amount\no1,5\n")
        F.wt(self.r, "shared/limits.json", '{"t": 0}')
        F.wt(self.r, "shared/limits.csv", "t\n0\n")

    def tearDown(self):
        shutil.rmtree(self.r, ignore_errors=True)

    def recorded(self, prod, helpers=None, roots=None, reads=None):
        """The producer_sha256 the role records for each run: rc11 trace-run (traced_closure); rc10 the static hash."""
        out = []
        for t in (self.t_rows, self.t_none):
            if hasattr(CC, "traced_closure"):
                out.append(CC.traced_closure(self.r, prod, {"orders": t["path"]}, helpers, roots, reads)["sha"])
            else:
                out.append(CC.producer_closure(self.r, prod, helpers, roots, reads)[0])
        return out

    def check(self, prod, sha=None, helpers=None, roots=None, reads=None, outputs=None):
        sha = sha or self.recorded(prod, helpers, roots, reads)
        w = lambda n, t: F.wt(self.r, "fixtures/" + n, t)
        outs = outputs or ("order_id,amount\no1,-5\n", "order_id,amount\n")
        runs = [{"tables": {"orders": self.t_rows}, "output": w("out/rows.csv", outs[0]),
                 "expected": w("neg_exp.csv", "order_id,amount\no1,-5\n"), "producer_sha256": sha[0]},
                {"tables": {"orders": self.t_none}, "output": w("out/none.csv", outs[1]),
                 "expected": w("pos_exp.csv", "order_id,amount\n"), "producer_sha256": sha[1]}]
        p = {"path": prod}
        if helpers is not None:
            p["helpers"] = helpers
        if reads is not None:
            p["reads"] = reads
        x = {"id": "C_neg", "rule": "flag negative amounts", "producer": p, "columns": ["order_id", "amount"],
             "kind": "check", "fixture_outputs": runs}
        return R22.producer_problem(self.r, F.typed(self.r, x), None, roots)[0]

    def refused_outside(self, prod, path, **k):
        p = self.check(prod, **k) or ""
        self.assertIn("outside its folder", p, p)
        self.assertIn(path, p)

    def refused(self, prod, path, **k):
        """Controls: refused on both builds (rc10 statically, rc11 by the traced read)."""
        p = self.check(prod, **k)
        self.assertIsNotNone(p)
        if hasattr(CC, "traced_closure"):
            self.assertIn("outside its folder", p, p)
            self.assertIn(path, p)

    def stale_after_edit(self, prod, path, new, **k):
        sha = self.recorded(prod, k.get("helpers"), k.get("roots"), k.get("reads"))
        self.assertIsNone(self.check(prod, sha, **k))
        F.wt(self.r, path, new)
        self.assertIn("stale", self.check(prod, sha, **k) or "")


class IncompleteReads(_Base):
    def test_v10_a1_reproduction_incomplete_reads_does_not_silence_other_reads(self):   # rc10-fail
        F.wt(self.r, "extra/b.json", '{"t": 0}')
        F.wt(self.r, PY, "import json\nfrom pathlib import Path\nT = json.load(open('shared/limits.json'))['t']\n"
                         "T += json.load(open(Path('extra') / 'b.json'))['t']\n" + PY_IO)
        self.refused_outside(PY, "extra/b.json", reads=["shared/limits.json"])
        self.stale_after_edit(PY, "extra/b.json", '{"t": 1}', reads=["shared/limits.json", "extra"])

    def test_static_hints_never_switch_tracing_off(self):                               # rc10-fail
        F.wt(self.r, "extra/b.json", '{"t": 0}')
        F.wt(self.r, PY, "import json\nT = json.load(open('shared/limits.json'))['t']\n"
                         "T += json.load(open('extra/' + 'b.json'))['t']\n" + PY_IO)
        self.refused_outside(PY, "extra/b.json", helpers=["shared/limits.json"])


class PythonComputedPaths(_Base):
    def test_v10_a2_reproduction_path_division_read_text(self):                         # rc10-fail
        F.wt(self.r, PY, "import json\nfrom pathlib import Path\nT = json.loads((Path('shared') / 'limits.json').read_text())['t']\n" + PY_IO)
        self.refused_outside(PY, "shared/limits.json")
        self.stale_after_edit(PY, "shared/limits.json", '{"t": 1}', reads=["shared"])

    def test_v10_a2_reproduction_path_variable_read_text(self):                         # rc10-fail
        F.wt(self.r, PY, "import json\nfrom pathlib import Path\np = Path('shared') / 'limits.json'\nT = json.loads(p.read_text())['t']\n" + PY_IO)
        self.refused_outside(PY, "shared/limits.json")

    def test_v10_a2_reproduction_aliased_reader(self):                                  # rc10-fail
        F.wt(self.r, PY, "import json, os\nrd = open\nT = json.load(rd(os.path.join('shared', 'limits.json')))['t']\n" + PY_IO)
        self.refused_outside(PY, "shared/limits.json")

    def test_keyword_argument_read(self):
        F.wt(self.r, PY, "import json, os\nT = json.load(open(file=os.path.join('shared', 'limits.json')))['t']\n" + PY_IO)
        self.refused(PY, "shared/limits.json")

    def test_eval_read(self):                                                           # rc10-fail
        F.wt(self.r, PY, "import json\nT = json.load(eval(\"open('shared/' + 'limits.json')\"))['t']\n" + PY_IO)
        self.refused_outside(PY, "shared/limits.json")

    def test_subprocess_read(self):                                                     # rc10-fail
        F.wt(self.r, PY, "import json, subprocess\nT = json.loads(subprocess.run(['cat', 'shared/' + 'limits.json'], "
                         "capture_output=True, text=True).stdout)['t']\n" + PY_IO)
        self.refused_outside(PY, "shared/limits.json")


class RComputedPaths(_Base):
    def test_v10_a2_reproduction_keyword_file_argument(self):                           # rc10-fail
        F.wt(self.r, RP, "p <- file.path('shared', 'limits.csv')\nT <- read.csv(sep = ',', file = p)$t[1]\n" + R_IO)
        self.refused_outside(RP, "shared/limits.csv")
        # rc14 (review recheck v13, M6): a data table is read through the run's tables, so declaring it in
        # producer.reads no longer binds it: refused until it is one of the run's tables (columns declared)
        self.assertIn("convert each to a CSV under fixtures/", self.check(RP, reads=["shared/limits.csv"]) or "")      # rc15 (review recheck v14): wording

    def test_do_call_read(self):                                                        # rc10-fail
        F.wt(self.r, RP, "T <- do.call(read.csv, list(file = file.path('shared', 'limits.csv')))$t[1]\n" + R_IO)
        self.refused_outside(RP, "shared/limits.csv")

    def test_eval_parse_read(self):                                                     # rc10-fail
        F.wt(self.r, RP, "T <- eval(parse(text = \"read.csv(file.path('shared', 'limits.csv'))$t[1]\"))\n" + R_IO)
        self.refused_outside(RP, "shared/limits.csv")

    def test_computed_source(self):
        F.wt(self.r, "shared/lim.R", "T <- 0\n")
        F.wt(self.r, RP, "d <- 'shared'\nsource(file.path(d, 'lim.R'))\n" + R_IO)
        self.refused(RP, "shared/lim.R")


class InputFolders(_Base):
    def test_v10_a3_reproduction_fixture_lookup_is_refused_unless_a_run_table(self):     # rc10-fail
        # rc14 (review recheck v13, M6): supersedes "fixture lookup is hashed": a table read directly under fixtures/
        # is refused until it is one of the run's tables (read through GATE_TABLE_<name>, columns declared)
        F.wt(self.r, "fixtures/limits.csv", "t\n0\n")
        F.wt(self.r, PY, "import csv\nT = float(next(csv.DictReader(open('fixtures/limits.csv')))['t'])\n" + PY_IO)
        self.assertIn("convert each to a CSV under fixtures/", self.check(PY) or "")   # rc15 (review recheck v14): wording

    def test_data_folder_lookup_is_hashed_without_declaration(self):  # rc10-fail                    # rc10-fail
        # rc15 (review recheck v14), A6/A7: supersedes "a data/ lookup is hashed without declaration": a file under data/ that is not one
        # of the run's tables is refused, declared or not, with the repair to convert it to a declared fixtures CSV
        F.wt(self.r, "data/limits.json", '{"t": 0}')
        F.wt(self.r, RP, "T <- as.numeric(sub('.*: *([0-9.]+).*', '\\\\1', readLines(file.path('data', 'limits.json'))))\n" + R_IO)
        for k in ({}, {"reads": ["data/limits.json"]}):
            p = self.check(RP, self.recorded(RP, reads=k.get("reads")), **k) or ""
            self.assertIn("read ['data/limits.json'] directly", p)
            self.assertIn("convert each to a CSV under fixtures/", p)

    def test_input_tables_are_in_the_hash(self):                                        # rc10-fail
        F.wt(self.r, PY, "T = 0\n" + PY_IO)
        if hasattr(CC, "traced_closure"):
            files = CC.traced_closure(self.r, PY, {"orders": self.t_rows["path"]})["files"]
        else:
            files = CC.producer_closure(self.r, PY)[1]
        self.assertIn("fixtures/neg_in.csv", files)


class Writes(_Base):
    def test_v10_minor_reproduction_computed_write_is_not_refused(self):                # rc10-fail
        F.wt(self.r, PY, PY_IO.replace("with open(os.environ['GATE_OUTPUT'], 'w', newline='') as fh:",
                                       "from pathlib import Path\nwith Path(os.environ['GATE_OUTPUT']).open('w', newline='') as fh:")
             .replace("rows = [", "T = 0\nrows = ["))
        self.assertIsNone(self.check(PY))

    def test_write_only_project_file_is_ignored(self):                                  # rc10-fail
        F.wt(self.r, PY, "import os\nT = 0\nos.makedirs('logs', exist_ok=True)\n"
                         "open(os.path.join('logs', 'run.txt'), 'w').write('x')\n" + PY_IO)
        self.assertIsNone(self.check(PY))

    def test_system_and_temporary_reads_are_ignored(self):  # rc10-fail
        # rc17 (review recheck v16, M6 F2): the read-call allow-list judges open()'s path on any branch: a system file is
        # not a declared settings file, and f.name has no literal source, so both are refused statically now
        F.wt(self.r, PY, "import tempfile\nT = 0\nopen('/etc/hostname').read() if __import__('os').path.exists('/etc/hostname') else None\n"
                         "f = tempfile.NamedTemporaryFile('w+', delete=False); f.write('1'); f.close(); open(f.name).read()\n" + PY_IO)
        p = self.check(PY) or ""
        # rc22 (REFUSE and FLAG): /etc/hostname, a literal that is not a file of the project, stays refused; open(f.name)
        # (no literal source) is now a named flag for the Risk Reviewer (listed in rc22_moved_to_flag.json)
        self.assertIn("/etc/hostname", p)
        self.assertIn("not a file of the project", p)
        # the tracer still ignores system and temporary reads made by a call the allow-list does not know
        F.wt(self.r, PY, "import tempfile, io\nT = 0\nf = tempfile.NamedTemporaryFile('w+', delete=False); f.write('1'); "
                         "f.close(); io.FileIO(f.name).read()\n" + PY_IO)
        self.assertIsNone(self.check(PY))


class GateRun(_Base):
    def test_recorded_output_must_equal_the_gate_run(self):                             # rc10-fail
        F.wt(self.r, PY, "T = 100\n" + PY_IO)              # really flags both rows; the recorded output claims one
        p = self.check(PY) or ""
        self.assertIn("differs from the recorded output", p)

    def test_failing_producer_is_refused(self):                                         # rc10-fail
        F.wt(self.r, PY, "raise SystemExit('boom')  # order_id amount\n")
        self.assertIn("failed when the gate ran it", self.check(PY) or "")

    def test_tracing_unavailable_refuses(self):                                         # rc10-fail
        F.wt(self.r, PY, "T = 0\n" + PY_IO)
        sha = self.recorded(PY)
        try:
            from gates import producer_trace as PT
        except ImportError:
            self.fail("no runtime tracing on this build")
        old = PT.strace_path
        PT.strace_path = lambda: None
        try:
            p = self.check(PY, sha) or ""
        finally:
            PT.strace_path = old
        self.assertIn("tracing is unavailable", p)
        self.assertIsNone(self.check(PY, sha))

    def test_trace_run_command(self):                                                   # rc10-fail
        F.wt(self.r, PY, "T = 0\n" + PY_IO)
        out = os.path.join(self.r, "cli.csv")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = CC.main(["trace-run", self.r, PY, "--table", "orders=" + self.t_rows["path"], "--out", out])
        self.assertEqual(rc, 0, buf.getvalue())
        self.assertEqual(buf.getvalue().splitlines()[0], self.recorded(PY)[0])
        with open(out, encoding="utf-8") as fh:
            self.assertEqual(fh.read().splitlines(), ["order_id,amount", "o1,-5"])

    def test_r_producer_end_to_end(self):  # rc10-fail
        F.wt(self.r, RP, "T <- 0\n" + R_IO)
        self.assertIsNone(self.check(RP))


if __name__ == "__main__":
    unittest.main()
