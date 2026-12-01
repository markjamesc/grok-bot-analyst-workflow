"""rc18 (review recheck v17): one test per confirmed v17 finding, with controls.

N1a: a value that can be text or a number (COALESCE / IFNULL / NULLIF / CASE / IIF / compound / VALUES with a text
branch and a number branch, json_extract, ->>) is refused wherever its type matters, not only next to text (owner
ruling 1). N1b: text derived from a declared text column is refused at every number use, including printf number
conversions (owner ruling 2). N2: the content another read call returns is never a path, directly or through a name;
an aliased Path receiver is recognised (owner ruling 3). N3: a replacement or indirect assignment is a binding (owner
ruling 4). N4: JSON functions typed by what SQLite returns, and the message names the operand the check cannot type
(owner ruling 5). (c): a missing Rscript is not reported as a syntax error; a non-GATE environment variable is named
as such. Synthetic tables and temporary folders only. Tests marked rc17-fail fail on rc17 (901f702) and pass on rc18."""
from __future__ import annotations

import os
import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import sql_preflight as SP
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_rc11_m6_traced import PY, PY_IO, R_IO, RP
from gates.tests.test_fix_v01_rc13_m6_types_literals import _Typed


def _t(h, rows):
    return (h, [dict(zip(h, r)) for r in rows])


T = {"o": _t(["id", "code", "amount"], [["a", "5", "10"], ["b", "Z", "3"], ["c", "010", "10"], ["d", "10", "1"],
                                         ["e", "7", ""]])}
NUM, TXT = ["o.amount"], ["o.id", "o.code"]
TYPE_MSG = ("computed from a text column", "declared as text but used as a number", "text is compared",
            "can be text or a number", "type the check cannot prove")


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
        self.assertTrue(any(m in (p or "") for m in TYPE_MSG), (q, p))
        for w in want:
            self.assertTrue(w in (p or "") or _rc22_in_flags(q, w), (w, p, q))   # rc22: or in its flags
        return p

    def passes(self, q):
        h, p = run(q)
        self.assertIsNotNone(h, (q, p))

    def test_n1a_quoted_fallback_against_a_number(self):                                  # rc17-fail
        self.refused("SELECT id FROM o WHERE coalesce(amount, '0') > 0", "coalesce(amount, '0')", "can be text or a number")

    def test_n1a_every_mixing_construct(self):                                            # rc17-fail
        for q in ("SELECT id FROM o WHERE ifnull(amount, '') = 0",
                  "SELECT id FROM o WHERE CASE WHEN amount > 1 THEN amount ELSE 'none' END > 0",
                  "SELECT id FROM o WHERE iif(amount > 1, amount, 'none') = 1",
                  "SELECT v FROM (SELECT amount AS v FROM o UNION ALL SELECT 'x') WHERE v > 1",
                  "WITH w(v) AS (VALUES (1), ('a')) SELECT v FROM w WHERE v = 1",
                  "SELECT id FROM o WHERE json_extract('{\"a\": 1}', '$.a') = amount",
                  "SELECT id FROM o WHERE '{\"a\": 1}' ->> '$.a' = 1",
                  "SELECT id FROM o WHERE nullif(amount, 'x') > 0"):
            self.refused(q)

    def test_n1a_mixed_used_as_a_number_or_an_order(self):                                # rc17-fail
        for q in ("SELECT coalesce(amount, '0') + 1 FROM o", "SELECT sum(iif(amount > 1, amount, 'x')) FROM o",
                  "SELECT id FROM o ORDER BY coalesce(amount, '-')", "SELECT count(*) FROM o GROUP BY ifnull(amount, '-')",
                  "SELECT row_number() OVER (PARTITION BY coalesce(amount, '-')) FROM o",
                  "SELECT max(coalesce(amount, 'n')) FROM o", "SELECT amount FROM o UNION SELECT 'x' ORDER BY 1"):
            self.refused(q, "can be text or a number")

    def test_n1a_controls(self):
        for q in ("SELECT id FROM o WHERE coalesce(amount, 0) > 0", "SELECT id FROM o WHERE coalesce(code, '') = 'Z'",
                  "SELECT id FROM o WHERE CAST(coalesce(amount, '0') AS REAL) > 0",
                  # rc20 (review recheck v19, N4): a CAST of literal JSON names no column and is refused; the control
                  # builds its JSON from a column
                  "SELECT id FROM o WHERE CAST(json_extract(json_object('a', amount), '$.a') AS INTEGER) = 1",
                  "SELECT CASE WHEN amount > 1 THEN 'big' ELSE 'small' END AS s FROM o ORDER BY s",
                  "WITH w(v) AS (VALUES (1), ('a')) SELECT v FROM w",
                  "SELECT id FROM o ORDER BY code", "SELECT id FROM o ORDER BY amount"):
            self.passes(q)

    def test_n1b_printf_number_conversions_of_derived_text(self):                         # rc17-fail
        for conv in ("d", "i", "f", "e", "g", "x"):
            self.refused(f"SELECT printf('%{conv}', upper(code)) FROM o", "computed from a text column")
        self.refused("WITH w AS (SELECT upper(code) AS k FROM o) SELECT printf('%d', k) FROM w")

    def test_n1b_other_number_uses_of_derived_text(self):                                 # rc17-fail
        for q in ("SELECT substr(code, upper(code)) FROM o", "SELECT char(trim(code)) FROM o",
                  "SELECT ntile(lower(code)) OVER (ORDER BY id) FROM o"):
            self.refused(q, "computed from a text column")

    def test_n1b_controls(self):
        for q in ("SELECT printf('%s', upper(code)) FROM o", "SELECT printf('%d', amount) FROM o",
                  "SELECT printf('%d', length(code)) FROM o", "SELECT id FROM o ORDER BY upper(code)"):
            self.passes(q)

    def test_n4_message_names_the_operand_and_its_cast(self):                             # rc17-fail
        # rc19: json_quote is text (owner ruling); unhex() stays unknown and carries the check
        self.refused("SELECT id FROM o WHERE unhex(code) = '5'", "unhex(code)", "CAST(unhex(code) AS TEXT)")
        self.passes("SELECT id FROM o WHERE CAST(unhex(code) AS TEXT) = '5'")

    def test_n4_json_functions_typed_as_sqlite_returns_them(self):                        # rc17-fail
        self.passes("SELECT id FROM o WHERE json_object('k', code) = '{\"k\":\"Z\"}'")
        self.passes("SELECT id FROM o WHERE json_array(code) <> '[]'")
        self.passes("SELECT id FROM o WHERE json_valid(code) = 1")
        self.refused("SELECT id FROM o WHERE json_extract('{\"a\": 1}', '$.a') = amount")


UNT_PY = "import os, json\nfrom pathlib import Path\nT = 0\nif os.environ.get('NEVER_ON_FIXTURES'):\n    %s\n"
UNT_R = "T <- 0\nif (Sys.getenv('NEVER_ON_FIXTURES') != '') {\n  %s\n}\n"
CFG = [("cfg/current.txt", "shared/rates.txt\n"), ("shared/rates.txt", "1.5\n"), ("cfg/base.txt", "1.0\n"),
       ("shared/north.txt", "1.5\n")]
ALLOW = "reads a file through a path the gate does not allow"
CONTENT = "the content another read call returns"


class ProducerFindings(_Typed):
    def py(self, body, reads=None):
        for f, c in CFG:
            F.wt(self.r, f, c)
        F.wt(self.r, PY, body + PY_IO)
        return self.typed(PY, reads=reads) or ""

    def r_(self, body, reads=None):
        for f, c in CFG:
            F.wt(self.r, f, c)
        F.wt(self.r, RP, body + R_IO)
        return self.typed(RP, reads=reads) or ""

    def test_n2_python_read_content_as_path(self):                                        # rc17-fail
        for line in ("T = float(open(Path('cfg/current.txt').read_text()).read())",
                     "T = float(open(Path('cfg/current.txt').read_bytes()).read())"):
            p = self.py(UNT_PY % line, reads=["cfg/current.txt"])
            self.assertIn(ALLOW, p)
            self.assertIn(CONTENT, p)

    def test_n2_python_read_content_through_a_name(self):                                 # rc17-fail
        p = self.py(UNT_PY % "q = Path('cfg/current.txt').read_text()\n    T = float(open(q).read())",
                    reads=["cfg/current.txt"])
        self.assertIn(CONTENT, p)

    def test_n2_r_read_content_as_path(self):                                             # rc17-fail
        for line in ("T <- as.numeric(readLines(readLines('cfg/current.txt')))",
                     "T <- read.csv(readLines('cfg/current.txt'))",
                     "q <- readLines('cfg/current.txt')\n  T <- as.numeric(readLines(q))"):
            p = self.r_(UNT_R % line, reads=["cfg/current.txt"])
            self.assertIn(CONTENT, p, line)

    def test_n2_aliased_path_receiver(self):                                              # rc17-fail
        body = ("import os, json\nfrom pathlib import Path as P\nT = 0\nname = os.environ.get('REGION', 'north')\n"
                "if os.environ.get('NEVER_ON_FIXTURES'):\n    p = P(os.path.join('shared', name + '.txt'))\n"
                "    T = float(p.open().read())\n")
        self.assertIn(ALLOW, self.py(body))
        body = ("import os, json\nimport pathlib as pl\nT = 0\nname = os.environ.get('REGION', 'north')\n"
                "if os.environ.get('NEVER_ON_FIXTURES'):\n    T = float(pl.Path('shared', name + '.txt').read_text())\n")
        self.assertIn(ALLOW, self.py(body))

    def test_n2_controls_handles_and_literals_pass(self):
        self.assertEqual(self.py(UNT_PY % "with open('shared/rates.txt') as fh:\n        T = float(fh.read())",
                                 reads=["shared/rates.txt"]), "")
        self.assertEqual(self.py("import os\nfrom pathlib import Path as P\nT = 0\n"
                                 "if os.environ.get('NEVER_ON_FIXTURES'):\n    T = float(P('shared/rates.txt').open().read())\n",
                                 reads=["shared/rates.txt"]), "")
        self.assertEqual(self.r_(UNT_R % "con <- file('shared/rates.txt')\n  T <- as.numeric(readLines(con))",
                                 reads=["shared/rates.txt"]), "")

    def test_n3_r_replacement_assignments(self):                                          # rc17-fail
        bad = {}
        for form in ("p[1] <- paste0('shared/', region, '.txt')", "p[[1]] <- 'shared/north.txt'",
                     "names(p) <- 'x'", "substr(p, 1, 3) <- 'xyz'", "p[1] = 'shared/north.txt'"):
            body = ("T <- 0\nregion <- 'north'\np <- 'cfg/base.txt'\nif (Sys.getenv('NEVER_ON_FIXTURES') != '') "
                    + form + "\nT <- as.numeric(readLines(p))\n")
            out = self.r_(body, reads=["cfg/base.txt"])
            # rc22: a rebinding to an undeclared literal is refused by the literal rule (it wins over the flag)
            if "p is bound 2 times" not in out and "names shared/north.txt, which is not declared" not in out:
                bad[form] = out
        self.assertEqual(bad, {})

    def test_n3_python_indirect_bindings(self):                                           # rc17-fail
        bad = {}
        for form in ("p += ''", "(p := 'shared/north.txt')", "for p in []: pass", "p.x = 1", "del p"):
            body = (f"import os\nT = 0\np = 'cfg/base.txt'\nif os.environ.get('NEVER_ON_FIXTURES'):\n    {form}\n"
                    f"T = float(open(p).read())\n")
            out = self.py(body, reads=["cfg/base.txt"])
            # rc22: a rebinding to an undeclared literal is refused by the literal rule (it wins over the flag)
            if ALLOW not in out and "names shared/north.txt, which is not declared" not in out:
                bad[form] = out
        self.assertEqual(bad, {})

    def test_n3_control_once_bound_passes(self):
        self.assertEqual(self.r_("T <- 0\np <- 'cfg/base.txt'\nT <- as.numeric(readLines(p))\n", reads=["cfg/base.txt"]), "")

    def test_c_missing_rscript_is_not_a_syntax_error(self):                               # rc17-fail
        from gates import check_contract as CC
        from gates import path_literals as PL
        F.wt(self.r, "analysis/checks/h.R", "x <- 2\n")
        keep = PL.r_parse_problem
        PL.r_parse_problem = lambda f, t, *a, **k: "Rscript is not available to parse it"
        try:
            out = " ".join(R22.unseen_literal_paths(self.r, "analysis/checks/h.R", [], [], set(), []))
        finally:
            PL.r_parse_problem = keep
        self.assertIn("cannot be checked by R's parser", out)
        self.assertNotIn("fix its syntax", out)

    def test_c_non_gate_environment_variable_is_named_as_such(self):                      # rc17-fail
        p = self.py(UNT_PY % "T = float(open(os.path.join('shared', os.environ.get('REGION', 'north') + '.txt')).read())")
        self.assertIn("the environment variable REGION, which the gate does not supply", p)


if __name__ == "__main__":
    unittest.main()
