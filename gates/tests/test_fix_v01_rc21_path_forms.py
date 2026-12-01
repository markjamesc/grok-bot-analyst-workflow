"""rc21 (review recheck v20, M6 A2 / A3 and the (c) note; owner ruling of 2026-11-30, 11:34 PM CT: refuse the whole
family with a named, correct repair; generate the siblings; apply every repair and check the result):

R CONNECTIONS (A2): under every indirect binder, a connection (file, gzfile, bzfile, xzfile, url) opened on a variable
path is refused like any other variable read path, whatever the binding; the repair the message names (the literal
path in the connection or the read) is applied and is judged as that literal path. The twin: the untaken branch that
rebinds the path to an environment value would change which file is read.
TAR HANDLES (A3): TarFile.open / taropen / gzopen / bz2open / xzopen on a handle open ANOTHER archive, so they are judged
as reads of their name argument (a computed name is refused, a literal passes); tarfile.TarFile(name) is a read call;
extractfile / getmember stay member access; ZipFile.open stays member access. A tar handle bound twice is refused.
(c): the list-element message under an indirect binder names the direct fix (the literal path in the read itself).
Tests marked rc20-fail fail on rc20 (00dd6f1) and pass on rc21."""
from __future__ import annotations

import unittest

from gates.tests.test_fix_v01_rc20_path_forms import R_INDIRECT, R_VALUES, kinds, last

CONNS = ["file", "gzfile", "bzfile", "xzfile", "url"]
ADVICE = "write the literal path in the read itself"


class RConnections(unittest.TestCase):
    def test_every_connection_x_binder_x_binding_refused(self):                          # rc20-fail
        bad = {}
        for c in CONNS:
            for b, form in R_INDIRECT.items():
                for v, val in R_VALUES.items():
                    # the v20 A2 shape binds the connection itself (p <- file(...)); rc20 already refused file(p)
                    for code in (f"nm <- 'p'\np <- {c}({val})\nif (Sys.getenv('NEVER') != '') {form}\nx <- readLines(p)",
                                 f"nm <- 'p'\np <- {val}\nif (Sys.getenv('NEVER') != '') {form}\ncon <- {c}(p)\nx <- readLines(con)"):
                        r = kinds("r", code)
                        if not any(x["kind"] == "bad" and ADVICE in x["value"] for x in r):
                            bad[(c, b, v, code[:30])] = r
        self.assertEqual(bad, {})

    def test_the_named_repair_applied_is_the_literal_path(self):
        for c in CONNS[:-1]:                    # url() with a literal is a network read: known limit 4d (skipped)
            code = f"nm <- 'p'\nif (Sys.getenv('NEVER') != '') assign(nm, Sys.getenv('OVERRIDE'))\nx <- readLines({c}('cfg/base.txt'))"
            r = kinds("r", code)
            judged = [x for x in r if x["kind"] != "skip"]       # the outer read defers to the connection it opens
            self.assertTrue(judged and all(x["kind"] == "path" and x["value"] == "cfg/base.txt" for x in judged), (c, r))
        r = last("r", "assign(nm, 1)\nx <- readLines('cfg/base.txt')")
        self.assertEqual((r["kind"], r["value"]), ("path", "cfg/base.txt"))

    def test_without_a_binder_a_bound_connection_is_judged_at_the_connection(self):
        r = kinds("r", "p <- 'cfg/base.txt'\ncon <- file(p)\nx <- readLines(con)")
        self.assertTrue(any(x["kind"] == "path" and x["value"] == "cfg/base.txt" for x in r), r)
        self.assertFalse(any(x["kind"] == "bad" for x in r), r)

    def test_list_element_message_names_the_direct_fix(self):                             # rc20-fail
        r = kinds("r", "cfg <- list(p = 'cfg/base.txt')\nassign(nm, 1)\nx <- readLines(cfg$p)")
        self.assertTrue(any(x["kind"] == "bad" and ADVICE in x["value"] for x in r), r)


TAR_OPENERS = ["open", "taropen", "gzopen", "bz2open", "xzopen"]
COMPUTED = ["os.environ['NEXT_ARCHIVE']", "os.environ.get('A', 'shared/b.tar')", "cfg['archive']", "get_name()",
            "'shared/' + os.environ['N']"]
RESOLVED = ["os.path.join(d, name)", "'shared/' + name"]                   # names bound once to literals: the literal path


class TarHandles(unittest.TestCase):
    def test_every_opener_on_a_handle_with_a_computed_name_refused(self):                 # rc20-fail
        bad = {}
        for m in TAR_OPENERS:
            for v in COMPUTED:
                for bind in ("tf = tarfile.open('shared/a.tar')\n", "with tarfile.open('shared/a.tar') as tf:\n    pass\n"):
                    code = f"d = 'shared'\nname = 'b.tar'\n{bind}if os.environ.get('NEVER'):\n    x = tf.{m}({v})"
                    r = kinds("py", code)
                    if not any(x["kind"] == "bad" for x in r):
                        bad[(m, v, bind[:8])] = r
        self.assertEqual(bad, {})

    def test_every_opener_with_a_literal_name_is_judged_as_that_path(self):              # rc20-fail
        bad = {}
        for m in TAR_OPENERS:
            for v in ["'shared/b.tar'"] + RESOLVED:
                r = kinds("py", f"d = 'shared'\nname = 'b.tar'\ntf = tarfile.open('shared/a.tar')\nx = tf.{m}({v})")
                if [(x["kind"], x["value"]) for x in r] != [("path", "shared/a.tar"), ("path", "shared/b.tar")]:
                    bad[(m, v)] = r
        self.assertEqual(bad, {})

    def test_tarfile_constructor_is_a_read_call(self):                                    # rc20-fail
        r = kinds("py", "x = tarfile.TarFile(os.environ['T'])")
        self.assertTrue(r and r[-1]["kind"] == "bad", r)
        r = kinds("py", "x = tarfile.TarFile('shared/a.tar')")
        self.assertEqual([(x["kind"], x["value"]) for x in r], [("path", "shared/a.tar")])

    def test_member_access_and_zip_controls(self):
        for code in ("tf = tarfile.open('shared/a.tar')\nm = tf.extractfile('member.csv')",
                     "tf = tarfile.open('shared/a.tar')\nm = tf.getmember('member.csv')",
                     "zf = zipfile.ZipFile('shared/a.zip')\nm = zf.open('member.csv')",
                     "with zipfile.ZipFile('shared/a.zip') as zf:\n    m = zf.open('member.csv')"):
            r = kinds("py", code)
            self.assertTrue(r and all(x["kind"] == "path" for x in r), (code, r))

    def test_a_tar_handle_bound_twice_is_refused(self):
        r = kinds("py", "tf = tarfile.open('shared/a.tar')\nif os.environ.get('X'):\n    tf = tarfile.open(os.environ['Y'])\nm = tf.extractfile('m')")
        self.assertTrue(any(x["kind"] == "bad" for x in r), r)


if __name__ == "__main__":
    unittest.main()
