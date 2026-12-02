"""rc11 (review recheck v10, docs): the docs state the rc11 rules and known limits exactly.

- docs/gates.md lists the rc11 fixes and the rc11 known limits, and the rc10 known-limits section is marked superseded;
- the rc11 known limits separate declared fail-closed refusals from residual gaps and name tracing being unavailable,
  the branch the fixtures never take and the text-use rule;
- the Lead Designer role names tracing, `trace-run` and the GATE_* run convention; the SQL Analyst role the text-use
  rule and its refusal message; the Gate Runner role tracing at gate time.
Reads the repo docs only. Tests marked rc10-fail fail on rc10 (2a12d2a) and pass on rc11."""
from __future__ import annotations

import os
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
        return fh.read()


def section(text, heading):
    i = text.index(heading)
    j = text.find("\n## ", i + len(heading))
    return text[i:j if j >= 0 else len(text)]


class DocsAgreeRc11(unittest.TestCase):
    def test_gates_doc_lists_rc11_fixes_and_known_limits(self):                          # rc10-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc11)", g)
        self.assertIn("## Known limits (rc11)", g)
        self.assertIn("Superseded by the rc11 list below", section(g, "## Known limits (rc10)"))

    def test_rc11_known_limits_separate_refusals_from_residual_gaps(self):              # rc10-fail
        k = section(read("docs/gates.md"), "## Known limits (rc11)")
        for phrase in ("declared fail-closed refusals", "residual gaps", "file tracing unavailable",
                       "a branch the fixtures never take", "declared text column used as a number",
                       "until it is declared\n  in `producer.reads`"):
            self.assertIn(phrase, k)

    def test_rc11_fix_table_names_each_test_file_and_no_read_lists(self):               # rc10-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc11)")
        for f in ("test_fix_v01_rc11_m6_traced.py", "test_fix_v01_rc11_sql_text_use.py", "test_fix_v01_rc11_docs.py"):
            self.assertIn(f, t)
            self.assertTrue(os.path.isfile(os.path.join(REPO, "gates/tests", f)), f)
        self.assertIn("fixed read-function lists and `computed_paths` are removed", t)
        cc = read("gates/check_contract.py")
        for name in ("_PY_READ_NAMES =", "_PY_READ_ATTRS =", "_R_READ =", "def computed_paths("):
            self.assertNotIn(name, cc)

    def test_role_docs_name_rc11_rules(self):                                            # rc10-fail
        ld = read("docs/roles/lead-designer.md")
        for phrase in ("file tracing", "trace-run", "`GATE_TABLE_<name>`", "`GATE_OUTPUT`", "`producer.reads`"):
            self.assertIn(phrase, ld)
        sa = read("docs/roles/sql-analyst.md")
        self.assertIn("declared as text but used as a number; declare it numeric", sa)
        self.assertIn("per column", sa)
        gr = read("docs/roles/gate-runner.md")
        self.assertIn("file tracing", gr)
        self.assertIn("If tracing is unavailable the check is refused", gr)


if __name__ == "__main__":
    unittest.main()
