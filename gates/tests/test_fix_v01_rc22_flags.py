"""rc22 (owner ruling of 2026-12-01, 02:27-02:35 CT): the rules are split into REFUSE and FLAG.

- REFUSE keeps the rules a realistic mistake depends on (corpus v01/v02, the planted rehearsals, the realistic-labelled
  review findings). A flagged script passes; the gate record carries a named flag line; the stage cannot close until the
  Risk Reviewer records every flag as cleared (with a reason) or returned for rewrite (gates/close.py).
- No refusal is removed without its realistic wrong-result twin: for every rule moved to FLAG, the twin below is either
  still refused or gives a result different from the reference on the fixture, so the expected-result comparison
  catches it; where the odd form gives the same value as the plain one, that is shown instead.
- The v21 review findings N1-N7 are replayed with their repairs applied.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from unittest import mock

from gates import check_contract as CC
from gates import close as C
from gates import path_literals as PL
from gates import sql_preflight as SP

H = ["code", "amount", "id", "start_date", "duration", "region"]
ROWS = [
    {"code": "Ab", "amount": "5", "id": "1", "start_date": "2024-01-01", "duration": "3", "region": "north"},
    {"code": "ab", "amount": "2", "id": "2", "start_date": "2024-02-27", "duration": "10", "region": "south"},
    {"code": "x", "amount": "7", "id": "3", "start_date": "2024-03-10", "duration": "0", "region": "north"},
    {"code": "y", "amount": "0", "id": "4", "start_date": "2023-12-31", "duration": "1", "region": "south"},
]
NUM = ["o.amount", "o.duration"]
TXT = ["o.code", "o.id", "o.start_date", "o.region"]


def run(sql):
    """(header or None, rows or problem, flags) on the fixture through the gate's own runner."""
    return SP.run_on_fixture_flags(sql, {"o": (H, ROWS)}, NUM, TXT)


def ref(sql):
    """the reference result in plain SQLite (typed columns), order ignored"""
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE o (code TEXT, amount NUMERIC, id TEXT, start_date TEXT, duration NUMERIC, region TEXT)")
    con.executemany("INSERT INTO o VALUES (?,?,?,?,?,?)", [[r[c] for c in H] for r in ROWS])
    return sorted(map(tuple, con.execute(sql).fetchall()), key=repr)


class Base(unittest.TestCase):
    def passes(self, sql, flagged=None):
        h, rows, fl = run(sql)
        self.assertIsNotNone(h, f"refused: {rows}\n{sql}")
        if flagged is True:
            self.assertTrue(fl, f"not flagged: {sql}")
        elif flagged is False:
            self.assertEqual(fl, [], sql)
        elif flagged:
            self.assertTrue(any(f.startswith(f"FLAG {flagged}:") for f in fl), (flagged, fl, sql))
        return sorted(map(tuple, rows), key=repr), fl

    def refused(self, sql, substr=None):
        h, rows, _fl = run(sql)
        self.assertIsNone(h, f"not refused: {sql}")
        if substr:
            self.assertIn(substr, rows)
        return rows


# --------------------------------------------------------------------------------------------- flags reach the record
class FlagPlumbing(Base):
    def test_a_flagged_query_runs_and_returns_its_flags(self):   # rc21-fail
        rows, fl = self.passes("SELECT code FROM o ORDER BY NULL", "constant-term")
        self.assertEqual(len(rows), 4)
        self.assertTrue(all(f.startswith("FLAG ") for f in fl))

    def test_a_refused_query_still_refuses(self):
        self.refused("SELECT sum('amount') AS s FROM o", "SUM() is applied to the literal 'amount'")

    def test_flag_ids_are_stable_and_distinct(self):
        a = CC.flag_id("C1", "FLAG collate: x")
        self.assertEqual(a, CC.flag_id("C1", "FLAG collate: x"))
        self.assertNotEqual(a, CC.flag_id("C1", "FLAG collate: y"))
        self.assertNotEqual(a, CC.flag_id("C2", "FLAG collate: x"))
        self.assertTrue(a.startswith("FL-C1-"))

    def test_sql_result_problem_collects_flags(self):   # rc21-fail
        d = tempfile.mkdtemp(prefix="rc22-fl-")
        try:
            os.makedirs(os.path.join(d, "fixtures"))
            for nm, txt in (("t1.csv", "code,amount\nA,1\nb,2\n"), ("t0.csv", "code,amount\n"),
                            ("e1.csv", "code\nA\nb\n"), ("e0.csv", "code\n")):
                with open(os.path.join(d, "fixtures", nm), "w") as fh:
                    fh.write(txt)
            from gates.common import sha256_file

            def ref_(nm):
                return {"path": f"fixtures/{nm}", "sha256": sha256_file(os.path.join(d, "fixtures", nm))}
            x = {"fixture_runs": [{"tables": {"o": ref_("t1.csv")}, "expected": ref_("e1.csv")},
                                  {"tables": {"o": ref_("t0.csv")}, "expected": ref_("e0.csv")}],
                 "numeric_columns": ["o.amount"], "text_columns": ["o.code"], "text_output_columns": ["code"]}
            fl = []
            prob = CC.sql_result_problem(d, x, "SELECT code FROM o ORDER BY NULL", "producers/q.sql", fl)
            self.assertIsNone(prob, prob)
            self.assertTrue(any(f.startswith("FLAG constant-term:") for f in fl), fl)
        finally:
            shutil.rmtree(d, ignore_errors=True)


# ------------------------------------------------------------------------------- the stage close needs every flag cleared
class CloseNeedsEveryFlagCleared(unittest.TestCase):
    """an uncleared flag blocks the close; a cleared one does not (owner ruling 02:35 CT)"""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="rc22-close-")
        self.w("artifacts/gates/G0.json", {"result": "PASS", "captured": [], "checks": []})
        self.w("artifacts/packets/index.json", {"packets": []})
        self.fid = CC.flag_id("C7", "FLAG collate: x")
        self.w("artifacts/gates/G3.json", {"result": "PASS", "checks": [
            {"check": "Producer verified", "result": "PASS", "detail": ""},
            {"check": CC.FLAG_PREFIX + self.fid, "result": "PASS", "detail": "C7: FLAG collate: x"}]})
        p = mock.patch.object(C, "gate_record_current", lambda root, gid: (True, "current", None))
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.d, True)

    def w(self, rel, obj):
        full = os.path.join(self.d, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as fh:
            json.dump(obj, fh)

    def flag_check(self):
        rec = C.close_check(self.d, "G3")
        hit = [c for c in rec["checks"] if c["check"] == "Every gate flag cleared by the Risk Reviewer"]
        return rec, (hit[0] if hit else None)

    def test_an_uncleared_flag_blocks_the_close(self):
        rec, c = self.flag_check()
        self.assertEqual(rec["result"], "FAIL")
        self.assertEqual(c["result"], "FAIL")
        self.assertIn(self.fid, c["detail"])

    def test_a_cleared_flag_does_not_block_the_close(self):
        self.w("artifacts/flags/flag_clearance_v01.json", {"role": "risk-reviewer", "flags": [
            {"id": self.fid, "decision": "cleared", "reason": "the collation only affects an output label"}]})
        rec, c = self.flag_check()
        self.assertEqual(c["result"], "PASS", c)
        self.assertEqual(rec["result"], "PASS", [x for x in rec["checks"] if x["result"] != "PASS"])

    def test_returned_for_rewrite_blocks_the_close(self):
        self.w("artifacts/flags/flag_clearance_v01.json", {"role": "risk-reviewer", "flags": [
            {"id": self.fid, "decision": "returned", "reason": "write lower(code)"}]})
        rec, c = self.flag_check()
        self.assertEqual(rec["result"], "FAIL")
        self.assertIn("returned for rewrite", c["detail"])

    def test_cleared_without_a_reason_blocks_the_close(self):
        self.w("artifacts/flags/flag_clearance_v01.json", {"role": "risk-reviewer", "flags": [
            {"id": self.fid, "decision": "cleared", "reason": "  "}]})
        self.assertEqual(self.flag_check()[0]["result"], "FAIL")

    def test_a_later_record_supersedes(self):
        self.w("artifacts/flags/flag_clearance_v01.json", {"role": "risk-reviewer", "flags": [
            {"id": self.fid, "decision": "returned", "reason": "rewrite"}]})
        self.w("artifacts/flags/flag_clearance_v02.json", {"role": "risk-reviewer", "flags": [
            {"id": self.fid, "decision": "cleared", "reason": "rewritten producer keeps the form for a label only"}]})
        self.assertEqual(self.flag_check()[0]["result"], "PASS")

    def test_a_record_by_another_role_does_not_clear(self):
        self.w("artifacts/flags/flag_clearance_v01.json", {"role": "lead-designer", "flags": [
            {"id": self.fid, "decision": "cleared", "reason": "fine"}]})
        self.assertEqual(self.flag_check()[0]["result"], "FAIL")

    def test_a_clearance_for_another_flag_does_not_clear(self):
        self.w("artifacts/flags/flag_clearance_v01.json", {"role": "risk-reviewer", "flags": [
            {"id": "FL-C7-0000000000", "decision": "cleared", "reason": "fine"}]})
        self.assertEqual(self.flag_check()[0]["result"], "FAIL")

    def test_no_flags_needs_no_record(self):
        self.w("artifacts/gates/G3.json", {"result": "PASS", "checks": []})
        rec, c = self.flag_check()
        self.assertIsNone(c)
        self.assertEqual(rec["result"], "PASS")


# ------------------------------------------------------------- REFUSE kept for realistic mistakes; odd forms flagged
class RefuseFlagSplit(Base):
    def test_realistic_mistakes_stay_refused(self):   # rc21-fail
        for sql in ("SELECT sum('amount') AS s FROM o",                               # quoted column name summed
                    "SELECT sum(CASE WHEN code = 'x' THEN 'amount' END) AS s FROM o",  # A1
                    "SELECT CAST('amount' AS REAL) AS r FROM o",
                    "SELECT amount * 'rate' AS r FROM o",
                    "SELECT code, count(*) AS n FROM o GROUP BY 'code'",
                    "SELECT code FROM o ORDER BY 'amount' LIMIT 1",
                    "SELECT sum(code) AS s FROM o",                                    # text column as number
                    "WITH w AS (SELECT CASE WHEN code = 'x' THEN 'amount' END AS v FROM o) SELECT sum(v) AS s FROM w"):
            with self.subTest(sql=sql):
                self.refused(sql)

    def test_odd_forms_are_flagged_and_pass(self):   # rc21-fail
        for sql, code in (("SELECT code FROM o ORDER BY 1", "positional-term"),
                          ("SELECT code FROM o ORDER BY NULL", "constant-term"),
                          ("SELECT amount * '2' AS r FROM o", "quoted-number"),
                          ("SELECT code FROM o WHERE code COLLATE NOCASE = 'ab'", "collate"),
                          ("SELECT CAST('5' AS REAL) AS r FROM o", "column-free-cast"),
                          ("SELECT count(1) AS n FROM o", "literal-aggregate"),
                          ("SELECT date(start_date, '+' || duration || ' days') AS d FROM o", "date-modifier"),
                          ("SELECT date(amount, 'unixepoch') AS d FROM o", "time-value-modifier")):
            with self.subTest(sql=sql):
                self.passes(sql, code)

    def test_plain_forms_pass_unflagged(self):   # rc21-fail
        for sql in ("SELECT CAST(CASE WHEN amount > 1 THEN 1 END AS REAL) AS r FROM o",           # N6
                    "WITH w AS (SELECT CASE WHEN code = 'x' THEN amount END AS v FROM o) SELECT sum(v) AS s FROM w",
                    "SELECT code, CASE WHEN code = 'x' THEN 'amount' ELSE 'other' END AS lbl FROM o",
                    "SELECT lower(code) AS code_k, count(*) AS n FROM o GROUP BY lower(code)",
                    "SELECT code FROM o ORDER BY amount DESC LIMIT 1"):
            with self.subTest(sql=sql):
                self.passes(sql, False)


class WrongResultTwins(Base):
    """for each rule moved from REFUSE to FLAG: the realistic wrong twin is refused, or its result differs from the
    reference on the fixture (caught by the expected-result comparison), or the odd form gives the plain form's value"""

    def differs(self, wrong, right):
        got, _fl = self.passes(wrong)
        self.assertNotEqual(got, ref(right), f"twin not caught by comparison:\n{wrong}")

    def same(self, odd, plain):
        got, _fl = self.passes(odd)
        self.assertEqual(got, ref(plain), f"odd form changes the value:\n{odd}")

    def test_positional_term(self):        # meant: largest amount; wrote ORDER BY 1 (code)  # rc21-fail
        self.differs("SELECT code, amount FROM o ORDER BY 1 DESC LIMIT 1",
                     "SELECT code, amount FROM o ORDER BY amount DESC LIMIT 1")

    def test_constant_term(self):          # quoted names refused (above); other constants: scan order picks the row  # rc21-fail
        self.differs("SELECT code FROM o ORDER BY NULL LIMIT 1", "SELECT code FROM o ORDER BY amount DESC LIMIT 1")

    def test_quoted_number(self):          # numeric text reads as the number it shows  # rc21-fail
        self.same("SELECT code, amount * '2' AS r FROM o", "SELECT code, amount * 2 AS r FROM o")

    def test_collate(self):                # meant exact codes; COLLATE NOCASE merges Ab / ab  # rc21-fail
        self.differs("SELECT code COLLATE NOCASE AS c, count(*) AS n FROM o GROUP BY code COLLATE NOCASE",
                     "SELECT code AS c, count(*) AS n FROM o GROUP BY code")

    def test_column_free_cast(self):   # rc21-fail
        self.same("SELECT code, CAST('5' AS REAL) AS r FROM o", "SELECT code, 5.0 AS r FROM o")
        self.refused("SELECT CAST('amount' AS REAL) AS r FROM o")

    def test_literal_aggregate(self):   # rc21-fail
        self.same("SELECT count(1) AS n FROM o", "SELECT count(*) AS n FROM o")
        self.same("SELECT sum(1) AS n FROM o", "SELECT count(*) AS n FROM o")
        self.refused("SELECT sum('amount') AS s FROM o")

    def test_date_modifier(self):          # wrong direction of a per-row offset  # rc21-fail
        self.differs("SELECT id, date(start_date, '-' || duration || ' days') AS d FROM o",
                     "SELECT id, date(start_date, '+' || duration || ' days') AS d FROM o")

    def test_time_value_modifier(self):    # epoch seconds read as a Julian day  # rc21-fail
        self.differs("SELECT id, date(amount, 'julianday') AS d FROM o", "SELECT id, date(amount, 'unixepoch') AS d FROM o")

    def test_numeric_cast(self):           # N6: a CAST of numbers passes; meant the column -> different values  # rc21-fail
        self.differs("SELECT id, CAST(5 AS REAL) AS r FROM o", "SELECT id, CAST(amount AS REAL) AS r FROM o")

    def test_literal_text_number_numeric_only(self):   # rc21-fail
        self.same("SELECT code, amount + ('1' || '0') AS r FROM o", "SELECT code, amount + 10 AS r FROM o")


# ------------------------------------------------------------------------------------------------- v21 findings N1-N7
class V21Findings(Base):
    def test_n1_literal_text_through_a_cte_or_scalar_subquery_is_refused(self):           # rc21-fail
        for sql in ("WITH w AS (SELECT CASE WHEN code = 'x' THEN 'amount' END AS v FROM o) SELECT sum(v) AS s FROM w",
                    "SELECT sum(v) AS s FROM (SELECT CASE WHEN code = 'x' THEN 'amount' END AS v FROM o)",
                    "SELECT sum((SELECT 'amount' FROM o o2 WHERE o2.id = o.id)) AS s FROM o",
                    "WITH w AS (SELECT 'amount' AS v FROM o UNION ALL SELECT 'qty' FROM o) SELECT sum(v) AS s FROM w"):
            with self.subTest(sql=sql):
                self.refused(sql, "names no column in its value")
        # the twin: the value sums as 0, the intended column does not
        self.assertNotEqual(ref("WITH w AS (SELECT CASE WHEN code = 'x' THEN 'amount' END AS v FROM o) SELECT sum(v) FROM w"),
                            ref("WITH w AS (SELECT CASE WHEN code = 'x' THEN amount END AS v FROM o) SELECT sum(v) FROM w"))
        # the repair named (unquote) passes
        self.passes("WITH w AS (SELECT CASE WHEN code = 'x' THEN amount END AS v FROM o) SELECT sum(v) AS s FROM w", False)

    def test_n2_alias_clash_message_names_both_meanings_and_both_repairs_run(self):     # rc21-fail
        bad = "SELECT lower(code) AS code, count(*) AS n FROM o GROUP BY CASE WHEN amount > 0 THEN code END"
        msg = self.refused(bad)
        self.assertIn("lower(code)", msg)
        self.assertIn("by the input column keep code", msg)
        # repair 1 (the input column meant): rename the alias only
        r1, _ = self.passes("SELECT lower(code) AS code_out, count(*) AS n FROM o GROUP BY CASE WHEN amount > 0 THEN code END")
        self.assertEqual(r1, ref(bad))
        # repair 2 (the output value meant): the alias's expression in the term
        r2, _ = self.passes("SELECT lower(code) AS code_out, count(*) AS n FROM o GROUP BY CASE WHEN amount > 0 THEN lower(code) END")
        self.assertEqual(r2, ref("SELECT lower(code), count(*) FROM o GROUP BY CASE WHEN amount > 0 THEN lower(code) END"))
        self.assertNotEqual(r1, r2)

    def test_n3_no_executable_repair_for_an_operand_it_cannot_reproduce(self):           # rc21-fail
        _r, fl = self.passes("SELECT max(code) OVER (PARTITION BY region) COLLATE NOCASE AS k FROM o ORDER BY k", "collate")
        m = [f for f in fl if f.startswith("FLAG collate:")][0]
        self.assertNotIn("lower(max(code))", m)
        self.assertIn("window clause", m)
        # an exact operand still gets the executable repair, and it runs to the same groups
        _r, fl = self.passes("SELECT trim(code) COLLATE NOCASE AS k, count(*) AS n FROM o GROUP BY k", "collate")
        self.assertIn("lower(trim(code)) AS key_k", [f for f in fl if f.startswith("FLAG collate:")][0])
        got, _ = self.passes("SELECT lower(trim(code)) AS key_k, count(*) AS n FROM o GROUP BY key_k")
        self.assertEqual(got, ref("SELECT lower(trim(code)), count(*) FROM o GROUP BY trim(code) COLLATE NOCASE"))

    def test_n4_nested_alias_reuse_is_not_a_constant_term(self):                          # rc21-fail
        self.passes("SELECT code FROM o c ORDER BY (SELECT max(p.amount) FROM o p WHERE p.id = c.id AND "
                    "EXISTS (SELECT 1 FROM o c WHERE c.code = p.code))", False)
        self.passes("SELECT code FROM o ORDER BY (SELECT max(p.amount) FROM o p) LIMIT 1", "constant-term")

    def test_n5_tarfile_class_opener_is_judged_on_its_name(self):                          # rc21-fail
        r = PL.read_args("a.py", "import tarfile\nt = tarfile.TarFile.open('shared/a.tar')\n")
        self.assertEqual([(x["kind"], x["value"]) for x in r], [("path", "shared/a.tar")])
        r = PL.read_args("a.py", "from tarfile import TarFile\nt = TarFile.gzopen('shared/a.tgz')\n")
        self.assertEqual([(x["kind"], x["value"]) for x in r], [("path", "shared/a.tgz")])

    def test_n6_conditional_cast_of_numbers_passes(self):                                  # rc21-fail
        got, _ = self.passes("SELECT id, CAST(CASE WHEN amount > 1 THEN 1 END AS REAL) AS r FROM o", False)
        self.assertEqual(got, ref("SELECT id, CASE WHEN amount > 1 THEN 1.0 END FROM o"))

    def test_n7_dynamic_modifier_flag_names_a_working_repair(self):                        # rc21-fail
        sql = "SELECT id, date(start_date, '+' || duration || ' days') AS d FROM o"
        got, fl = self.passes(sql, "date-modifier")
        self.assertIn("date(julianday(start_date) + duration)", fl[0])
        rep, _ = self.passes("SELECT id, date(julianday(start_date) + duration) AS d FROM o", False)
        self.assertEqual(rep, got)


# ------------------------------------------------------------------------------------------- read paths: REFUSE / FLAG
def rd(lang, body):
    return PL.read_args("p.R" if lang == "r" else "p.py", body)


CONFIG = ('CONFIG <- list(\n  orders_path = Sys.getenv("GATE_TABLE_orders"),\n  output_path = Sys.getenv("GATE_OUTPUT"),\n'
          '  min_qty = 5\n)\nload_orders <- function(cfg) readr::read_csv(cfg$orders_path, col_types = "cc")\n'
          'main <- function(cfg = CONFIG) { x <- load_orders(cfg); readr::write_csv(x, cfg$output_path) }\n')


class ReadPaths(unittest.TestCase):
    def test_style_guide_config_list_resolves(self):                                       # rc21-fail
        r = rd("r", CONFIG + "CONFIG$min_qty <- 3\n")
        self.assertEqual([(x["kind"], x["value"]) for x in r], [("gate", "GATE_TABLE_orders")])

    def test_config_list_changed_or_shadowed_is_not_followed(self):   # rc21-fail
        for extra in ('CONFIG$orders_path <- "data/old.csv"\n', 'CONFIG[["orders_path"]] <- "data/old.csv"\n',
                      'CONFIG <- modifyList(CONFIG, list(min_qty = 1))\n', 'old <- list(orders_path = "data/old.csv")\n',
                      'load_orders(list(orders_path = "data/old.csv"))\n', 'assign("CONFIG", list())\n'):
            with self.subTest(extra=extra):
                r = rd("r", CONFIG + extra)
                self.assertTrue(r and all(x["kind"] == "flag" for x in r), r)

    def test_stale_fallbacks_and_foreign_variables_stay_refused(self):
        for lang, body in (("py", "import os, pandas as pd\npd.read_csv(os.environ.get('GATE_TABLE_o', 'data/old.csv'))\n"),
                           ("py", "import os, pandas as pd\npd.read_csv(os.environ['DATA_PATH'])\n"),
                           ("py", "import os, pandas as pd\npd.read_csv(os.path.join(os.environ['DATA_DIR'], 'o.csv'))\n"),
                           ("r", "x <- read.csv(Sys.getenv('GATE_TABLE_o', 'data/old.csv'))\n"),
                           ("r", "x <- read.csv(Sys.getenv('ORDERS_FILE'))\n"),
                           ("r", "CONFIG <- list(p = Sys.getenv('GATE_TABLE_o', unset = 'data/old.csv'))\nx <- read.csv(CONFIG$p)\n")):
            with self.subTest(body=body):
                r = rd(lang, body)
                self.assertTrue(any(x["kind"] == "bad" for x in r), r)

    def test_env_override_fallbacks_stay_refused_when_the_variable_is_rebound(self):
        # rc22 self-check (03:44 CT): an environment override with a literal fallback is realistic; the fixture run
        # takes the fallback and matches the reference, a real run reads another file, so no comparison catches it.
        # Splitting the binding over two lines (or an ifelse) must not turn the refusal into a flag.
        for lang, body in (
                ("r", 'p <- Sys.getenv("DATA_PATH")\nif (p == "") p <- "cfg/base.txt"\nx <- readLines(p)\n'),
                ("r", 'p <- ifelse(Sys.getenv("DATA_PATH") != "", Sys.getenv("DATA_PATH"), "cfg/base.txt")\nx <- readLines(p)\n'),
                ("r", 'p <- "cfg/base.txt"\nif (Sys.getenv("DATA_PATH") != "") p <- Sys.getenv("DATA_PATH")\nx <- readLines(p)\n'),
                ("r", 'p <- Sys.getenv("GATE_TABLE_o", "x.csv")\nif (p == "") p <- "cfg/base.txt"\nx <- read.csv(p)\n'),
                ("r", 'p <- Sys.getenv("GATE_TABLE_o")\nif (p == "") p <- "data/old.csv"\nx <- read.csv(p)\n'),
                ("r", 'nm <- "p"\np <- file("cfg/base.txt")\nif (Sys.getenv("X") != "") assign(nm, Sys.getenv("OVERRIDE"))\nx <- readLines(p)\n'),
                ("py", "import os\np = os.getenv('DATA_PATH')\nif not p:\n    p = 'cfg/base.txt'\nx = open(p).read()\n"),
                ("py", "import os\np = 'cfg/base.txt'\nif 'DATA_PATH' in os.environ:\n    p = os.environ['DATA_PATH']\nx = open(p).read()\n"),
                ("py", "import os, pandas as pd\np = os.environ['GATE_TABLE_o']\nif not p:\n    p = 'data/old.csv'\nx = pd.read_csv(p)\n")):
            with self.subTest(body=body):
                r = rd(lang, body)
                self.assertTrue(any(x["kind"] == "bad" for x in r), r)      # refused (rc21 refused these too: a control)

    def test_a_rebound_path_with_no_environment_value_is_still_only_flagged(self):   # rc21-fail
        r = rd("r", 'p <- "cfg/base.txt"\nif (Sys.getenv("NEVER") != "") p <- "cfg/base.txt"\nx <- readLines(p)\n')
        self.assertEqual([(x["kind"], x.get("code")) for x in r if x["kind"] != "path"], [("flag", "rebound-path-variable")])

    def test_unfollowable_forms_are_flagged(self):   # rc21-fail
        for lang, body, code in (
                ("py", "import pandas as pd, os\nP = {'o': os.environ['GATE_TABLE_o']}\npd.read_csv(P['o'])\n", None),
                ("py", "import pandas as pd\ndef load(path):\n    return pd.read_csv(path)\n", "unfollowed-path-variable"),
                ("r", "load <- function(path) read.csv(path)\n", "unfollowed-path-variable"),
                ("r", "assign(nm, 1)\nx <- readLines(cfg$path)\n", "indirect-binding"),
                ("r", "p <- 'a.csv'\np <- 'b.csv'\nx <- read.csv(p)\n", "rebound-path-variable")):
            with self.subTest(body=body):
                r = rd(lang, body)
                self.assertTrue(r and all(x["kind"] == "flag" for x in r), r)
                if code:
                    self.assertEqual({x["code"] for x in r}, {code})

    def _project(self, files):
        d = tempfile.mkdtemp(prefix="rc22-rp-")
        for rel, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True)
            with open(os.path.join(d, rel), "w") as fh:
                fh.write(text)
        self.addCleanup(shutil.rmtree, d, True)
        return d

    def test_flagged_read_passes_the_gate_scan_with_a_flag(self):
        d = self._project({"producers/p.py": "import pandas as pd\ndef load(path):\n    return pd.read_csv(path)\n"})
        fl = []
        probs = CC.unseen_literal_paths(d, "producers/p.py", None, ["producers/p.py"], set(), None, flags=fl)
        self.assertEqual(probs, [])
        self.assertTrue(fl and fl[0].startswith("FLAG unfollowed-path-variable:"), fl)

    def test_stale_literal_behind_a_flagged_form_is_still_refused(self):
        """the twin: a CONFIG element changed to a stale file is flagged, and the stale literal path itself is refused
        (an undeclared project file)"""
        d = self._project({"producers/p.R": CONFIG + 'CONFIG$orders_path <- "data/old.csv"\n', "data/old.csv": "a\n1\n"})
        fl = []
        probs = CC.unseen_literal_paths(d, "producers/p.R", None, ["producers/p.R"], set(), None, flags=fl)
        if probs and any("cannot be checked by R's parser" in p for p in probs):
            self.skipTest("Rscript not available")
        self.assertTrue(any("data/old.csv" in p for p in probs), probs)


if __name__ == "__main__":
    unittest.main()
