"""rc20 (review recheck v19, M6 N2 / N3 and the (c) note; owner ruling: refuse the whole family, generate siblings):

OPEN RECEIVERS: x.open() on any receiver other than a module or a name bound once to an archive handle
(zipfile.ZipFile, tarfile.open) is judged as a read of its receiver: a directory variable joined with a computed name,
an attribute, a call result, an item, a parameter or an environment value is refused; receivers that resolve to a
literal pass, and archive members pass (the archive itself is judged). Twins: an archive handle bound twice, or opened
from a computed path, is still refused.
INDIRECT BINDERS: under every R indirect binder (computed assign(), list2env, attach, eval, evalq, local, sys.source)
and every Python one (globals() / locals() / vars() stores, exec()), a variable read path is refused whatever its
binding (a literal, file.path / paste0 / os.path.join / Path join, an environment value, GATE_OUTPUT); the message
says to remove the indirect binding or write the literal path in the read; a literal path written in the read passes.
Tests marked rc19-fail fail on rc19 (3d16655) and pass on rc20."""
from __future__ import annotations

import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import path_literals as PL

PYH = "import os, json, zipfile, tarfile\nfrom pathlib import Path\n"


def kinds(lang, code):
    return R22.read_args("a.py" if lang == "py" else "a.R", (PYH if lang == "py" else "") + code + "\n") or []


def last(lang, code):
    r = kinds(lang, code)
    return r[-1] if r else None


BAD_RECEIVERS = {
    "dir var + env name": "base = Path('shared')\nname = os.environ.get('REGION', 'north')\np = base / (name + '.txt')\nT = p.open().read()",
    "dir var + computed": "base = Path('shared')\np = base / ('n' + str(len('ab')) + '.txt')\nT = p.open().read()",
    "dir str var joined": "d = os.environ.get('D', 'shared')\np = Path(d) / 'north.txt'\nT = p.open().read()",
    "attribute": "T = cfg.path.open().read()",
    "call result": "T = get_path().open().read()",
    "item": "T = paths[0].open().read()",
    "parameter": "def f(p):\n    return p.open().read()",
    "with target path": "with Path(os.environ['P']) as p:\n    T = p.open().read()",
    "env path": "p = Path(os.environ.get('P', 'shared/north.txt'))\nT = p.open().read()",
}
GOOD_RECEIVERS = {
    "literal path": ("p = Path('shared/north.txt')\nT = p.open().read()", "shared/north.txt"),
    "literal dir join": ("base = Path('shared')\np = base / 'north.txt'\nT = p.open().read()", "shared/north.txt"),
    "joinpath literal": ("p = Path('shared').joinpath('north.txt')\nT = p.open().read()", "shared/north.txt"),
}


class OpenReceivers(unittest.TestCase):
    def test_unresolved_receivers_refused(self):                                         # rc19-fail
        bad = {}
        for nm, code in BAD_RECEIVERS.items():
            r = last("py", code)
            if not r or r["kind"] != "bad":
                bad[nm] = r
        self.assertEqual(bad, {})

    def test_resolving_receivers_pass(self):                                         # rc19-fail
        bad = {}
        for nm, (code, want) in GOOD_RECEIVERS.items():
            r = last("py", code)
            if not r or (r["kind"], r["value"]) != ("path", want):
                bad[nm] = r
        self.assertEqual(bad, {})

    def test_archive_members_pass_and_their_twins_are_refused(self):
        for code in ("zf = zipfile.ZipFile('shared/a.zip')\nzf.open('m')",
                     "with zipfile.ZipFile('shared/a.zip') as zf:\n    zf.open('m')",
                     "tf = tarfile.open('shared/a.tar')\ntf.extractfile('m')"):
            r = kinds("py", code)
            self.assertTrue(r and all(x["kind"] == "path" for x in r), (code, r))
        for code in ("zf = zipfile.ZipFile('shared/a.zip')\nif os.environ.get('X'):\n    zf = zipfile.ZipFile(os.environ['Z'])\nzf.open('m')",
                     "zf = zipfile.ZipFile(os.environ.get('Z', 'shared/a.zip'))\nzf.open('m')"):
            r = kinds("py", code)
            self.assertTrue(any(x["kind"] == "bad" for x in r), (code, r))


R_INDIRECT = {"assign computed": "assign(nm, 'shared/north.txt')", "list2env": "list2env(list(p = 'x'), environment())",
              "attach": "attach(cfg)", "eval": "eval(parse(text = 'p <- 1'))", "evalq": "evalq(p <- 1)",
              "local": "local({ q <- 1 })", "sys.source": "sys.source('helpers.R', envir = environment())"}
R_VALUES = {"literal": "'cfg/base.txt'", "file.path": "file.path('cfg', 'base.txt')", "paste0": "paste0('cfg/', 'base.txt')",
            "normalizePath": "normalizePath('cfg/base.txt')", "gate output": "Sys.getenv('GATE_OUTPUT')"}
PY_INDIRECT = {"globals item": "globals()['p'] = 'shared/north.txt'", "globals update": "globals().update(p='x')",
               "locals item": "locals()['p'] = 'x'", "vars item": "vars()['p'] = 'x'", "exec": "exec('p = 1')"}
PY_VALUES = {"literal": "'cfg/base.txt'", "os.path.join": "os.path.join('cfg', 'base.txt')",
             "Path join": "Path('cfg') / 'base.txt'", "gate output": "os.environ['GATE_OUTPUT']"}
ADVICE = "write the literal path in the read itself"


class IndirectBinders(unittest.TestCase):
    def test_r_every_binder_x_every_binding_value(self):                                 # rc19-fail
        bad = {}
        for b, form in R_INDIRECT.items():
            for v, val in R_VALUES.items():
                code = f"nm <- 'p'\np <- {val}\nif (Sys.getenv('NEVER') != '') {form}\nx <- readLines(p)"
                r = last("r", code)
                if not r or r["kind"] != "bad" or ADVICE not in r["value"]:
                    bad[(b, v)] = r
        self.assertEqual(bad, {})

    def test_python_every_binder_x_every_binding_value(self):                            # rc19-fail
        bad = {}
        for b, form in PY_INDIRECT.items():
            for v, val in PY_VALUES.items():
                code = f"p = {val}\nif os.environ.get('NEVER'):\n    {form}\nT = open(p).read()"
                r = last("py", code)
                if not r or r["kind"] != "bad" or ADVICE not in r["value"]:
                    bad[(b, v)] = r
        self.assertEqual(bad, {})

    def test_literal_in_the_read_passes_under_a_binder(self):
        r = last("r", "assign(nm, 1)\nx <- readLines('cfg/base.txt')")
        self.assertEqual((r["kind"], r["value"]), ("path", "cfg/base.txt"))
        r = last("py", "exec('q = 1')\nT = open('cfg/base.txt').read()")
        self.assertEqual((r["kind"], r["value"]), ("path", "cfg/base.txt"))

    def test_read_content_keeps_its_own_message(self):
        r = last("r", "assign(nm, 1)\nq <- readLines('cfg/a.txt')\nx <- read.csv(q)")
        self.assertEqual(r["kind"], "bad")
        self.assertIn("content another read call returns", r["value"])


if __name__ == "__main__":
    unittest.main()
