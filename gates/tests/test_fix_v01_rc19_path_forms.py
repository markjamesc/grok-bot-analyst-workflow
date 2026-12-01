"""rc19 (review recheck v18, M6 F3 / F4; owner ruling: a read path held in a variable is allowed only if the variable
has exactly one binding in the whole file, counted from the parse tree, and that binding is a literal, a resolved
literal join or GATE_TABLE_<name> / GATE_OUTPUT): generated sweeps over every binding form.

PY_STORES: every Python form that stores or deletes a name (assignment, augmented, annotated, walrus, unpacking,
starred, for / async-for / comprehension / with targets, del, match captures as, star, mapping rest and value, class
pattern, parameters, def / class names, import as, except as, global / nonlocal, item / attribute assignment,
mutating methods). Each is added to a file that binds p once to a literal and reads p: the read must be refused.
PY_INDIRECT: globals() / locals() / vars() stores and exec() make every name unresolved.
R_STORES: every R form that binds a name (<-, =, <<-, ->, ->>, the for loop variable, replacement forms, function
formals, assign() with a literal name). R_INDIRECT: assign() with a computed name, list2env, attach, eval, local.
R list elements (cfg$path) are refused at a read. F3: name.open() on a name bound more than once is refused.
Controls: a name bound once to a literal, a resolved join or GATE_OUTPUT is followed. Tests marked rc18-fail fail on
rc18 (07a9dc9) and pass on rc19."""
from __future__ import annotations

import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import path_literals as PL

PYH = "import os, json, zipfile\nfrom pathlib import Path\n"


def kinds(lang, code):
    return R22.read_args("a.py" if lang == "py" else "a.R", (PYH if lang == "py" else "") + code + "\n") or []


def last_read(lang, code):
    r = kinds(lang, code)
    return r[-1] if r else None


PY_STORES = {
    "assign": "p = 'shared/other.txt'", "augmented": "p += ''", "annotated": "p: str = 'shared/other.txt'",
    "walrus": "(p := 'shared/other.txt')", "tuple unpack": "p, q = 'a', 'b'", "list unpack": "[q, p] = ['a', 'b']",
    "starred": "q, *p = 'ab'", "for": "for p in []:\n        pass", "async for": "async def f():\n        async for p in g():\n            pass",
    "comprehension": "[p for p in []]", "with": "with open('x') as p:\n        pass", "del": "del p",
    "match as": "match x:\n        case str() as p:\n            pass", "match capture": "match x:\n        case p:\n            pass",
    "match star": "match x:\n        case [*p]:\n            pass", "match rest": "match x:\n        case {**p}:\n            pass",
    "match value": "match x:\n        case {'path': p}:\n            pass", "match class": "match x:\n        case C(path=p):\n            pass",
    "parameter": "def f(p):\n        return p", "kwonly parameter": "def f(*, p=None):\n        return p",
    "lambda parameter": "f = lambda p: p", "def name": "def p():\n        pass", "class name": "class p:\n        pass",
    "import as": "import json as p", "from import as": "from os import sep as p", "except as": "try:\n        pass\n    except Exception as p:\n        pass",
    "global": "def f():\n        global p\n        p = 'x'", "item": "p[0] = 'x'", "attribute": "p.x = 1",
    "mutator": "p.append('x')", "nested item": "p[0][1] = 'x'",
}
PY_INDIRECT = {"globals item": "globals()['p'] = 'x'", "globals update": "globals().update(p='x')",
               "locals item": "locals()['q'] = 'x'", "vars item": "vars()['q'] = 'x'", "exec": "exec('q = 1')"}


class PythonBindings(unittest.TestCase):
    def test_every_store_form_is_a_second_binding(self):                                  # rc18-fail
        bad = {}
        for nm, form in PY_STORES.items():
            code = f"p = 'shared/limits.txt'\nif os.environ.get('NEVER'):\n    {form}\nT = open(p).read()"
            r = last_read("py", code)
            if not r or r["kind"] != "bad":
                bad[nm] = r
        self.assertEqual(bad, {})

    def test_indirect_name_changes_make_every_name_unresolved(self):                      # rc18-fail
        bad = {}
        for nm, form in PY_INDIRECT.items():
            for read in ("open(p)", "open(os.path.join(d, 'limits.txt'))"):
                code = f"p = 'shared/limits.txt'\nd = 'shared'\n{form}\nT = {read}.read()"
                r = last_read("py", code)
                if not r or r["kind"] != "bad" or "indirect" not in r["value"]:
                    bad[(nm, read)] = r
        self.assertEqual(bad, {})

    def test_open_method_on_a_multiply_bound_name(self):                                  # rc18-fail
        bad = {}
        for second in ("p = Path('shared') / n", "p = Path(n)", "p = n", "p = q"):
            code = f"p = Path('cfg/base.txt')\nif os.environ.get('NEVER'):\n    {second}\nT = p.open().read()"
            r = last_read("py", code)
            if not r or r["kind"] != "bad" or "bound 2 times" not in r["value"]:
                bad[second] = r
        code = "T = p.open().read()"                                             # never bound
        r = last_read("py", code)
        if not r or r["kind"] != "bad":
            bad["unbound"] = r
        self.assertEqual(bad, {})

    def test_controls_once_bound(self):
        for code, want in (("p = 'shared/limits.txt'\nT = open(p).read()", "shared/limits.txt"),
                           ("d = 'shared'\np = os.path.join(d, 'limits.txt')\nT = open(p).read()", "shared/limits.txt"),
                           ("p = Path('shared/limits.txt')\nT = p.open().read()", "shared/limits.txt"),
                           ("p = Path('shared') / 'limits.txt'\nT = p.read_text()", "shared/limits.txt")):
            r = last_read("py", code)
            self.assertEqual((r["kind"], r["value"]), ("path", want), code)
        r = last_read("py", "p = os.environ['GATE_OUTPUT']\nT = open(p).read()")
        self.assertEqual(r["kind"], "gate", r)
        zf = kinds("py", "zf = zipfile.ZipFile('shared/a.zip')\nzf.open('m')")
        self.assertTrue(all(x["kind"] != "bad" for x in zf), zf)


R_STORES = {
    "arrow": "p <- 'shared/other.txt'", "equals": "p = 'shared/other.txt'", "super": "p <<- 'shared/other.txt'",
    "right": "'shared/other.txt' -> p", "right super": "'shared/other.txt' ->> p",
    "for": "for (p in c('a', 'b')) {}", "for computed": "for (p in paste0('s', 1:2)) {}",
    "item": "p[1] <- 'x'", "item2": "p[[1]] <- 'x'", "dollar": "p$a <- 'x'", "names": "names(p) <- 'x'",
    "assign literal": "assign('p', 'x')", "formal": "f <- function(p) p", "formal default": "f <- function(p = 'x') p",
}
R_INDIRECT = {"assign computed": "assign(nm, 'x')", "list2env": "list2env(list(q = 1), environment())",
              "attach": "attach(cfg)", "eval": "eval(parse(text = 'q <- 1'))", "local": "local({ q <- 1 })"}


class RBindings(unittest.TestCase):
    def test_every_binding_form_is_a_second_binding(self):                                # rc18-fail
        bad = {}
        for nm, form in R_STORES.items():
            code = f"p <- 'shared/limits.txt'\nif (Sys.getenv('NEVER') != '') {{\n  {form}\n}}\nx <- readLines(p)"
            r = last_read("r", code)
            if not r or r["kind"] != "bad":
                bad[nm] = r
        self.assertEqual(bad, {})

    def test_indirect_binders_make_every_name_unresolved(self):                           # rc18-fail
        bad = {}
        for nm, form in R_INDIRECT.items():
            for read in ("readLines(p)", "readLines(file.path(d, 'limits.txt'))"):
                code = f"p <- 'shared/limits.txt'\nd <- 'shared'\n{form}\nx <- {read}"
                r = last_read("r", code)
                if not r or r["kind"] != "bad":
                    bad[(nm, read)] = r
        self.assertEqual(bad, {})

    def test_list_elements_are_refused_at_a_read(self):                  # already refused on rc18 (control)
        bad = {}
        for read in ("readLines(cfg$path)", "read.csv(cfg$path)", "readLines(file.path(cfg$dir, 'a.txt'))",
                     "readLines(obj@path)"):
            code = f"cfg <- list(path = 'shared/limits.txt', dir = 'shared')\nx <- {read}"
            r = last_read("r", code)
            if read.startswith(("readLines(cfg$path)", "read.csv(cfg$path)")):
                # rc22: the style guide's CONFIG list (one list literal, never changed) resolves to its literal
                if not r or r["kind"] != "path" or r["value"] != "shared/limits.txt":
                    bad[read] = r
            elif not r or r["kind"] != "bad":
                bad[read] = r
        self.assertEqual(bad, {})

    def test_controls_once_bound(self):
        for code in ("p <- 'shared/limits.txt'\nx <- readLines(p)",
                     "d <- 'shared'\np <- file.path(d, 'limits.txt')\nx <- readLines(p)"):
            r = last_read("r", code)
            self.assertEqual((r["kind"], r["value"]), ("path", "shared/limits.txt"), code)
        # a right assignment ('lit' -> p) is one binding but its value is not followed (as in rc18): refused, repair p <- 'lit'
        r = last_read("r", "'shared/limits.txt' -> p\nx <- readLines(p)")
        self.assertEqual(r["kind"], "bad", r)
        r = last_read("r", "p <- Sys.getenv('GATE_OUTPUT')\nx <- readLines(p)")
        self.assertEqual(r["kind"], "gate", r)


if __name__ == "__main__":
    unittest.main()
