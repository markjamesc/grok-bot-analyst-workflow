"""rc21 (review recheck v20): the exact v20 reproductions A1-A6 and the (c) note, each with its wrong-result twin in
SQLite (or the untaken branch that would change the file read) and the named repair applied. A2 and A3 are also
checked at the gate: check_contract.unseen_literal_paths (the G3 read check after the traced runs) refuses them.
Tests marked rc20-fail fail on rc20 (00dd6f1) and pass on rc21."""
from __future__ import annotations

import os
import re
import shutil
import sqlite3
import tempfile
import unittest

from gates.tests import rc22_outcome as R22   # rc22: odd-form cases moved to FLAG (listed)
from gates import check_contract as CC
from gates import path_literals as PL
from gates import sql_preflight as SP


def _t(h, rows):
    return (h, [dict(zip(h, r)) for r in rows])


R = [("a", "x", 10, 1700000000), ("b", "X", 3, 1700000100), ("c", "y", 7, 1600000000), ("d", "x ", 1, 1600000500)]
T = {"o": _t(["id", "code", "amount", "seconds"], [[str(v) for v in r] for r in R])}
NUM, TXT = ["o.amount", "o.seconds"], ["o.id", "o.code"]


def run(q):
    return R22.sql_run(q, T, NUM, TXT)


def lite(q):
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE o(id TEXT, code TEXT, amount NUMERIC, seconds NUMERIC)")
    c.executemany("INSERT INTO o VALUES (?,?,?,?)", R)
    try:
        return c.execute(q).fetchall()
    finally:
        c.close()


def rd(lang, code):
    hdr = "import os, zipfile, tarfile\nfrom pathlib import Path\n" if lang == "py" else ""
    return R22.read_args("a.py" if lang == "py" else "a.R", hdr + code + "\n") or []


class Sql(unittest.TestCase):
    def test_a1_value_position_text(self):                                                # rc20-fail
        q = "SELECT sum(CASE WHEN code = 'x' THEN 'amount' END) AS s FROM o"
        self.assertNotEqual(lite(q), lite("SELECT sum(CASE WHEN code = 'x' THEN amount END) FROM o"))
        h, p = run(q)
        self.assertIsNone(h)
        self.assertIn("THEN amount, not THEN 'amount'", p)
        self.assertIsNotNone(run("SELECT sum(CASE WHEN code = 'x' THEN amount END) AS s FROM o")[0])
        h, p = run("SELECT sum(max('amount', '0')) AS s FROM o")
        self.assertIsNone(h)
        self.assertIsNotNone(run("SELECT sum(max(amount, 0)) AS s FROM o")[0])

    def test_a4_window_and_filter_operands_get_an_exact_repair(self):                     # rc20-fail
        for v, cte in (("max(seconds) OVER (PARTITION BY code)", "SELECT id, max(seconds) OVER (PARTITION BY code) AS t FROM o"),
                       ("max(seconds) FILTER (WHERE amount > 2) OVER ()",
                        "SELECT id, max(seconds) FILTER (WHERE amount > 2) OVER () AS t FROM o")):
            q = f"SELECT id, strftime('%Y', {v}, 'unixepoch') AS y FROM o ORDER BY id"
            h, p = run(q)
            self.assertIsNone(h)
            m = re.search(r"write (strftime\('%Y', 2440587\.5 \+ \(t\) / 86400\.0\))", p)
            self.assertTrue(m, p)
            rq = f"WITH w AS ({cte}) SELECT id, {m.group(1)} AS y FROM w ORDER BY id"
            self.assertEqual(lite(q), lite(rq))
            self.assertIsNotNone(run(rq)[0])

    def test_a5_constant_subquery_order_and_case_alias_clash(self):                       # rc20-fail
        q = "SELECT id FROM o ORDER BY (SELECT max(amount) FROM o) DESC LIMIT 1"
        self.assertIsNone(run(q)[0])
        self.assertIsNotNone(run("SELECT id FROM o ORDER BY amount DESC LIMIT 1")[0])
        q = "SELECT lower(code) AS code, count(*) AS n FROM o GROUP BY CASE WHEN amount > 0 THEN code END"
        self.assertEqual(sum(1 for r in lite(q) if r[0] == "x"), 2)
        h, p = run(q)
        self.assertIsNone(h)
        self.assertIn("AS code_out", p)

    def test_a6_each_collation_names_a_working_repair(self):                              # rc20-fail
        h, p = run("SELECT code COLLATE RTRIM AS k, count(*) AS n FROM o GROUP BY k")
        self.assertIsNone(h)
        self.assertIn("rtrim(code) AS code_k", p)
        rq = "SELECT rtrim(code) AS code_k, count(*) AS n FROM o GROUP BY code_k"
        self.assertIsNotNone(run(rq)[0])
        self.assertEqual(sorted((k.rstrip(), n) for k, n in lite("SELECT code COLLATE RTRIM AS k, count(*) FROM o GROUP BY k")),
                         sorted(lite(rq)))
        h, p = run("SELECT id FROM o WHERE code COLLATE BINARY = 'x'")
        self.assertIsNone(h)
        self.assertIn("delete COLLATE BINARY", p)
        self.assertEqual(lite("SELECT id FROM o WHERE code COLLATE BINARY = 'x'"), lite("SELECT id FROM o WHERE code = 'x'"))
        self.assertIsNotNone(run("SELECT id FROM o WHERE code = 'x'")[0])


A2 = 'nm <- "p"\np <- file("cfg/base.txt")\nif (Sys.getenv("X") != "") assign(nm, Sys.getenv("OVERRIDE"))\nx <- readLines(p)\n'
A3 = 'import os, tarfile\ntf = tarfile.open("shared/base.tar")\nif os.environ.get("X"):\n    tf2 = tf.open(os.environ["NEXT_ARCHIVE"])\n'


class Paths(unittest.TestCase):
    def test_a2_connection_under_an_indirect_binder(self):                                # rc20-fail
        self.assertTrue(any(r["kind"] == "bad" for r in rd("r", A2.strip())))
        fixed = 'nm <- "p"\nif (Sys.getenv("X") != "") assign(nm, Sys.getenv("OVERRIDE"))\nx <- readLines(file("cfg/base.txt"))'
        self.assertFalse(any(r["kind"] == "bad" for r in rd("r", fixed)))

    def test_a3_tar_handle_open_is_another_archive(self):                                 # rc20-fail
        r = rd("py", A3)
        self.assertTrue(any(x["kind"] == "bad" for x in r), r)
        self.assertTrue(all(x["kind"] == "path" for x in rd("py", 'zf = zipfile.ZipFile("shared/a.zip")\nzf.open("m")')))

    def test_c_list_element_message_names_the_direct_fix(self):                            # rc20-fail
        r = rd("r", "assign(nm, 1)\nx <- readLines(cfg$path)")
        self.assertTrue(any(x["kind"] == "bad" and "write the literal path in the read itself" in x["value"] for x in r), r)

    def test_a2_a3_refused_at_the_gate(self):                                             # rc20-fail
        d = tempfile.mkdtemp(prefix="rc21-f-")
        try:
            for rel, text in (("producers/a2.R", A2), ("producers/a3.py", A3)):
                os.makedirs(os.path.join(d, "producers"), exist_ok=True)
                with open(os.path.join(d, rel), "w") as fh:
                    fh.write(text)
                probs = R22.unseen_literal_paths(d, rel, None, [rel], set(), None)
                self.assertTrue(any("through a path the gate does not allow" in x for x in probs), (rel, probs))
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
