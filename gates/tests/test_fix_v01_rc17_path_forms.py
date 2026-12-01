"""rc17 (review recheck v16, M6 F2-F5): the read-call allow-list as sweeps.

PY_ALLOWED / R_ALLOWED: read paths the allow-list accepts (the exact GATE_TABLE_<name> / GATE_OUTPUT value, a literal
path, a name assigned once to a literal path part, a handle opened by another read call). PY_REFUSED / R_REFUSED: read
paths it refuses (other GATE_ variables, GATE_ROOT joins, defaults, unset =, start =, parameters, loop variables, names
assigned twice, unknown functions, f-strings and joins on unknown names). READ_LIST: every call on the gate's read
lists, given a GATE_ROOT join as its path, is refused (a generated sweep over the lists). MESSAGES: 34 ordinary
messages with slashes and percent signs (Python and R) reach no read call and are not judged (F5): read_args finds
nothing to refuse and the gate passes producers that print them. UNDECLARED: a non-code file of any extension in the
producer's folder, read on an untaken branch and not declared, is refused (F3: hashed is not declared). R_PARSE_BAD:
balanced R text R's own parser rejects (F4); R_PARSE_GOOD parses. Synthetic files in temporary folders. Tests marked
rc16-fail fail on rc16 (9e00d9c) and pass on rc17."""
from __future__ import annotations

import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import path_literals as PL
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_rc11_m6_traced import PY, PY_IO, R_IO, RP
from gates.tests.test_fix_v01_rc13_m6_types_literals import _Typed

read_args = R22.read_args
r_parse_problem = getattr(PL, "r_parse_problem", None)
PYH = "import os, io, json, csv, runpy\nimport pandas as pd\nimport numpy as np\nfrom pathlib import Path\n"

PY_ALLOWED = {
    "gate table subscript": ("open(os.environ['GATE_TABLE_orders'])", "gate"),
    "gate table get": ("open(os.environ.get('GATE_TABLE_orders'))", "gate"),
    "gate table getenv": ("pd.read_csv(os.getenv('GATE_TABLE_orders'))", "gate"),
    "gate output read back": ("open(os.environ['GATE_OUTPUT'])", "gate"),
    "Path around gate": ("Path(os.environ['GATE_TABLE_orders']).read_text()", "gate"),
    "variable from gate": ("p = os.environ['GATE_TABLE_orders']\nopen(p)", "gate"),
    "literal": ("open('shared/limits.txt')", "path"),
    "literal join": ("open(os.path.join('shared', 'limits.txt'))", "path"),
    "Path slash literal": ("(Path('shared') / 'limits.txt').read_text()", "path"),
    "once-bound part": ("BASE = 'shared'\nopen(os.path.join(BASE, 'limits.txt'))", "path"),
    "once-bound path": ("P = 'shared/limits.txt'\njson.load(open(P))", "path"),
    "numpy literal": ("np.loadtxt('shared/limits.txt')", "path"),
    "runpy literal": ("runpy.run_path('analysis/checks/helper.py')", "path"),
    "handle from with": ("with open('shared/limits.txt') as fh:\n    pd.read_csv(fh)", "path"),
    "string buffer": ("pd.read_csv(io.StringIO('a,b'))", "skip"),
    "Path variable open": ("p = Path('shared/limits.txt')\nwith p.open() as fh:\n    fh.read()", "path"),
}
PY_REFUSED = {
    "gate root": "open(os.environ['GATE_ROOT'])",
    "gate root join": "open(os.path.join(os.environ['GATE_ROOT'], 'shared', 'limits.txt'))",
    "gate root variable join": "R = os.environ['GATE_ROOT']\nopen(os.path.join(R, 'limits.txt'))",
    "gate tables map": "open(os.environ['GATE_TABLES'])",
    "gate table with default": "open(os.environ.get('GATE_TABLE_orders', 'fixtures/x.csv'))",
    "getenv with default": "open(os.getenv('GATE_TABLE_orders', 'fixtures/x.csv'))",
    "unsupplied gate name": "open(os.path.join(os.environ.get('GATE_DATA', 'shared'), 'limits.txt'))",
    "other env var": "open(os.environ['HOME'])",
    "parameter": "def f(path):\n    return open(path).read()",
    "loop variable": "for q in ['a', 'b']:\n    open(q)",
    "assigned twice": "P = 'shared/a.txt'\nP = 'shared/b.txt'\nopen(P)",
    "argv": "import sys\nopen(sys.argv[1])",
    "Path(__file__)": "(Path(__file__).parent / 'limits.txt').read_text()",
    "f-string with a name": "open(f'shared/{NAME}')",
    "percent with a name": "open('shared/%s' % NAME)",
    "format with a name": "open('shared/{}'.format(NAME))",
    "plus with a name": "open('shared/' + NAME)",
    "unknown function": "open(os.path.join('shared', pick()))",
    "starred parts": "open(os.path.join('shared', *PARTS))",
    "abspath of a name": "open(os.path.abspath(NAME))",
    "pandas unknown name": "pd.read_csv(SRC)",
    "Path read_text unknown name": "Path(SRC).read_text()",
    "runpy computed": "runpy.run_path(os.path.join(D, 'h.py'))",
    "imported alias read_csv": "from pandas import read_csv as rc\nrc(SRC)",
    "module alias": "import pandas as pandas_lib\npandas_lib.read_csv(SRC)",
    "io.open alias": "from io import open as o\no(SRC)",
    "shutil copy alias": "from shutil import copy\ncopy(SRC, 'x')",
}
R_ALLOWED = {
    "gate table": ("read.csv(Sys.getenv('GATE_TABLE_orders'))", "gate"),
    "gate output read back": ("readLines(Sys.getenv('GATE_OUTPUT'))", "gate"),
    "variable from gate": ("p <- Sys.getenv('GATE_TABLE_orders')\nread.csv(p)", "gate"),
    "normalizePath around gate": ("read.csv(normalizePath(Sys.getenv('GATE_TABLE_orders')))", "gate"),
    "literal": ("readLines('shared/limits.txt')", "path"),
    "file.path literal": ("readLines(file.path('shared', 'limits.txt'))", "path"),
    "once-bound part": ("d <- 'shared'\nreadLines(file.path(d, 'limits.txt'))", "path"),
    "readr literal": ("readr::read_csv('fixtures/orders.csv')", "path"),
    "source literal": ("source('analysis/checks/helper.R')", "path"),
    "fromJSON text": ("jsonlite::fromJSON('{\"a\": 1}')", None),
    "fromJSON table map": ("jsonlite::fromJSON(Sys.getenv('GATE_TABLES'))", None),
    "text connection": ("readLines(textConnection('a'))", "skip"),
}
R_REFUSED = {
    "gate root": "readLines(Sys.getenv('GATE_ROOT'))",
    "gate root join": "readLines(file.path(Sys.getenv('GATE_ROOT'), 'shared', 'limits.txt'))",
    "gate root variable join": "b <- Sys.getenv('GATE_ROOT')\nreadLines(file.path(b, 'limits.txt'))",
    "unset default": "read.csv(Sys.getenv('GATE_TABLE_orders', unset = 'fixtures/x.csv'))",
    "path_abs start": "b <- 'shared'\nreadLines(fs::path_abs('limits.txt', start = b))",
    "parameter": "f <- function(p) readLines(p)",
    "loop variable": "for (q in c('a', 'b')) readLines(q)",
    "assigned twice": "p <- 'shared/a.txt'\np <- 'shared/b.txt'\nreadLines(p)",
    "commandArgs": "readLines(commandArgs(TRUE)[1])",
    "file.path named part": "readLines(file.path('shared', leaf = 'limits.txt'))",
    "paste0 collapse": "readLines(paste0('shared/', 'limits.txt', collapse = ''))",
    "sprintf with a name": "readLines(sprintf('shared/%s', name))",
    "glue with a name": "readLines(glue::glue('shared/{name}'))",
    "here with a name": "readLines(here::here('shared', name))",
    "table map element": "tabs <- jsonlite::fromJSON(Sys.getenv('GATE_TABLES'))\nread.csv(tabs$orders)",
    "source computed": "source(file.path(dir, 'helper.R'))",
    "unknown function": "readRDS(file.path('shared', pick()))",
}
MESSAGES_PY = [
    "print(f'{n} rows/sec')", "print(f'{n}/{m} rows kept')", "print('%d%% done' % n)", "print('rate: %.2f/s' % n)",
    "print('{}/{} files'.format(n, m))", "print('a/b test ' + str(n))", "print(f'{n} km/h')", "print(f'{n:.1%} of rows')",
    "log = 'step 1/3: ' + str(n)", "msg = 'see docs/gates.md for %s' % n", "print(f'{n} items @ {m}/unit')",
    "x = 'N/A' if n else '50%'", "print('progress: %s/%s' % (n, m))", "print(f'ratio {n}/{m} = {n / m:.0%}')",
    "label = '%s / %s' % (n, m)", "print('/'.join(['a', 'b']))", "print(f'{n}%')",
]
MESSAGES_R = [
    "message(sprintf('%.1f kg/day', n))", "message(sprintf('%d/%d rows', n, m))", "message(paste0(n, ' rows/sec'))",
    "message(sprintf('%d%% done', n))", "message(paste(n, 'of', m, 'files (a/b)'))", "cat(sprintf('rate: %.2f/s\\n', n))",
    "lab <- paste0('step ', n, '/3')", "message(sprintf('see docs/gates.md for %s', n))", "message(paste0(n, '%'))",
    "x <- sprintf('%s / %s', n, m)", "message(glue::glue('{n}/{m} kept'))", "message(sprintf('%.0f%% of rows', n * 100))",
    "message(paste('N/A', n))", "y <- paste0('a/', 'b')", "message(sprintf('%d km/h', n))", "message(format(n, nsmall = 2))",
    "message(paste(c('x', 'y'), collapse = '/'))",
]
R_PARSE_BAD = {"assign nothing": "x <-\n", "dangling plus": "y <- 1 +\n", "two values": "x <- 1 2\n",
               "else alone": "else 1\n", "bad formal": "f <- function(x x) 1\n", "dangling dollar": "a$\n",
               "if without body": "if (TRUE)\n", "double operator": "x <- 1 * * 2\n"}
R_PARSE_GOOD = {"assign": "x <- 1\n", "function": "f <- function(x) {\n  x + 1\n}\n", "if else": "if (a) { b } else { c }\n",
                "pipe lambda": "y <- lapply(1:3, \\(i) i * 2) |> unlist()\n", "raw string": "z <- r\"(a/b%c)\"\n",
                "formula": "m <- y ~ x + z\n"}


def _kinds(lang, code):
    r = read_args("a.py" if lang == "py" else "a.R", (PYH if lang == "py" else "") + code + "\n")
    return r


class AllowListStatic(unittest.TestCase):
    def test_python_allowed_forms(self):                                                  # rc16-fail
        self.assertIsNotNone(read_args)
        bad = {}
        for n, (code, kind) in PY_ALLOWED.items():
            r = _kinds("py", code)
            if r is None or not r or any(x["kind"] == "bad" for x in r) or kind not in {x["kind"] for x in r}:
                bad[n] = r
        self.assertEqual(bad, {})

    def test_python_refused_forms(self):                                                  # rc16-fail
        self.assertIsNotNone(read_args)
        bad = {n: _kinds("py", c) for n, c in PY_REFUSED.items()
               if not any(x["kind"] == "bad" for x in (_kinds("py", c) or []))}
        self.assertEqual(bad, {})

    def test_r_allowed_forms(self):                                                       # rc16-fail
        self.assertIsNotNone(read_args)
        bad = {}
        for n, (code, kind) in R_ALLOWED.items():
            r = _kinds("r", code)
            if r is None or any(x["kind"] == "bad" for x in r) or (kind and kind not in {x["kind"] for x in r}) \
                    or (kind is None and r):
                bad[n] = r
        self.assertEqual(bad, {})

    def test_r_refused_forms(self):                                                       # rc16-fail
        self.assertIsNotNone(read_args)
        bad = {n: _kinds("r", c) for n, c in R_REFUSED.items()
               if not any(x["kind"] == "bad" for x in (_kinds("r", c) or []))}
        self.assertEqual(bad, {})

    def test_every_listed_read_call_judges_its_path(self):                                # rc16-fail
        self.assertIsNotNone(read_args)
        bad = []
        for name, (pos, kws) in PL.PY_READ_CALLS.items():
            args = ", ".join(["None"] * pos + ["os.path.join(os.environ['GATE_ROOT'], 'x')"])
            r = read_args("a.py", f"import os\n{name}({args})\n") or []
            if not any(x["kind"] == "bad" for x in r):
                bad.append(name)
        for mod in ("pd", "pl"):
            r = read_args("a.py", f"import os\n{mod}.read_csv(os.path.join(os.environ['GATE_ROOT'], 'x'))\n") or []
            if not any(x["kind"] == "bad" for x in r):
                bad.append(mod + ".read_csv")
        for name, (pos, kws) in PL.R_READ_CALLS.items():
            args = ", ".join(["NULL"] * pos + ["file.path(Sys.getenv('GATE_ROOT'), 'x')"])
            r = read_args("a.R", f"{name}({args})\n") or []
            if not any(x["kind"] == "bad" for x in r):
                bad.append(name)
        self.assertEqual(bad, [])

    def test_messages_reach_no_read_call(self):                                           # rc16-fail (rc16 refused them)
        self.assertGreaterEqual(len(MESSAGES_PY) + len(MESSAGES_R), 30)
        bad = [m for m in MESSAGES_PY if read_args("a.py", "n = m = 1\n" + m + "\n") != []]
        bad += [m for m in MESSAGES_R if read_args("a.R", "n <- m <- 1\n" + m + "\n") != []]
        self.assertEqual(bad, [])


class R_Parser(unittest.TestCase):
    def test_r_parser_rejects_balanced_invalid_r(self):                                   # rc16-fail
        self.assertIsNotNone(r_parse_problem)
        self.assertEqual({n: c for n, c in R_PARSE_BAD.items() if not r_parse_problem("a.R", c)}, {})

    def test_r_parser_accepts_valid_r(self):
        if r_parse_problem is None:
            return
        self.assertEqual({n: r_parse_problem("a.R", c) for n, c in R_PARSE_GOOD.items() if r_parse_problem("a.R", c)}, {})

    def test_rmd_chunks_are_parsed(self):                                                 # rc16-fail
        self.assertIsNotNone(r_parse_problem)
        self.assertTrue(r_parse_problem("a.Rmd", "text\n```{r}\nx <-\n```\n"))
        self.assertIsNone(r_parse_problem("a.Rmd", "text with x <- in prose\n```{r}\nx <- 1\n```\n"))


UNT_PY = "import os, json\nfrom pathlib import Path\nT = 0\nif os.environ.get('NEVER_ON_FIXTURES'):\n    %s\n"
UNT_R = "T <- 0\nif (Sys.getenv('NEVER_ON_FIXTURES') != '') {\n  %s\n}\n"


class Gate(_Typed):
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

    def test_messages_pass_the_gate(self):                                                # rc16-fail (rc16 refused them)
        body = "n = m = 1\nT = 0\n" + "".join(f"{m}\n" for m in MESSAGES_PY)
        self.assertEqual(self.py(body), "")
        body = "n <- 1\nm <- 1\nT <- 0\n" + "".join(f"{m}\n" for m in MESSAGES_R if "glue" not in m)
        self.assertEqual(self.r_(body), "")

    def test_refused_python_forms_at_the_gate(self):                                      # rc16-fail
        bad = {}
        for n in ("gate root join", "unsupplied gate name", "gate table with default", "assigned twice"):
            line = PY_REFUSED[n].replace("\n", "\n    ")
            p = self.py(UNT_PY % line, [("shared/limits.txt", "1\n"), ("shared/a.txt", "1\n"), ("shared/b.txt", "1\n")],
                        reads=["shared"])
            if "reads a file through a path the gate does not allow" not in p:
                bad[n] = p
        self.assertEqual(bad, {})

    def test_refused_r_forms_at_the_gate(self):                                           # rc16-fail
        bad = {}
        for n in ("gate root join", "unset default", "path_abs start"):
            p = self.r_(UNT_R % R_REFUSED[n].replace("\n", "\n  "), [("shared/limits.txt", "1\n")], reads=["shared"])
            if "reads a file through a path the gate does not allow" not in p:
                bad[n] = p
        self.assertEqual(bad, {})

    def test_undeclared_files_beside_the_producer_are_refused(self):                      # rc16-fail
        bad = {}
        for name in ("lookup.hdf", "lookup", "lookup.bin", "limits.txt", "settings.json", ".limits"):
            f = f"analysis/checks/{name}"
            p = self.py(UNT_PY % f"T = len(open('{f}').read())", [(f, "1\n")])
            if f"names {f}, which is not declared" not in p:
                bad[name] = p
        self.assertEqual(bad, {})

    def test_gate_table_name_must_be_a_run_table(self):                                  # rc16-fail
        p = self.py(UNT_PY % "T = len(open(os.environ['GATE_TABLE_lookup']).read())")
        self.assertIn("no fixture run has a table named 'lookup'", p)
        p = self.r_(UNT_R % "T <- nrow(read.csv(Sys.getenv('GATE_TABLE_lookup')))")
        self.assertIn("no fixture run has a table named 'lookup'", p)

    def test_declared_files_beside_the_producer_pass(self):
        f = "analysis/checks/limits.txt"
        self.assertEqual(self.py(UNT_PY % f"T = len(open('{f}').read())", [(f, "1\n")], reads=[f]), "")

    def test_literal_naming_no_project_file_is_refused(self):                             # rc16-fail
        p = self.py(UNT_PY % "T = len(open('shared/missing.txt').read())")
        self.assertIn("which is not a file of the project", p)

    def test_r_helper_r_cannot_parse_is_refused(self):                                    # rc16-fail
        bad = {}
        for n in ("assign nothing", "two values", "bad formal"):
            p = self.r_(UNT_R % "source('analysis/checks/helper.R')", [("analysis/checks/helper.R", R_PARSE_BAD[n])])
            if "cannot be parsed by R" not in p:
                bad[n] = p
        self.assertEqual(bad, {})


if __name__ == "__main__":
    unittest.main()
