"""rc14 (review recheck v13, docs): the docs state the rc14 rules and known limits exactly.

- docs/gates.md lists the rc14 fixes and known limits, and the rc13 known-limits section is marked superseded;
- the rc14 known limits list 4b, 4c (A2) and 4d as structural limits, with the planned mitigation for 4c: a locked,
  trusted data dictionary maintained by the workflow's Data Dictionary role as the type source (future work);
- the Lead Designer reads every table through the run's tables; the SQL Analyst role names the number-column equality rule.
Reads the repo docs only. Tests marked rc13-fail fail on rc13 (78674f1) and pass on rc14."""
from __future__ import annotations

import os
import re
import unittest

from gates.tests.test_fix_v01_rc11_docs import read, section, REPO


class DocsAgreeRc14(unittest.TestCase):
    def test_gates_doc_lists_rc14_fixes_and_known_limits(self):                          # rc13-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc14)", g)
        self.assertIn("## Known limits (rc14)", g)
        self.assertIn("Superseded by the rc14 list below", section(g, "## Known limits (rc13)"))

    def test_rc14_structural_limits(self):                                              # rc13-fail
        k = section(read("docs/gates.md"), "## Known limits (rc14)")
        for phrase in ("structural limits", "4b, a path computed at run time on a branch the fixtures never take",
                       "4c (A2), an honest but wrong explicit type", "independent R-A/R-B builds",
                       "locked, trusted data dictionary", "Data Dictionary role", "future work",
                       "4d, mutable external inputs off the fixture path", "not one of the run's tables"):
            self.assertIn(phrase, k)

    def test_rc14_fix_table_names_each_test_file(self):                                 # rc13-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc14)")
        for f in ("test_fix_v01_rc14_findings.py", "test_fix_v01_rc14_sql_corpus.py", "test_fix_v01_rc14_read_sweep.py",
                  "test_fix_v01_rc14_docs.py"):
            self.assertIn(f, t)
            self.assertTrue(os.path.isfile(os.path.join(REPO, "gates", "tests", f)), f)

    def test_role_docs_rc14(self):                                                      # rc13-fail
        self.assertIn("Every table declared (rc14)", read("docs/roles/lead-designer.md"))
        self.assertIn("equality or `IN` with a number column", read("docs/roles/sql-analyst.md"))

    def test_rc14_docs_name_roles_only(self):                                           # rc13-fail (needs the rc14 sections)
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc14)") + \
            section(read("docs/gates.md"), "## Known limits (rc14)")
        self.assertIsNone(re.search(r"(?i)\b(codex|grok|claude|gpt|openai|anthropic|cursor)\b", t))


if __name__ == "__main__":
    unittest.main()
