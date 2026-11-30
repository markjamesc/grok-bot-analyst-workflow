"""rc14 (owner, final build): file-read sweep for code producers. Each Python and R read form, by a relative or an
absolute project path, directly or through helpers that load helpers, is tried (1) on a branch the fixtures take: the
traced read outside the allowed places is refused; (2) on a branch the fixtures never take: the literal-path scan
refuses it; (3) the same untaken read declared in producer.reads: passes (control). Synthetic files in temporary folders.
Tests marked rc13-fail fail on rc13 (78674f1) and pass on rc14; unmarked tests are controls."""
from __future__ import annotations

import unittest

from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_rc11_m6_traced import PY, PY_IO, R_IO, RP
from gates.tests.test_fix_v01_rc13_m6_types_literals import _Typed

DATA = "shared/limits.txt"
# (name, helper files {path: text with {A} for the absolute project root}, producer read line with {A})
PY_FORMS = [
    ("open relative", {}, "X = open('shared/limits.txt').read()"),
    ("open absolute", {}, "X = open('{A}/shared/limits.txt').read()"),
    ("with open", {}, "with open('shared/limits.txt') as fh: X = fh.read()"),
    ("io.open", {}, "import io; X = io.open('shared/limits.txt').read()"),
    ("pathlib read_text", {}, "import pathlib; X = pathlib.Path('shared/limits.txt').read_text()"),
    ("pathlib absolute", {}, "import pathlib; X = pathlib.Path('{A}/shared/limits.txt').read_text()"),
    ("os.path.join literal parts", {}, "X = open(os.path.join('shared', 'limits.txt')).read()"),
    ("helper import", {"analysis/checks/h1.py": "X = open('shared/limits.txt').read()\n"}, "import h1"),
    ("helper loads helper", {"analysis/checks/h1.py": "import h2\n",
                             "analysis/checks/h2.py": "X = open('shared/limits.txt').read()\n"}, "import h1"),
    ("runpy absolute helper loads helper", {"analysis/checks/h1.py": "import h2\n",
                                            "analysis/checks/h2.py": "X = open('shared/limits.txt').read()\n"},
     "import runpy, sys; sys.path.insert(0, '{A}/analysis/checks'); runpy.run_path('{A}/analysis/checks/h1.py')"),
    ("exec absolute helper", {"analysis/checks/h1.py": "X = open('{A}/shared/limits.txt').read()\n"},
     "exec(open('{A}/analysis/checks/h1.py').read())"),
]
R_FORMS = [
    ("readLines relative", {}, "X <- readLines('shared/limits.txt')"),
    ("readLines absolute", {}, "X <- readLines('{A}/shared/limits.txt')"),
    ("scan", {}, "X <- scan('shared/limits.txt', what = '', quiet = TRUE)"),
    ("file connection", {}, "con <- file('shared/limits.txt'); X <- readLines(con); close(con)"),
    ("file.path literal parts", {}, "X <- readLines(file.path('shared', 'limits.txt'))"),
    ("source helper", {"analysis/checks/h1.R": "X <- readLines('shared/limits.txt')\n"}, "source('analysis/checks/h1.R')"),
    ("helper sources helper", {"analysis/checks/h1.R": "source('analysis/checks/h2.R')\n",
                               "analysis/checks/h2.R": "X <- readLines('shared/limits.txt')\n"}, "source('analysis/checks/h1.R')"),
    ("absolute source helper sources helper", {"analysis/checks/h1.R": "source('analysis/checks/h2.R')\n",
                                               "analysis/checks/h2.R": "X <- readLines('shared/limits.txt')\n"},
     "source('{A}/analysis/checks/h1.R')"),
    ("sys.source absolute", {"analysis/checks/h1.R": "X <- readLines('{A}/shared/limits.txt')\n"},
     "sys.source('{A}/analysis/checks/h1.R', envir = new.env())"),
]


class _Sweep(_Typed):
    def build(self, lang, helpers, line, taken):
        F.wt(self.r, DATA, "0\n")
        A = self.r
        for p, t in helpers.items():
            F.wt(self.r, p, t.replace("{A}", A))
        line = line.replace("{A}", A)
        if lang == "py":
            guard = "import os\nT = 0\n" + (line + "\n" if taken else "if os.environ.get('NEVER_ON_FIXTURES'):\n    " + line + "\n")
            F.wt(self.r, PY, guard + PY_IO)
            return PY
        guard = "T <- 0\n" + (line + "\n" if taken else "if (Sys.getenv('NEVER_ON_FIXTURES') != '') {\n  " + line + "\n}\n")
        F.wt(self.r, RP, guard + R_IO)
        return RP

    def sweep(self, lang, forms):
        bad = {}
        for name, helpers, line in forms:
            for mode in ("taken", "untaken", "declared"):
                self.tearDown(); self.setUp()
                prod = self.build(lang, helpers, line, mode == "taken")
                p = self.typed(prod, reads=[DATA] if mode == "declared" else None)
                ok = (p is None) if mode == "declared" else (p is not None and DATA in p)
                if not ok:
                    bad[f"{lang} {name} [{mode}]"] = p
        return bad


class PythonReads(_Sweep):
    def test_every_python_read_form_is_bound(self):                                        # rc13-fail
        self.assertEqual(self.sweep("py", PY_FORMS), {})


class RReads(_Sweep):
    def test_every_r_read_form_is_bound(self):                                             # rc13-fail
        self.assertEqual(self.sweep("r", R_FORMS), {})


if __name__ == "__main__":
    unittest.main()
