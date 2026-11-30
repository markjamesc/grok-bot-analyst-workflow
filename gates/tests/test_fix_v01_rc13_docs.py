"""rc13 (review recheck v12, docs): the docs state the rc13 rules and known limits exactly.

- docs/gates.md lists the rc13 fixes and known limits, and the rc12 known-limits section is marked superseded;
- the rc13 known limits name the mis-declaration limit and its mitigation, the computed path on an untaken branch,
  mutable external inputs, and views/system tables as a refusal with the repair "materialise it as a fixture table";
- the SQL Analyst and Lead Designer roles declare every column's type; the Gate Runner role names the refusal.
Reads the repo docs only. Tests marked rc12-fail fail on rc12 (842495e) and pass on rc13."""
from __future__ import annotations

import os
import unittest

from gates.tests.test_fix_v01_rc11_docs import read, section, REPO


class DocsAgreeRc13(unittest.TestCase):
    def test_gates_doc_lists_rc13_fixes_and_known_limits(self):                          # rc12-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc13)", g)
        self.assertIn("## Known limits (rc13)", g)
        self.assertIn("Superseded by the rc13 list below", section(g, "## Known limits (rc12)"))

    def test_rc13_known_limits(self):                                                   # rc12-fail
        k = section(read("docs/gates.md"), "## Known limits (rc13)")
        for phrase in ("without a declared type", "mis-declaration", "independent R-A/R-B builds",
                       "SQL Analyst's independent query", "a path computed at run time on a branch the fixtures never take",
                       "mutable external inputs off the fixture path", "materialise it as a fixture table"):
            self.assertIn(phrase, k)

    def test_rc13_fix_table_names_each_test_file(self):                                 # rc12-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc13)")
        for f in ("test_fix_v01_rc13_sql_explicit_types.py", "test_fix_v01_rc13_m6_types_literals.py",
                  "test_fix_v01_rc13_docs.py"):
            self.assertIn(f, t)
            self.assertTrue(os.path.isfile(os.path.join(REPO, "gates/tests", f)), f)

    def test_role_docs_declare_every_column_type(self):                                  # rc12-fail
        self.assertIn("declare the type of every column", read("docs/roles/sql-analyst.md"))
        self.assertIn("Declare every column's type", read("docs/roles/lead-designer.md"))
        self.assertIn("no declared type", read("docs/roles/gate-runner.md"))


if __name__ == "__main__":
    unittest.main()
