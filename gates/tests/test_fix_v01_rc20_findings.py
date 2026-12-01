"""rc20 (review recheck v19): each v19 finding, as reproduced on rc19 (3d16655) and rc18 by confirm_v19_on_rc19.py, is
closed at the gate, and its family is refused with a named repair (owner ruling of 2026-11-30, 9:40 PM CT).

- N1: ORDER BY +1 on a mixed column; a COLLATE alias that looks like the same bare column in GROUP BY;
- N2: Path built from a directory variable and a computed name, then p.open() on an untaken branch;
- N3: R assign() with a computed name over a file.path() binding;
- N4: sum(CAST('amount' AS REAL)) and sum(trim('amount'));
- N5: the strftime repair keeps the format (and is exact);
- (c): the indirect-binding message tells the analyst something that clears it.
Tests marked rc19-fail fail on rc19 (3d16655) and pass on rc20."""
from __future__ import annotations

import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import sql_preflight as SP
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_rc11_m6_traced import PY, PY_IO, R_IO, RP
from gates.tests.test_fix_v01_rc13_m6_types_literals import _Typed


def _t(h, rows):
    return (h, [dict(zip(h, r)) for r in rows])


T = {"o": _t(["id", "code", "amount", "seconds"], [["a", "x", "10", "1700000000"], ["b", "X", "", "1700000100"],
                                                    ["c", "y", "3", "1600000000"]])}
NUM, TXT = ["o.amount", "o.seconds"], ["o.id", "o.code"]


def run(q):
    return R22.sql_run(q, T, NUM, TXT)


def _rc22_in_flags(q, phrase):
    """rc22 (REFUSE and FLAG): the expected message is still emitted, as a named flag of the same (refused) query"""
    from gates import sql_preflight as _SP
    _h, _p, fl = _SP.run_on_fixture_flags(q, T, NUM, TXT)
    return any(phrase in f for f in fl)


class SqlFindings(unittest.TestCase):
    def refused(self, q, *want):
        h, p = run(q)
        self.assertIsNone(h, q)
        for w in want:
            self.assertTrue(w in (p or "") or _rc22_in_flags(q, w), (w, p, q))   # rc22: or in its flags
        return p

    def passes(self, q):
        h, p = run(q)
        self.assertIsNotNone(h, (q, p))

    def test_n1_unary_plus_position(self):                                                # rc19-fail
        self.refused("SELECT coalesce(amount, '0') AS v FROM o ORDER BY +1", "names no column", "write the column")

    def test_n1_collate_alias(self):                                                      # rc19-fail
        self.refused("SELECT code COLLATE NOCASE AS code, count(*) AS n FROM o GROUP BY code", "COLLATE is not accepted",
                     "lower(code) AS code_k")

    def test_n1_repairs(self):
        self.passes("SELECT coalesce(amount, 0) AS v FROM o ORDER BY v")
        self.passes("SELECT lower(code) AS code_k, count(*) AS n FROM o GROUP BY code_k")

    def test_n4_quoted_name_through_cast_or_text_function(self):                          # rc19-fail
        self.refused("SELECT sum(CAST('amount' AS REAL)) AS s FROM o", "names no column", "name the column without quotes")
        self.refused("SELECT sum(trim('amount')) AS s FROM o", "names no column", "name the column without quotes")

    def test_n4_repair(self):
        self.passes("SELECT sum(amount) AS s FROM o")

    def test_n5_strftime_repair_keeps_the_format(self):                                   # rc19-fail
        p = self.refused("SELECT strftime('%Y', seconds, 'unixepoch') AS y FROM o", "'unixepoch'")
        self.assertIn("strftime('%Y', 2440587.5 + (seconds) / 86400.0)", p)
        self.passes("SELECT strftime('%Y', 2440587.5 + (seconds) / 86400.0) AS y FROM o")


BASE = [("cfg/base.txt", "1.0\n"), ("shared/north.txt", "1.5\n")]


class ProducerFindings(_Typed):
    def py(self, body, reads=None):
        for f, c in BASE:
            F.wt(self.r, f, c)
        F.wt(self.r, PY, body + PY_IO)
        return self.typed(PY, reads=reads) or ""

    def r_(self, body, reads=None):
        for f, c in BASE:
            F.wt(self.r, f, c)
        F.wt(self.r, RP, body + R_IO)
        return self.typed(RP, reads=reads) or ""

    def test_n2_directory_variable_then_open(self):                                       # rc19-fail
        out = self.py("import os\nfrom pathlib import Path\nT = 0\nbase = Path('shared')\nname = os.environ.get('REGION', 'north')\n"
                      "p = base / (name + '.txt')\nif os.environ.get('NEVER_ON_FIXTURES'):\n    T = float(p.open().read())\n")
        self.assertIn("p.open()", out)
        self.assertIn("REGION", out)

    def test_n3_r_computed_assign_over_file_path(self):                                   # rc19-fail
        out = self.r_("T <- 0\nregion <- Sys.getenv('REGION', 'north')\nnm <- 'p'\np <- file.path('cfg', 'base.txt')\n"
                      "if (Sys.getenv('NEVER_ON_FIXTURES') != '') assign(nm, paste0('shared/', region, '.txt'))\n"
                      "T <- as.numeric(readLines(p))\n", reads=["cfg/base.txt"])
        self.assertIn("binds names indirectly", out)

    def test_c_indirect_message_names_a_working_repair(self):                             # rc19-fail
        out = self.r_("T <- 0\nnm <- 'q'\np <- 'cfg/base.txt'\nassign(nm, 1)\nT <- as.numeric(readLines(p))\n",
                      reads=["cfg/base.txt"])
        self.assertIn("write the literal path in the read itself", out)
        self.assertNotIn("bind the path to its own name once", out)
        self.assertEqual(self.r_("T <- 0\nnm <- 'q'\nassign(nm, 1)\nT <- as.numeric(readLines('cfg/base.txt'))\n",
                                 reads=["cfg/base.txt"]), "")

    def test_controls(self):
        self.assertEqual(self.py("import os\nfrom pathlib import Path\nT = 0\nbase = Path('cfg')\np = base / 'base.txt'\n"
                                 "T = float(p.open().read())\n", reads=["cfg/base.txt"]), "")
        self.assertEqual(self.r_("T <- 0\np <- file.path('cfg', 'base.txt')\nT <- as.numeric(readLines(p))\n",
                                 reads=["cfg/base.txt"]), "")


if __name__ == "__main__":
    unittest.main()
