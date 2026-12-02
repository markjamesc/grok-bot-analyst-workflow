"""rc12 (review recheck v11, docs): the docs state the rc12 rules and known limits exactly.

- docs/gates.md lists the rc12 fixes and the rc12 known limits, and the rc11 known-limits section is marked superseded;
- the rc12 known limits name the computed path on a branch the fixtures never take as a residual gap and the new
  fail-closed refusals;
- the Lead Designer role names dot folders, exact outputs, text_output_columns and literal paths; the SQL Analyst role the
  value check, the tree and both repairs; the Gate Runner role the exact output comparison.
Reads the repo docs only. Tests marked rc11-fail fail on rc11 (43ec493) and pass on rc12."""
from __future__ import annotations

import os
import unittest

from gates.tests.test_fix_v01_rc11_docs import read, section, REPO


class DocsAgreeRc12(unittest.TestCase):
    def test_gates_doc_lists_rc12_fixes_and_known_limits(self):                          # rc11-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc12)", g)
        self.assertIn("## Known limits (rc12)", g)
        self.assertIn("Superseded by the rc12 list below", section(g, "## Known limits (rc11)"))

    def test_rc12_known_limits(self):                                                   # rc11-fail
        k = section(read("docs/gates.md"), "## Known limits (rc12)")
        for phrase in ("declared fail-closed refusals", "residual gaps", "values look numeric",
                       "origin cannot be resolved", "a path computed at run time on a branch the fixtures never take",
                       "fixture-coverage requirement", "literal project path"):
            self.assertIn(phrase, k)

    def test_rc12_fix_table_names_each_test_file(self):                                 # rc11-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc12)")
        for f in ("test_fix_v01_rc12_sql_tree.py", "test_fix_v01_rc12_m6_dot_exact_literal.py", "test_fix_v01_rc12_docs.py"):
            self.assertIn(f, t)
            self.assertTrue(os.path.isfile(os.path.join(REPO, "gates/tests", f)), f)
        self.assertTrue(os.path.isfile(os.path.join(REPO, "gates/sql_tree.py")))

    def test_role_docs_name_rc12_rules(self):                                            # rc11-fail
        ld = read("docs/roles/lead-designer.md")
        for phrase in ("dot folders", "exactly as text", "`text_output_columns`", "UNSEEN"):
            self.assertIn(phrase, ld)
        sa = read("docs/roles/sql-analyst.md")
        for phrase in ("values look numeric; declare it numeric", "declare it numeric if it is a quantity",
                       "if it is a code, use it only as text", "CTE column lists", "`MIN`/`MAX`"):
            self.assertIn(phrase, sa)
        self.assertIn("exactly as text", read("docs/roles/gate-runner.md"))


if __name__ == "__main__":
    unittest.main()
