"""rc19 (review recheck v18): each v18 finding (F1-F5) and section-4 residual, as reproduced on rc18 (07a9dc9) by the
confirm script, is closed; the owner's rulings of 2026-11-30, 8:47 PM CT hold.

- F1: ORDER BY (1) on a mixed column, and GROUP BY an output alias that is also an input column, are refused;
- F2: datetime(text, 'unixepoch') is refused; a non-literal modifier is refused;
- F3: Path bound twice, then p.open(), is refused at the gate;
- F4: an R for loop variable, a Python match capture (computed paths) and an R list element are refused at the gate;
- F5: ORDER BY json_extract(...) stays refused and its CAST AS REAL repair passes (an rc18 regression);
- residuals: count(DISTINCT mixed) and a mixed UNION column are refused; sum('amount') is refused;
- rulings: json_quote is text (json_quote(amount) > 5 is refused as text against a number); an unknown value next to a
  number is refused.
Synthetic tables and temporary folders. Tests marked rc18-fail fail on rc18 (07a9dc9) and pass on rc19."""
from __future__ import annotations

import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import sql_preflight as SP
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_rc11_m6_traced import PY, PY_IO, R_IO, RP
from gates.tests.test_fix_v01_rc13_m6_types_literals import _Typed


def _t(h, rows):
    return (h, [dict(zip(h, r)) for r in rows])


T = {"o": _t(["id", "code", "amount"], [["a", "5", "10"], ["b", "Z", "3"], ["c", "010", "10"], ["d", "10", "1"],
                                         ["e", "7", ""]]),
     "j": _t(["id", "payload", "date_text"], [["a", "{\"n\": 10}", "2026-01-05"], ["b", "{\"n\": 9}", "2026-01-06"],
                                              ["c", "{\"n\": 100}", "1700000000"]])}
NUM, TXT = ["o.amount"], ["o.id", "o.code", "j.id", "j.payload", "j.date_text"]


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

    def test_f1_positional_order_in_brackets(self):                                       # rc18-fail
        self.refused("SELECT coalesce(amount, '0') AS v FROM o ORDER BY (1)", "write the column")
        self.refused("SELECT id FROM o ORDER BY 1", "write the column")

    def test_f1_group_by_alias_that_is_an_input_column(self):                             # rc18-fail
        self.refused("WITH w(v) AS (SELECT coalesce(amount, '0') FROM o) SELECT CAST(v AS REAL) AS v, count(*) AS n "
                     "FROM w GROUP BY v", "rename the alias")

    def test_f1_controls(self):
        self.passes("WITH w(v) AS (SELECT coalesce(amount, '0') FROM o) SELECT CAST(v AS REAL) AS r, count(*) AS n "
                    "FROM w GROUP BY CAST(v AS REAL)")
        self.passes("WITH w(v) AS (SELECT coalesce(amount, '0') FROM o) SELECT CAST(v AS REAL) AS r, count(*) AS n "
                    "FROM w GROUP BY r")

    def test_f2_time_value_modifier(self):                                                # rc18-fail
        self.refused("SELECT datetime(trim(date_text), 'unixepoch') AS d FROM j", "'unixepoch'")
        self.refused("SELECT datetime(date_text, 'unixepoch') AS d FROM j", "'unixepoch'")
        self.refused("SELECT datetime(date_text, id) AS d FROM j", "not a literal")

    def test_f2_controls(self):
        self.passes("SELECT datetime(trim(date_text)) AS d FROM j")
        self.passes("SELECT date(date_text, '+1 day') AS d FROM j")

    def test_f5_json_sort_and_its_cast_repair(self):                                      # rc18-fail
        self.refused("SELECT id FROM j ORDER BY json_extract(payload, '$.n')", "can be text or a number")
        self.passes("SELECT id FROM j ORDER BY CAST(json_extract(payload, '$.n') AS REAL)")
        self.passes("SELECT id FROM j WHERE CAST(json_extract(payload, '$.n') AS REAL) > 9")
        self.passes("SELECT id FROM j ORDER BY CAST(payload ->> '$.n' AS REAL)")

    def test_residual_dedup_of_mixed_values(self):                                        # rc18-fail
        self.refused("SELECT count(DISTINCT coalesce(amount, '0')) AS n FROM o", "COUNT(DISTINCT")
        self.refused("SELECT count(*) AS n FROM (SELECT coalesce(amount, '0') AS v FROM o UNION SELECT 0)", "UNION")
        self.refused("SELECT DISTINCT coalesce(amount, '0') AS v FROM o", "SELECT DISTINCT")

    def test_residual_aggregate_of_a_quoted_name(self):                                   # rc18-fail
        self.refused("SELECT sum('amount') AS s FROM o", "name the column without quotes")
        self.refused("SELECT count(1) AS n FROM o", "count(*)")

    def test_ruling_json_quote_is_text(self):                                             # rc18-fail
        self.refused("SELECT id FROM o WHERE json_quote(amount) > 5", "text is compared")
        self.passes("SELECT id FROM o WHERE json_quote(code) = '\"5\"'")

    def test_ruling_unknown_next_to_a_number(self):                                       # rc18-fail
        self.refused("SELECT id FROM o WHERE zeroblob(1) = 5", "zeroblob(1)", "CAST(")
        self.refused("SELECT id FROM o WHERE amount < randomblob(2)", "randomblob(2)")
        self.passes("SELECT id FROM o WHERE rowid > 2")


UNT = "T <- 0\nif (Sys.getenv('NEVER_ON_FIXTURES') != '') {\n  %s\n}\n"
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

    def test_f3_path_bound_twice_then_open(self):                                         # rc18-fail
        out = self.py("import os\nfrom pathlib import Path\nT = 0\nname = os.environ.get('REGION', 'north')\n"
                      "p = Path('cfg/base.txt')\nif os.environ.get('NEVER_ON_FIXTURES'):\n"
                      "    p = Path('shared') / (name + '.txt')\nT = float(p.open().read())\n", reads=["cfg/base.txt"])
        self.assertIn("bound 2 times", out)

    def test_f4_r_for_loop_variable(self):                                                # rc18-fail
        out = self.r_("T <- 0\nregion <- Sys.getenv('REGION', 'north')\np <- 'cfg/base.txt'\n"
                      "if (Sys.getenv('NEVER_ON_FIXTURES') != '') { for (p in paste0('shared/', region, '.txt')) {} }\n"
                      "T <- as.numeric(readLines(p))\n", reads=["cfg/base.txt"])
        self.assertIn("bound 2 times", out)

    def test_f4_python_match_capture(self):                                               # rc18-fail
        out = self.py("import os\nT = 0\nregion = os.environ.get('REGION', 'north')\np = 'cfg/base.txt'\n"
                      "if os.environ.get('NEVER_ON_FIXTURES'):\n    match {'path': 'shared/' + region + '.txt'}:\n"
                      "        case {'path': p}:\n            pass\nT = float(open(p).read())\n", reads=["cfg/base.txt"])
        self.assertIn("bound 2 times", out)

    def test_f4_r_list_element(self):                                                     # rc18-fail
        out = self.r_("T <- 0\nregion <- 'north'\ncfg <- list()\ncfg$path <- 'cfg/base.txt'\n"
                      "if (Sys.getenv('NEVER_ON_FIXTURES') != '') cfg$path[1] <- paste0('shared/', region, '.txt')\n"
                      "T <- as.numeric(readLines(cfg$path))\n", reads=["cfg/base.txt"])
        self.assertIn("list element", out)

    def test_controls_bound_once(self):
        self.assertEqual(self.py("import os\nfrom pathlib import Path\nT = 0\np = Path('cfg/base.txt')\n"
                                 "T = float(p.open().read())\n", reads=["cfg/base.txt"]), "")
        self.assertEqual(self.r_("T <- 0\np <- 'cfg/base.txt'\nT <- as.numeric(readLines(p))\n", reads=["cfg/base.txt"]), "")


if __name__ == "__main__":
    unittest.main()
