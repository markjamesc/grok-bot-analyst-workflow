"""rc18 (review recheck v17, M6 N2 / N3; owner rulings 3 and 4): read paths as generated sweeps.

CONTENT: every call on the gate's Python and R read lists that returns a file's content (not a handle) is refused when
its result is used as another read's path, directly or through a name (a file named inside another file is never
checked). HANDLES: handle and connection constructors (open, gzip.open, Path(...).open(), file(), gzfile()) and
pass-throughs (Path, PurePath, str, fs::path on literals) in the path position are allowed. ALIASES: Path, PurePath
and pathlib imported under another name are recognised as receivers and wrappers. BINDINGS: every replacement or
indirect assignment (Python item / attribute / augmented assignment, walrus, for and with targets, mutating methods,
del, global; R [<-, [[<-, $<-, @<-, names()<-, substr()<-, attr()<-, assign(), <<-, ->) is a second binding, so a
name bound once to a literal path and then changed is refused at a read. Synthetic files in temporary folders. Tests
marked rc17-fail fail on rc17 (901f702) and pass on rc18."""
from __future__ import annotations

import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import path_literals as PL
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_rc11_m6_traced import PY, PY_IO, R_IO, RP
from gates.tests.test_fix_v01_rc13_m6_types_literals import _Typed

read_args = R22.read_args
PYH = "import os, io, gzip, json, runpy, shutil, linecache, fileinput, codecs, tarfile, zipfile, shelve, sqlite3\n" \
      "import importlib.util\nimport pandas as pd\nimport numpy as np\nfrom pathlib import Path\n"
LIT = "'shared/limits.txt'"
PY_HANDLE_CTORS = getattr(PL, "_PY_HANDLE_CTORS", set())
R_CONNECTIONS = {"file", "gzfile", "bzfile", "xzfile"}


def kinds(lang, code):
    return read_args("a.py" if lang == "py" else "a.R", (PYH if lang == "py" else "") + code + "\n") or []


def outer(lang, code):
    """the judgement of the outer read whose path is under test: the read call on the code's last line"""
    r = kinds(lang, code)
    last = code.strip().splitlines()[-1].strip()
    hits = [x for x in r if last.startswith(x["show"]) or x["show"] == last]
    hits = [x for x in hits if x["show"] == last] or hits
    return hits[0] if hits else None


def py_call(name, pos, path):
    return f"{name}({', '.join(['None'] * pos + [path])})"


class Content(unittest.TestCase):
    def test_python_read_content_as_a_path(self):                                         # rc17-fail
        bad = []
        for name, (pos, _kw) in PL.PY_READ_CALLS.items():
            if name in PY_HANDLE_CTORS:
                continue
            inner = py_call(name, pos, LIT)
            for code in (f"open({inner})", f"q = {inner}\nopen(q)"):
                j = outer("py", code)
                if not j or j["kind"] != "bad" or "content" not in j["value"]:
                    bad.append((code, j))
        for inner in (f"Path({LIT}).read_text()", f"Path({LIT}).read_bytes()", f"pd.read_csv({LIT})",
                      f"np.loadtxt({LIT})"):
            for code in (f"open({inner})", f"pd.read_csv({inner})", f"q = {inner}\nopen(q)"):
                j = outer("py", code)
                if not j or j["kind"] != "bad" or "content" not in j["value"]:
                    bad.append((code, j))
        self.assertEqual(bad, [])

    def test_r_read_content_as_a_path(self):                                              # rc17-fail
        bad = []
        for name, (pos, _kw) in PL.R_READ_CALLS.items():
            if name in R_CONNECTIONS:
                continue
            inner = f"{name}({', '.join(['NULL'] * pos + [LIT])})"
            for code in (f"readLines({inner})", f"q <- {inner}\nread.csv(q)"):
                j = outer("r", code)
                if not j or j["kind"] != "bad" or "content" not in j["value"]:
                    bad.append((code, j))
        self.assertEqual(bad, [])

    def test_handles_and_pass_throughs_are_allowed(self):
        bad = []
        for code in (f"pd.read_csv(open({LIT}))", f"pd.read_csv(gzip.open({LIT}))", f"pd.read_csv(Path({LIT}))",
                     f"pd.read_csv(Path({LIT}).open())", f"with open({LIT}) as fh:\n    pd.read_csv(fh)",
                     f"fh = open({LIT})\npd.read_csv(fh)", f"open(str(Path({LIT})))", "pd.read_csv(io.StringIO('a,b'))",
                     f"from pathlib import PurePath\nopen(PurePath({LIT}))"):
            r = kinds("py", code)
            if not r or any(x["kind"] == "bad" for x in r):
                bad.append((code, r))
        for code in (f"read.csv(file({LIT}))", f"readLines(gzfile({LIT}))", f"con <- file({LIT})\nreadLines(con)",
                     "readLines(fs::path('shared', 'limits.txt'))", "readLines(textConnection('a'))"):
            r = kinds("r", code)
            if not r or any(x["kind"] == "bad" for x in r):
                bad.append((code, r))
        self.assertEqual(bad, [])


class Aliases(unittest.TestCase):
    def test_aliased_receivers_and_wrappers_with_a_name_are_refused(self):                # rc17-fail
        bad = []
        for code in ("from pathlib import Path as P\np = P(os.path.join('shared', NAME + '.txt'))\np.open()",
                     "from pathlib import Path as P\nP('shared', NAME).read_text()",
                     "import pathlib as pl\npl.Path('shared', NAME).read_text()",
                     "import pathlib as pl\nwith pl.Path('shared', NAME).open() as fh:\n    fh.read()",
                     "from pathlib import PurePath as PP\nopen(PP('shared', NAME))"):
            r = kinds("py", code)
            if not any(x["kind"] == "bad" for x in r):
                bad.append((code, r))
        self.assertEqual(bad, [])

    def test_aliased_receivers_with_literals_resolve(self):                               # rc17-fail
        bad = []
        for code in (f"from pathlib import Path as P\nP({LIT}).open()", f"import pathlib as pl\npl.Path({LIT}).read_text()",
                     f"from pathlib import PurePath as PP\nopen(PP({LIT}))"):
            r = kinds("py", code)
            if not r or any(x["kind"] == "bad" for x in r) or "path" not in {x["kind"] for x in r}:
                bad.append((code, r))
        self.assertEqual(bad, [])


PY_REBIND = ["p += ''", "p[0] = 'x'", "p.x = 1", "(p := 'shared/b.txt')", "for p in []:\n    pass",
             "with open('shared/b.txt') as p:\n    pass", "p.append('x')", "del p", "global p", "p, q = 'a', 'b'"]
R_REBIND = ["p[1] <- 'shared/b.txt'", "p[[1]] <- 'shared/b.txt'", "p$a <- 'x'", "p@a <- 'x'", "names(p) <- 'x'",
            "substr(p, 1, 1) <- 'x'", "attr(p, 'a') <- 1", "levels(p)[1] <- 'x'", "assign('p', 'shared/b.txt')",
            "p <<- 'shared/b.txt'", "'shared/b.txt' -> p", "p[1] = 'shared/b.txt'", "p[[1]] <<- 'x'"]


class Bindings(unittest.TestCase):
    def test_python_every_indirect_binding_is_a_second_binding(self):                     # rc17-fail
        bad = []
        for form in PY_REBIND:
            j = outer("py", f"p = 'shared/a.txt'\n{form}\nopen(p)")
            if not j or j["kind"] != "bad":
                bad.append((form, j))
        self.assertEqual(bad, [])

    def test_r_every_replacement_assignment_is_a_second_binding(self):                    # rc17-fail
        bad = []
        for form in R_REBIND:
            j = outer("r", f"p <- 'shared/a.txt'\n{form}\nreadLines(p)")
            if not j or j["kind"] != "bad":
                bad.append((form, j))
        self.assertEqual(bad, [])

    def test_once_bound_controls_resolve(self):
        self.assertEqual(outer("py", "p = 'shared/a.txt'\nopen(p)")["kind"], "path")
        self.assertEqual(outer("r", "p <- 'shared/a.txt'\nreadLines(p)")["kind"], "path")
        self.assertEqual(outer("r", "p <- 'shared/a.txt'\nq <- p[1]\nreadLines(p)")["kind"], "path")


UNT_R = "T <- 0\nif (Sys.getenv('NEVER_ON_FIXTURES') != '') {\n  %s\n}\n"


class Gate(_Typed):
    def test_content_as_a_path_at_the_gate(self):                                         # rc17-fail
        F.wt(self.r, "cfg/current.txt", "shared/rates.txt\n")
        F.wt(self.r, "shared/rates.txt", "1\n")
        F.wt(self.r, RP, UNT_R % "T <- nrow(read.csv(readLines('cfg/current.txt')))" + R_IO)
        out = self.typed(RP, reads=["cfg/current.txt"]) or ""
        self.assertIn("the content another read call returns", out)

    def test_replacement_assignment_at_the_gate(self):                                    # rc17-fail
        F.wt(self.r, "cfg/base.txt", "1\n")
        F.wt(self.r, RP, "T <- 0\np <- 'cfg/base.txt'\nif (Sys.getenv('NEVER_ON_FIXTURES') != '') p[[1]] <- 'x'\n"
                         "T <- as.numeric(readLines(p))\n" + R_IO)
        out = self.typed(RP, reads=["cfg/base.txt"]) or ""
        self.assertIn("p is bound 2 times", out)

    def test_aliased_receiver_at_the_gate(self):                                          # rc17-fail
        F.wt(self.r, PY, "import os\nfrom pathlib import Path as P\nT = 0\nname = os.environ.get('REGION', 'x')\n"
                         "if os.environ.get('NEVER_ON_FIXTURES'):\n    T = len(P('shared', name).open().read())\n" + PY_IO)
        out = self.typed(PY) or ""
        self.assertIn("reads a file through a path the gate does not allow", out)


if __name__ == "__main__":
    unittest.main()
