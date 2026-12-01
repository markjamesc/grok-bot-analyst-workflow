"""rc17 (review recheck v16): the v16 findings as reproductions, each with its control.

v16 found on rc16: (F1) text computed from a declared text column (upper(code)) compared with a number passed in an
ordering and BETWEEN, and through a CTE column in an equality; lag(code, 1, 0) was typed text; (F2) a read through a
GATE_ROOT join, an unsupplied GATE_ name with a default, or fs::path_abs(..., start =) on an untaken branch passed;
(F3) an undeclared non-code file in the producer's own folder passed because it was hashed; (F4) balanced but invalid
R (`x <-`) passed the call parser; (F5) ordinary messages with a slash or a percent sign were refused as unresolved
paths (an rc16 regression). Owner rulings (rc17): allow-lists. A function return-type table and one same-type rule
for every comparison site, with the derived-text flag carried through CTE and subquery columns; only the path argument
of a known read call is judged, and it must be the exact GATE_TABLE_<name> / GATE_OUTPUT value or resolve to a declared
run table or settings file; hashed is not declared; R helpers pass R's own parser; string building that reaches no
read call is not judged. Synthetic tables and files only. Tests marked rc16-fail fail on rc16 (9e00d9c) and pass on
rc17; unmarked tests are controls."""
from __future__ import annotations

import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import sql_preflight as SP
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_rc11_m6_traced import PY, PY_IO, R_IO, RP
from gates.tests.test_fix_v01_rc13_m6_types_literals import _Typed


def _t(h, rows):
    return (h, [dict(zip(h, r)) for r in rows])


T = {"o": _t(["id", "code", "amount"], [["a", "5", "10"], ["b", "Z", "3"], ["c", "010", "10"], ["d", "10", "1"]])}
NUM, TXT = ["o.amount"], ["o.id", "o.code"]
TYPE_MSG = ("computed from a text column", "declared as text but used as a number", "text is compared")


def run(q):
    return R22.sql_run(q, T, NUM, TXT)


class SqlFindings(unittest.TestCase):
    def refused(self, q):
        h, p = run(q)
        self.assertIsNone(h, q)
        self.assertTrue(any(m in (p or "") for m in TYPE_MSG), (q, p))

    def passes(self, q):
        h, p = run(q)
        self.assertIsNotNone(h, (q, p))

    def test_f1_derived_text_ordered_against_a_number(self):                              # rc16-fail
        self.refused("SELECT id FROM o WHERE upper(code) > 10")

    def test_f1_derived_text_between_numbers(self):                                       # rc16-fail
        self.refused("SELECT id FROM o WHERE upper(code) BETWEEN 0 AND 9")

    def test_f1_derived_text_through_a_cte_column(self):                                  # rc16-fail
        self.refused("WITH w AS (SELECT id, upper(code) AS k FROM o) SELECT id FROM w WHERE k = 10")

    def test_f1_derived_text_through_a_subquery_column(self):                             # rc16-fail
        self.refused("SELECT id FROM (SELECT id, trim(code) AS k FROM o) WHERE k < 5")

    def test_f1_lag_default_of_another_type(self):                                        # rc16-fail
        self.refused("WITH w AS (SELECT id, lag(code, 1, 0) OVER (ORDER BY id) AS p FROM o) SELECT id FROM w WHERE p = upper('0')")

    def test_f1_derived_unknown_against_text(self):                                       # rc16-fail
        self.refused("WITH w AS (SELECT id, unhex(code) AS k FROM o) SELECT id FROM w WHERE k = 'a'")   # rc19: json_quote is text

    def test_f1_controls_text_with_text(self):
        for q in ("SELECT id FROM o WHERE upper(code) > 'M'", "SELECT id FROM o WHERE upper(code) BETWEEN 'A' AND 'Z'",
                  "WITH w AS (SELECT id, upper(code) AS k FROM o) SELECT id FROM w WHERE k = '10'",
                  "WITH w AS (SELECT id, lag(code, 1, '0') OVER (ORDER BY id) AS p FROM o) SELECT id FROM w WHERE p = '0'",
                  "SELECT id FROM o WHERE length(code) > 2", "SELECT id FROM o WHERE amount BETWEEN 1 AND 5",
                  "SELECT id FROM o WHERE CAST(amount AS TEXT) = code"):
            self.passes(q)


UNT_PY = "import os, json\nfrom pathlib import Path\nT = 0\nif os.environ.get('NEVER_ON_FIXTURES'):\n    %s\n"
UNT_R = "T <- 0\nif (Sys.getenv('NEVER_ON_FIXTURES') != '') {\n  %s\n}\n"
RATES = [("shared/rates.txt", "1.5\n")]
ALLOW = "reads a file through a path the gate does not allow"


class ProducerFindings(_Typed):
    def py(self, line, files=(), reads=None):
        for f, c in files:
            F.wt(self.r, f, c)
        F.wt(self.r, PY, UNT_PY % line + PY_IO)
        return self.typed(PY, reads=reads) or ""

    def r_(self, line, files=(), reads=None, extra=()):
        for f, c in list(files) + list(extra):
            F.wt(self.r, f, c)
        F.wt(self.r, RP, UNT_R % line + R_IO)
        return self.typed(RP, reads=reads) or ""

    def test_f2_gate_root_join(self):                                                     # rc16-fail
        p = self.py("T = float(open(os.path.join(os.environ['GATE_ROOT'], 'shared', 'rates.txt')).read())", RATES)
        self.assertIn(ALLOW, p)
        self.assertIn("GATE_ROOT", p)

    def test_f2_gate_root_join_declared_is_still_refused(self):                           # rc16-fail
        p = self.py("T = float(open(os.path.join(os.environ['GATE_ROOT'], 'shared', 'rates.txt')).read())", RATES,
                    reads=["shared/rates.txt"])
        self.assertIn(ALLOW, p)

    def test_f2_unsupplied_gate_name_with_default(self):                                  # rc16-fail
        p = self.py("T = float(open(os.path.join(os.environ.get('GATE_DATA', 'shared'), 'rates.txt')).read())", RATES)
        self.assertIn(ALLOW, p)

    def test_f2_r_gate_root(self):                                                        # rc16-fail
        p = self.r_("T <- as.numeric(readLines(file.path(Sys.getenv('GATE_ROOT'), 'shared', 'rates.txt')))", RATES)
        self.assertIn(ALLOW, p)

    def test_f2_r_path_abs_start(self):                                                   # rc16-fail
        p = self.r_("base <- 'shared'\n  T <- as.numeric(readLines(fs::path_abs('rates.txt', start = base)))", RATES)
        self.assertIn(ALLOW, p)

    def test_f2_control_literal_declared_passes(self):
        self.assertEqual(self.py("T = float(open(os.path.join('shared', 'rates.txt')).read())", RATES,
                                 reads=["shared/rates.txt"]), "")

    def test_f3_undeclared_file_beside_the_producer(self):                                # rc16-fail
        for name in ("lookup.hdf", "lookup"):
            f = f"analysis/checks/{name}"
            p = self.py(f"T = float(open('{f}').read())", [(f, "1\n")])
            self.assertIn(f"names {f}, which is not declared", p, name)

    def test_f3_control_declared_beside_the_producer_passes(self):
        f = "analysis/checks/lookup"
        self.assertEqual(self.py(f"T = float(open('{f}').read())", [(f, "1\n")], reads=[f]), "")

    def test_f4_r_helper_that_r_cannot_parse(self):                                       # rc16-fail
        p = self.r_("source('analysis/checks/helper.R')", extra=[("analysis/checks/helper.R", "x <-\n")])
        self.assertIn("cannot be parsed by R", p)

    def test_f4_control_valid_helper_passes(self):
        self.assertEqual(self.r_("source('analysis/checks/helper.R')",
                                 extra=[("analysis/checks/helper.R", "x <- 1\n")]), "")

    def test_f5_python_rate_message(self):                                                # rc16-fail
        F.wt(self.r, PY, "n = 3\nprint(f'{n} rows/sec')\nT = 0\n" + PY_IO)
        self.assertIsNone(self.typed(PY))

    def test_f5_r_rate_message(self):                                                     # rc16-fail
        F.wt(self.r, RP, "n <- 3\nmessage(sprintf('%.1f kg/day', n))\nT <- 0\n" + R_IO)
        self.assertIsNone(self.typed(RP))


if __name__ == "__main__":
    unittest.main()
