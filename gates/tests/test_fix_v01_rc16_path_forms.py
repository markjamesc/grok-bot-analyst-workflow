"""rc16 (review recheck v15, M6 N3-N6): sweeps of write destinations, unresolved path building, undeclared files and
R parse failures.

NESTED_*: a literal read nested anywhere inside a write destination, on a branch the fixtures never take. rc14 refused
every one of these (the literal was a read); rc15 exempted them with the destination; rc16 refuses them again. WRITES:
plain writes stay writes (control). UNRESOLVED_*: a path-building call or path-like string building the scanner cannot
resolve (variables, named arguments, collapse, unknown functions, Path(__file__)) is refused on any branch with the
literal-path repair; RESOLVED_* (literal parts, the run's GATE_ paths) are not. FILES: a non-code file of any extension
read without being declared is refused; declared, it passes, unless it holds rows. R_BAD: R text the strict parser
cannot read is refused; R_GOOD parses. Synthetic files in temporary folders. Tests marked rc15-fail fail on rc15
(9d5c851) and pass on rc16."""
from __future__ import annotations

import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import path_literals as _PL
from gates.path_literals import literal_paths

# rc15 has no unresolved_paths (it finds nothing there), so this file also runs on rc15 with only rc15-fail tests failing.
# rc17 (review recheck v16, M6 F5): unresolved_paths is removed; the forms are judged where they are a read call's path
# (read_args), and string building that reaches no read call is not judged
_read_args = R22.read_args


def unresolved_paths(filename, text_):
    """rc17 stand-in: the read-path refusals read_args gives (the rc16 function where read_args does not exist)."""
    if _read_args is None:
        return getattr(_PL, "unresolved_paths", lambda f, t: [])(filename, text_)
    r = _read_args(filename, text_)
    return None if r is None else [x["show"] for x in r if x["kind"] == "bad"]
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_rc11_m6_traced import PY, PY_IO, R_IO, RP
from gates.tests.test_fix_v01_rc13_m6_types_literals import _Typed

NESTED_PY = {
    "read_text inside open w": "open(Path('shared/x.txt').read_text().strip(), 'w').write('x')",
    "open read inside open w": "open(open('shared/x.txt').read().strip(), 'w').write('x')",
    "csv.writer on a read handle": "csv.writer(open('shared/x.txt')).writerow([1])",
    "to_csv on a read handle": "import pandas as pd; pd.DataFrame({'a': [1]}).to_csv(open('shared/x.txt'))",
    "json.load inside write_text target": "Path(json.load(open('shared/x.txt'))['p']).write_text('x')",
    "read inside join inside open w": "open(os.path.join('logs', open('shared/x.txt').read().strip()), 'w')",
}
NESTED_R = {
    "readLines in con": "writeLines('x', con = readLines('shared/x.txt'))",
    "readLines in file.path in con": "writeLines('x', con = file.path('logs', readLines('shared/x.txt')))",
    "read.csv inside write.csv file": "write.csv(data.frame(a = 1), file = readLines('shared/x.txt'))",
    "readRDS inside cat file": "cat('x', file = readRDS('shared/x.txt'))",
    "file() read inside writeLines": "writeLines('x', file('shared/x.txt'))",
}
UNRESOLVED_PY = {
    "join with a variable": "X = open(os.path.join(BASE, 'limits.txt')).read()",
    "Path with a variable": "X = Path(BASE, 'limits.txt').read_text()",
    "slash with a variable": "X = (Path('shared') / NAME).read_text()",
    "joinpath with a variable": "X = Path('shared').joinpath(NAME).read_text()",
    "Path(__file__)": "X = (Path(__file__).parent / 'limits.txt').read_text()",
    "dirname(__file__)": "X = open(os.path.join(os.path.dirname(__file__), 'limits.txt')).read()",
    "f-string": "X = open(f'shared/{NAME}').read()",
    "percent": "X = open('shared/%s' % NAME).read()",
    "format": "X = open('shared/{}'.format(NAME)).read()",
    "plus": "X = open('shared/' + NAME).read()",
    "unknown function in join": "X = open(os.path.join('shared', pick())).read()",
    "join keyword": "X = open(os.path.join('shared', *PARTS)).read()",
}
UNRESOLVED_R = {
    "file.path named part": "X <- readLines(file.path('shared', leaf = 'limits.txt'))",
    "file.path variable": "X <- readLines(file.path(base, 'limits.txt'))",
    "paste0 collapse": "X <- readLines(paste0('shared/', 'limits.txt', collapse = ''))",
    "paste0 variable": "X <- readLines(paste0('shared/', name))",
    "paste sep variable": "X <- readLines(paste('shared', 'limits.txt', sep = s))",
    "sprintf": "X <- readLines(sprintf('shared/%s', name))",
    "glue": "X <- readLines(glue::glue('shared/{name}'))",
    "here variable": "X <- readLines(here::here('shared', name))",
    "normalizePath variable": "X <- readLines(normalizePath(p))",
    "unknown function in file.path": "X <- readLines(file.path('shared', pick()))",
}
# rc17 (review recheck v16, M6 F2): a GATE_ROOT join is no longer a resolved path (only the exact GATE_TABLE_<name> /
# GATE_OUTPUT value is); those two entries moved to the rc17 refusal sweeps
RESOLVED_PY = {
    "literal join": "os.path.join('shared', 'limits.txt')",
    "message f-string": "f'{n} rows / {m} total'",
    "message plus": "'Total: ' + str(n)",
}
RESOLVED_R = {
    "literal file.path": "file.path('shared', 'limits.txt')",
    "fsep": "file.path('shared', 'limits.txt', fsep = '/')",
    "message paste0": "paste0('Total: ', n)",
    "message sprintf": "sprintf('%d rows', n)",
}
R_BAD = {
    "unclosed paren": "x <- (\n",
    "unclosed call": "f(a, b\n",
    "unclosed brace": "if (a) {\n  b\n",
    "unclosed bracket": "x[1\n",
    "stray paren": "x <- 1)\n",
    "stray brace": "}\n",
    "mismatched": "f(a]\n",
    "unterminated string": "x <- 'abc\n",
    "unterminated double string": 'x <- "abc\n',
    "unterminated backtick": "`abc <- 1\n",
}
R_GOOD = {
    "if else and index": "if (a) { b } else { c[[1]] }\n",
    "hash inside a string": 'f <- function(x) x %>% g("#")\n',
    "backtick name and raw string": '`my var` <- r"(a(b)c)"\n',
    "multi-line string": "x <- 'a\nb'\n",
    "comment with a quote": "x <- 1 # it's fine\n",
    "lambda and pipe": "y <- lapply(1:3, \\(i) i * 2) |> unlist()\n",
}


class _Base(_Typed):
    def py(self, line, files=(), reads=None, taken=False):
        for f, c in files:
            F.wt(self.r, f, c)
        head = "import os, json, csv\nfrom pathlib import Path\nT = 0\n"
        body = head + (line + "\n" if taken else "if os.environ.get('NEVER_ON_FIXTURES'):\n    " + line + "\n")
        F.wt(self.r, PY, body + PY_IO)
        return self.typed(PY, reads=reads) or ""

    def r_(self, line, files=(), reads=None):
        for f, c in files:
            F.wt(self.r, f, c)
        F.wt(self.r, RP, "T <- 0\nif (Sys.getenv('NEVER_ON_FIXTURES') != '') {\n  " + line + "\n}\n" + R_IO)
        return self.typed(RP, reads=reads) or ""


X = [("shared/x.txt", "logs/out.txt\n")]


class NestedReadsInWrites(_Base):
    def test_every_python_nested_read_is_refused(self):                                   # rc15-fail
        # each is refused (naming the file, or as an unresolved path when the destination is built from the read), and
        # the literal is a read, never a write
        bad = {}
        for n, l in NESTED_PY.items():
            p, lp = self.py(l, X), literal_paths("a.py", "import os, json, csv\nfrom pathlib import Path\n" + l + "\n")
            if not p or ("shared/x.txt", "read") not in lp or ("shared/x.txt", "write") in lp or not (
                    "names shared/x.txt" in p or "cannot resolve" in p):
                bad[n] = (p, lp)
        self.assertEqual(bad, {})

    def test_every_r_nested_read_is_refused(self):                                        # rc15-fail
        bad = {}
        for n, l in NESTED_R.items():
            p, lp = self.r_(l, X), literal_paths("a.R", l + "\n")
            if not p or ("shared/x.txt", "read") not in lp or ("shared/x.txt", "write") in lp or not (
                    "names shared/x.txt" in p or "cannot resolve" in p):
                bad[n] = (p, lp)
        self.assertEqual(bad, {})

    def test_plain_writes_stay_writes(self):
        for f in ("open(os.path.join('logs', 'run.txt'), 'w')", "Path('logs/run.txt')", "open('logs/run.txt', mode='a')"):
            self.assertIn(("logs/run.txt", "write"), literal_paths("a.py", f"{f}.write('x')\n"
                                                                  if f.startswith("open") else f"{f}.write_text('x')\n"))
        self.assertIn(("logs/run.txt", "write"), literal_paths("a.R", "writeLines('x', con = file.path('logs', 'run.txt'))\n"))


class UnresolvedPaths(_Base):
    def test_unresolved_python_forms_are_found(self):                                     # rc15-fail
        miss = {n: l for n, l in UNRESOLVED_PY.items() if not unresolved_paths("a.py", l + "\n")}
        self.assertEqual(miss, {})

    def test_unresolved_r_forms_are_found(self):                                          # rc15-fail
        miss = {n: l for n, l in UNRESOLVED_R.items() if not unresolved_paths("a.R", l + "\n")}
        self.assertEqual(miss, {})

    def test_resolved_forms_and_messages_are_not(self):
        self.assertEqual({n: unresolved_paths("a.py", "import os\nfrom pathlib import Path\nX = " + l + "\n")
                          for n, l in RESOLVED_PY.items() if unresolved_paths("a.py", "X = " + l + "\n")}, {})
        self.assertEqual({n: l for n, l in RESOLVED_R.items() if unresolved_paths("a.R", "X <- " + l + "\n")}, {})

    def test_gate_refuses_unresolved_paths_on_any_branch(self):                           # rc15-fail
        # rc17 (review recheck v16, M6 F2): refused as a read path the gate does not allow (read-call allow-list)
        p = self.py(UNRESOLVED_PY["join with a variable"].replace("BASE", "os.environ.get('HOME', '')"))
        self.assertIn("reads a file through a path the gate does not allow", p)
        self.assertIn("GATE_TABLE_<name>", p)
        p = self.r_(UNRESOLVED_R["sprintf"].replace("name", "'limits.txt'"))
        # rc22: flagged (unresolved-read-path, listed), not refused; the message still names the read
        self.assertIn("reads a file through a path the gate does not allow", p)
        self.assertIn("(readLines(sprintf('shared/%s', 'limits.txt'))", p)


class UndeclaredFiles(_Base):
    EXT = ("lookup.hdf", "lookup", "lookup.bin", "lookup.cfg", "lookup.lookup", ".limits")

    def test_any_extension_read_undeclared_is_refused(self):                              # rc15-fail
        bad = {}
        for name in self.EXT:
            f = f"analysis/checks/{name}"
            p = self.py(f"T = float(open('{f}').read().split()[1])", [(f, "t\n0\n")], taken=True)
            if "without declaring them" not in p and "directly" not in p:
                bad[name] = p
        self.assertEqual(bad, {})

    def test_declared_settings_files_pass(self):
        for name in ("lookup.hdf", "lookup"):
            f = f"analysis/checks/{name}"
            self.assertEqual(self.py(f"T = float(open('{f}').read().split()[1])", [(f, "t\n0\n")], reads=[f],
                                     taken=True), "", name)

    def test_declared_file_of_rows_is_refused(self):
        f = "analysis/checks/lookup.tsv"
        p = self.py(f"T = float(open('{f}').read().split()[1])", [(f, "t\n0\n")], reads=[f], taken=True)
        self.assertIn("directly", p)


class StrictRParser(_Base):
    def test_every_bad_r_text_is_unparseable(self):                                       # rc15-fail
        self.assertEqual({n: s for n, s in R_BAD.items() if literal_paths("a.R", s) is not None}, {})

    def test_good_r_text_parses(self):
        self.assertEqual({n: s for n, s in R_GOOD.items() if literal_paths("a.R", s) is None}, {})

    def test_gate_refuses_an_unparseable_helper(self):                                    # rc15-fail
        for name, s in (("brace", "if (a) {\n"), ("string", "x <- 'abc\n"), ("stray", "x <- 1)\n")):
            p = self.r_("source('analysis/checks/helper.R')", [("analysis/checks/helper.R", s)])
            self.assertIn("analysis/checks/helper.R cannot be parsed", p, name)


if __name__ == "__main__":
    unittest.main()
