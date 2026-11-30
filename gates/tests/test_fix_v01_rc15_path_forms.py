"""rc15 (review recheck v14, M6 A4-A7): sweeps of literal path formatting, write-only forms and table formats.

FORMS: each Python and R way of writing a literal path (trailing comma, keyword arguments, line breaks, nested joins,
pathlib /, joinpath, f-string, concatenation, paste/paste0, fsep, raw strings, normalizePath) on a branch the fixtures
never take must be refused by the literal-path scan, and pass once declared in producer.reads (control).
WRITES: a path the producer only writes (taken branch) is not a read and passes; the same path also named in a read on a
branch the fixtures never take is refused (the wrong-result twin).
TABLES: a table read directly in any format other than a run table (fixtures/*.csv declared with typed columns) is
refused with the convert-to-fixtures-CSV repair; a configuration file must be declared before it is read.
Synthetic files in temporary folders. Tests marked rc14-fail fail on rc14 (dce140f) and pass on rc15."""
from __future__ import annotations

import gzip
import os
import unittest

from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_rc11_m6_traced import PY, PY_IO, R_IO, RP
from gates.tests.test_fix_v01_rc13_m6_types_literals import _Typed

DATA = "shared/limits.txt"
PY_FORMS = {
    "trailing comma": "X = open(os.path.join('shared', 'limits.txt',)).read()",
    "keyword argument": "X = open(file=os.path.join('shared', 'limits.txt')).read()",
    "line breaks": "X = open(os.path.join(\n        'shared',\n        'limits.txt'\n    )).read()",
    "nested joins": "X = open(os.path.join(os.path.join('shared'), 'limits.txt')).read()",
    "pathlib slash": "import pathlib; X = (pathlib.Path('shared') / 'limits.txt').read_text()",
    "pathlib slash chain": "import pathlib; X = (pathlib.Path('.') / 'shared' / 'limits.txt').read_text()",
    "pathlib joinpath": "import pathlib; X = pathlib.Path('shared').joinpath('limits.txt').read_text()",
    "pathlib parts": "import pathlib; X = pathlib.Path('shared', 'limits.txt').read_text()",
    "f-string": "X = open(f'shared/limits.txt').read()",
    "concatenation": "X = open('shared/' + 'limits.txt').read()",
    "from os import path": "from os import path; X = open(path.join('shared', 'limits.txt')).read()",
    "abspath of join": "X = open(os.path.abspath(os.path.join('shared', 'limits.txt'))).read()",
    "open mode keyword r": "X = open(os.path.join('shared', 'limits.txt'), mode='r').read()",
    "computed mode is a read": "M = 'r' + ''\n    X = open(os.path.join('shared', 'limits.txt'), M).read()",
}
R_FORMS = {
    "trailing comma": "X <- readLines(file.path('shared', 'limits.txt', ))",
    "keyword argument": "X <- readLines(con = file.path('shared', 'limits.txt'))",
    "line breaks": "X <- readLines(file.path(\n    'shared',\n    'limits.txt'\n  ))",
    "nested file.path": "X <- readLines(file.path(file.path('shared'), 'limits.txt'))",
    "fsep keyword": "X <- readLines(file.path('shared', 'limits.txt', fsep = '/'))",
    "paste0": "X <- readLines(paste0('shared/', 'limits.txt'))",
    "paste with sep": "X <- readLines(paste('shared', 'limits.txt', sep = '/'))",
    "double quotes": 'X <- readLines("shared/limits.txt")',
    "raw string": 'X <- readLines(r"(shared/limits.txt)")',
    "normalizePath": "X <- readLines(normalizePath(file.path('shared', 'limits.txt')))",
    "pipe": "X <- file.path('shared', 'limits.txt') |> readLines()",
    "comment after": "X <- readLines(file.path('shared', # the folder\n    'limits.txt'))",
}
PY_WRITES = {
    "open w": "open(os.path.join('logs', 'run.txt'), 'w').write('x')",
    "open mode keyword a": "open('logs/run.txt', mode='a').write('x')",
    "pathlib write_text": "import pathlib; (pathlib.Path('logs') / 'run.txt').write_text('x')",
    "with open w": "with open(os.path.join(\n        'logs', 'run.txt',\n    ), 'w') as fh: fh.write('x')",
}
R_WRITES = {
    "writeLines con": "writeLines('x', con = file.path('logs', 'run.txt'))",
    "write.csv": "write.csv(data.frame(a = 1), file.path('logs', 'run.csv'), row.names = FALSE)",
    "cat file": "cat('x', file = 'logs/run.txt')",
    "file open w": "con <- file('logs/run.txt', open = 'w'); writeLines('x', con); close(con)",
}


class _Forms(_Typed):
    def prod(self, lang, line, taken=False, pre=""):
        if lang == "py":
            body = "import os\nT = 0\n" + pre + (line + "\n" if taken else
                                                 "if os.environ.get('NEVER_ON_FIXTURES'):\n    " + line + "\n")
            F.wt(self.r, PY, body + PY_IO)
            return PY
        body = "T <- 0\n" + pre + (line + "\n" if taken else
                                   "if (Sys.getenv('NEVER_ON_FIXTURES') != '') {\n  " + line + "\n}\n")
        F.wt(self.r, RP, body + R_IO)
        return RP

    def forms(self, lang, forms):
        bad = {}
        for name, line in forms.items():
            for mode in ("untaken", "declared"):
                self.tearDown(); self.setUp()
                F.wt(self.r, DATA, "0\n")
                p = self.typed(self.prod(lang, line), reads=[DATA] if mode == "declared" else None)
                ok = (p is None) if mode == "declared" else (p is not None and f"names {DATA}" in p)
                if not ok:
                    bad[f"{lang} {name} [{mode}]"] = p
        return bad

    def writes(self, lang, forms):
        bad = {}
        mk = "os.makedirs('logs', exist_ok=True)\n" if lang == "py" else "dir.create('logs', showWarnings = FALSE)\n"
        rd = "    X = open('logs/run.txt').read()\n" if lang == "py" else "  X <- readLines('logs/run.txt')\n"
        for name, line in forms.items():
            for mode in ("write only", "twin: also read"):
                self.tearDown(); self.setUp()
                tgt = "logs/run.csv" if "run.csv" in line else "logs/run.txt"
                if mode == "write only":
                    p = self.typed(self.prod(lang, line, taken=True, pre=mk))
                    ok = p is None
                else:
                    extra = rd.replace("logs/run.txt", tgt)
                    guard = ("if os.environ.get('NEVER_ON_FIXTURES'):\n" if lang == "py" else
                             "if (Sys.getenv('NEVER_ON_FIXTURES') != '') {\n")
                    tail = "" if lang == "py" else "}\n"
                    p = self.typed(self.prod(lang, line, taken=True, pre=mk + guard + extra + tail))
                    ok = p is not None and f"names {tgt}" in p
                if not ok:
                    bad[f"{lang} {name} [{mode}]"] = p
        return bad


class PathFormatting(_Forms):
    def test_every_python_path_formatting_is_scanned(self):                               # rc14-fail
        self.assertEqual(self.forms("py", PY_FORMS), {})

    def test_every_r_path_formatting_is_scanned(self):                                    # rc14-fail
        self.assertEqual(self.forms("r", R_FORMS), {})


class WriteOnly(_Forms):
    def test_python_writes_are_not_reads_and_their_read_twins_are_refused(self):          # rc14-fail
        self.assertEqual(self.writes("py", PY_WRITES), {})

    def test_r_writes_are_not_reads_and_their_read_twins_are_refused(self):               # rc14-fail
        self.assertEqual(self.writes("r", R_WRITES), {})


TABLE_FILES = ["fixtures/lookup.json", "fixtures/lookup.csv.gz", "fixtures/lookup.tsv", "fixtures/lookup.parquet",
               "fixtures/lookup.sqlite", "fixtures/lookup.rds", "fixtures/lookup.xlsx", "fixtures/lookup.feather",
               "fixtures/notes.txt", "data/lookup.csv", "shared/lookup.jsonl", "shared/lookup.csv",
               "shared/lookup.parquet", "analysis/checks/lookup.csv", "analysis/checks/lookup.ndjson"]


class TableFormats(_Typed):
    def test_every_directly_read_table_format_is_refused_with_the_convert_repair(self):   # rc14-fail
        bad = {}
        for f in TABLE_FILES:
            self.tearDown(); self.setUp()
            full = os.path.join(self.r, f)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with (gzip.open(full, "wb") if f.endswith(".gz") else open(full, "wb")) as fh:
                fh.write(b"t\n0\n")
            F.wt(self.r, PY, f"T = 0\nX = open('{f}', 'rb').read()\n" + PY_IO)
            reads = [f] if f.startswith("shared/") else None       # declaring it does not make a table typed
            p = self.typed(PY, reads=reads) or ""
            if f"read ['{f}'] directly" not in p or "convert each to a CSV under fixtures/" not in p:
                bad[f] = p
        self.assertEqual(bad, {})

    def test_undeclared_configuration_is_refused_and_declared_passes(self):               # rc14-fail
        F.wt(self.r, "analysis/checks/settings.json", '{"t": 0}')
        F.wt(self.r, PY, "import json\nT = json.load(open('analysis/checks/settings.json'))['t']\n" + PY_IO)
        p = self.typed(PY) or ""
        self.assertIn("read ['analysis/checks/settings.json'] without declaring them", p)
        self.assertIsNone(self.typed(PY, reads=["analysis/checks/settings.json"]))


if __name__ == "__main__":
    unittest.main()
