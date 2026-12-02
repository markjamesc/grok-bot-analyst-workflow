"""rc16 (review recheck v15): the v15 findings as reproductions, each with its control.

v15 found on rc15: (N1) a numeric CAST carried through a CTE column (also as a USING key and a CASE WHEN value) let a
text column of codes be compared as a number; (N2) a row comparison with redundant brackets on both sides was not
classified; (N3) a read nested inside a write destination (open(Path(lit).read_text(), 'w'), csv.writer(open(lit)),
to_csv(open(lit)), writeLines(con = readLines(lit))) was exempted with the destination (an rc15 regression); (N4) R path
builders with a named argument or collapse were not resolved and escaped the literal scan; (N5) a table in a format
outside the extension list (.hdf, no extension) was traced but never typed or declared; (N6) an R helper with a syntax
error passed (Python was refused). Owner rulings (rc16): typing is total and fail closed (unknown counts as not text);
brackets are stripped on both sides; only the exact write destination is exempt; an unresolvable path-building call
is refused with a named repair; every non-code, non-run-table file read must be declared, whatever its extension; an
unparseable helper is refused. Synthetic tables and files only. Tests marked rc15-fail fail on rc15 (9d5c851) and pass
on rc16; unmarked tests are controls."""
from __future__ import annotations

import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import sql_preflight as SP
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_rc11_m6_traced import PY, PY_IO, R_IO, RP
from gates.tests.test_fix_v01_rc13_m6_types_literals import _Typed


def _t(h, rows):
    return (h, [dict(zip(h, r)) for r in rows])


T = {"o": _t(["id", "code", "amount"], [["a", "5", "10"], ["b", "Z", "3"], ["c", "010", "10"]]),
     "b": _t(["id", "amount"], [["a", "10"], ["c", "10"]])}
NUM, TXT = ["o.amount", "b.amount"], ["o.id", "o.code", "b.id"]


def run(q):
    return R22.sql_run(q, T, NUM, TXT)


class SqlFindings(unittest.TestCase):
    def refused(self, q):
        r = run(q)
        self.assertIsNone(r[0], q)
        self.assertIn("o.code declared as text but used as a number", r[1])

    def test_n1_numeric_cast_through_a_cte(self):                                         # rc15-fail
        self.refused("WITH n AS (SELECT CAST(amount AS NUMERIC) AS k FROM b) SELECT o.id FROM o, n WHERE o.code = n.k")

    def test_n1_sibling_cte_using_key(self):                                              # rc15-fail
        self.refused("WITH n AS (SELECT CAST(amount AS NUMERIC) AS code FROM b) SELECT id FROM o JOIN n USING (code)")

    def test_n1_sibling_cte_case_when(self):                                              # rc15-fail
        self.refused("WITH n AS (SELECT CAST(amount AS NUMERIC) AS k FROM b) "
                     "SELECT CASE o.code WHEN n.k THEN 1 ELSE 0 END FROM o, n")

    def test_n1_cast_to_text_through_a_cte_passes(self):                                  # rc15-fail (rc15 wrongly refused it)
        self.assertIsNotNone(run("WITH n AS (SELECT CAST(amount AS TEXT) AS k FROM b) "
                                 "SELECT o.id FROM o, n WHERE o.code = n.k")[0])

    def test_n2_wrapped_both_sides(self):                                                 # rc15-fail
        self.refused("SELECT id FROM o WHERE ((id, code)) = ((SELECT id, amount FROM b))")

    def test_n2_valid_wrapped_in_passes(self):                                            # rc15-fail (rc15: width mismatch)
        self.assertIsNotNone(run("SELECT id FROM b WHERE ((id, amount)) IN (SELECT id, amount FROM b)")[0])

    def test_n2_twin_wrapped_in_is_refused(self):                                         # rc15-fail (rc15 refused it as a width mismatch, not as a type)
        self.refused("SELECT id FROM o WHERE ((id, code)) IN (SELECT id, amount FROM b)")


UNTAKEN_PY = "import os, json, csv\nfrom pathlib import Path\nT = 0\nif os.environ.get('NEVER_ON_FIXTURES'):\n"
UNTAKEN_R = "T <- 0\nif (Sys.getenv('NEVER_ON_FIXTURES') != '') {\n  %s\n}\n"


class ProducerFindings(_Typed):
    def py(self, body, files=(), reads=None):
        for f, c in files:
            F.wt(self.r, f, c)
        F.wt(self.r, PY, body + PY_IO)
        return self.typed(PY, reads=reads) or ""

    def r_(self, body, files=(), reads=None):
        for f, c in files:
            F.wt(self.r, f, c)
        F.wt(self.r, RP, body + R_IO)
        return self.typed(RP, reads=reads) or ""

    DEST = [("shared/destination.txt", "logs/out.txt\n")]

    def test_n3_read_nested_in_a_python_write_destination(self):                          # rc15-fail
        p = self.py(UNTAKEN_PY + "    open(Path('shared/destination.txt').read_text().strip(), 'w').write('x')\n", self.DEST)
        self.assertIn("names shared/destination.txt", p)

    def test_n3_read_handle_given_to_a_writer(self):                    # control: rc15 refused this form too
        p = self.py(UNTAKEN_PY + "    csv.writer(open('shared/result.txt')).writerow([1])\n", [("shared/result.txt", "a\n")])
        self.assertIn("names shared/result.txt", p)

    def test_n3_r_read_nested_in_con(self):                                               # rc15-fail
        p = self.r_(UNTAKEN_R % "writeLines('x', con = readLines('shared/destination.txt'))", self.DEST)
        self.assertIn("names shared/destination.txt", p)

    def test_n3_control_plain_write_is_not_a_read(self):
        p = self.py("import os\nT = 0\nos.makedirs('logs', exist_ok=True)\n"
                    "open(os.path.join('logs', 'run.txt'), 'w').write('x')\n")
        self.assertEqual(p, "")

    def test_n4_r_named_argument_in_file_path(self):                                      # rc15-fail
        p = self.r_(UNTAKEN_R % "T <- as.numeric(readLines(file.path('shared', leaf = 'limits.txt')))",
                    [("shared/limits.txt", "0\n")])
        self.assertIn("reads a file through a path the gate does not allow", p)      # rc17: read-call allow-list
        self.assertIn("a literal path to a declared run table", p)

    def test_n4_r_collapse(self):                                                         # rc15-fail
        p = self.r_(UNTAKEN_R % "T <- as.numeric(readLines(paste0('shared/', 'limits.txt', collapse = '')))",
                    [("shared/limits.txt", "0\n")])
        self.assertIn("reads a file through a path the gate does not allow", p)      # rc17: read-call allow-list

    def test_n4_control_literal_parts_are_resolved(self):
        p = self.r_(UNTAKEN_R % "T <- as.numeric(readLines(file.path('shared', 'limits.txt')))",
                    [("shared/limits.txt", "0\n")], reads=["shared/limits.txt"])
        self.assertEqual(p, "")

    def test_n5_unlisted_extension_is_refused_undeclared(self):                           # rc15-fail
        p = self.py("T = float(open('analysis/checks/lookup.hdf').read().split()[1])\n",
                    [("analysis/checks/lookup.hdf", "t\n0\n")])
        self.assertIn("read ['analysis/checks/lookup.hdf'] without declaring them", p)

    def test_n5_no_extension_is_refused_undeclared(self):                                 # rc15-fail
        p = self.py("T = float(open('analysis/checks/lookup').read().split()[1])\n",
                    [("analysis/checks/lookup", "t\n0\n")])
        self.assertIn("read ['analysis/checks/lookup'] without declaring them", p)

    def test_n5_control_declared_settings_file_passes(self):
        p = self.py("T = float(open('analysis/checks/lookup').read().split()[1])\n",
                    [("analysis/checks/lookup", "t\n0\n")], reads=["analysis/checks/lookup"])
        self.assertEqual(p, "")

    def test_n6_r_helper_that_does_not_parse(self):                                       # rc15-fail
        p = self.r_(UNTAKEN_R % "source('analysis/checks/helper.R')", [("analysis/checks/helper.R", "x <- (\n")])
        self.assertIn("analysis/checks/helper.R cannot be parsed", p)

    def test_n6_control_python_helper_that_does_not_parse(self):
        p = self.py(UNTAKEN_PY + "    exec(open('analysis/checks/helper.py').read())\n",
                    [("analysis/checks/helper.py", "x = (\n")])
        self.assertIn("analysis/checks/helper.py cannot be parsed", p)


if __name__ == "__main__":
    unittest.main()
