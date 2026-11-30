"""rc15 (review recheck v14, docs): the docs state the rc15 rules and known limits exactly.

- docs/gates.md lists the rc15 fixes and known limits, and the rc14 known-limits section is marked superseded;
- the rc15 known limits keep 4b, 4c (A2) and 4d as structural limits, with the planned mitigation for 4c (a locked,
  trusted data dictionary maintained by the workflow's Data Dictionary role, future work);
- no doc still says replace() is refused; the SQL Analyst role names replace(), SELECT * and USING; the Lead Designer
  role names every table typed and settings files.
Reads the repo docs only. Tests marked rc14-fail fail on rc14 (dce140f) and pass on rc15."""
from __future__ import annotations

import os
import re
import unittest

from gates.tests.test_fix_v01_rc11_docs import read, section, REPO


class DocsAgreeRc15(unittest.TestCase):
    def test_gates_doc_lists_rc15_fixes_and_known_limits(self):                          # rc14-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc15)", g)
        self.assertIn("## Known limits (rc15)", g)
        self.assertIn("Superseded by the rc15 list below", section(g, "## Known limits (rc14)"))

    def test_rc15_structural_limits(self):                                              # rc14-fail
        k = section(read("docs/gates.md"), "## Known limits (rc15)")
        for phrase in ("structural limits", "4b, a path computed at run time on a branch the fixtures never take",
                       "4c (A2), an honest but wrong explicit type", "independent R-A/R-B builds",
                       "locked, trusted data dictionary", "Data Dictionary role", "future work",
                       "4d, mutable external inputs off the fixture path", "convert it to a declared fixtures CSV"):
            self.assertIn(phrase, k)

    def test_rc15_fix_table_names_each_test_file(self):                                 # rc14-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc15)")
        for f in ("test_fix_v01_rc15_findings.py", "test_fix_v01_rc15_sql_corpus.py", "test_fix_v01_rc15_path_forms.py",
                  "test_fix_v01_rc15_docs.py"):
            self.assertIn(f, t)
            self.assertTrue(os.path.isfile(os.path.join(REPO, "gates", "tests", f)), f)
        for fix in ("A1 every branch", "A2 `SELECT *` and join keys", "A3 brackets", "replace()", "A4 literal paths",
                    "A5 writes", "A6/A7 every table typed"):
            self.assertIn(f"| {fix} |", t)

    def test_no_doc_says_replace_is_refused(self):                                      # rc14-fail
        for p in ("docs/gates.md", "docs/roles/sql-analyst.md", "docs/roles/lead-designer.md", "docs/roles/gate-runner.md"):
            self.assertIsNone(re.search(r"(?i)replace\(\)`? stays refused", read(p)), p)

    def test_role_docs_rc15(self):                                                      # rc14-fail
        s = read("docs/roles/sql-analyst.md")
        for phrase in ("rc15: `replace()` is allowed", "`REPLACE INTO`", "instead of `SELECT *`", "`USING`/`NATURAL`"):
            self.assertIn(phrase, s)
        d = read("docs/roles/lead-designer.md")
        for phrase in ("Every table typed (rc15)", "convert it to a CSV under `fixtures/`", "settings file"):
            self.assertIn(phrase, d)

    def test_rc15_docs_name_roles_only(self):                                           # rc14-fail (needs the rc15 sections)
        g = read("docs/gates.md")
        t = section(g, "## Review fixes (release candidate rc15)") + section(g, "## Known limits (rc15)")
        self.assertIsNone(re.search(r"(?i)\b(codex|grok|claude|gpt|openai|anthropic|cursor)\b", t))


if __name__ == "__main__":
    unittest.main()
