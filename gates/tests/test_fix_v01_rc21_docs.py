"""rc21 (review recheck v20, docs): the docs state the rc21 rules and known limits exactly.

- docs/gates.md lists the rc21 fixes, the effects on existing shapes and the rc21 known limits; the rc20 known-limits
  section is marked superseded;
- the SQL Analyst and Lead Designer roles carry rc21 bullets; the rc21 sections name roles only.
Reads the repo docs only. Tests marked rc20-fail fail on rc20 (00dd6f1) and pass on rc21."""
from __future__ import annotations

import os
import re
import unittest

from gates.tests.test_fix_v01_rc11_docs import read, section, REPO


class DocsAgreeRc21(unittest.TestCase):
    def test_gates_doc_lists_rc21_fixes_and_known_limits(self):                          # rc20-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc21)", g)
        self.assertIn("## Known limits (rc21)", g)
        self.assertIn("Superseded by the rc21 list below", section(g, "## Known limits (rc20)"))

    def test_rc21_fix_table(self):                                                      # rc20-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc21)")
        for f in ("test_fix_v01_rc21_findings.py", "test_fix_v01_rc21_sql_sweep.py", "test_fix_v01_rc21_path_forms.py",
                  "test_fix_v01_rc21_docs.py"):
            self.assertIn(f, t)
            self.assertTrue(os.path.isfile(os.path.join(REPO, "gates", "tests", f)), f)
        for fix in ("A1 value positions", "A4 date repairs from exact text", "A5 uncorrelated terms",
                    "A5 alias clash in CASE arms", "A6 COLLATE repairs", "A2 R connections", "A3 tar handles",
                    "(c) list-element advice"):
            self.assertIn(f"| {fix} |", t)
        for phrase in ("applying the repair", "`THEN amount`", "copied exactly as written", "qualify the outer column",
                       "`rtrim()`", "delete it", "`lower(code \\|\\| id)`", "`extractfile`", "Nothing is loosened",
                       "Effects on existing shapes (reported, not widened)"):
            self.assertIn(phrase, t)

    def test_rc21_known_limits(self):                                                   # rc20-fail
        k = section(read("docs/gates.md"), "## Known limits (rc21)")
        for phrase in ("4b", "4c (A2)", "4d", "odd attack forms", "scope not tracked"):
            self.assertIn(phrase, k)

    def test_role_docs_rc21(self):                                                      # rc20-fail
        s = read("docs/roles/sql-analyst.md")
        for phrase in ("rc21:", "`THEN amount`, not `THEN 'amount'`", "`o.id`, not `id`", "`COLLATE BINARY`: delete it",
                       "name it in a CTE first"):
            self.assertIn(phrase, s)
        d = read("docs/roles/lead-designer.md")
        for phrase in ("Read paths (rc21)", "`gzfile()`", "`readLines(file('cfg/base.txt'))`", "`extractfile`"):
            self.assertIn(phrase, d)

    def test_rc21_docs_name_roles_only(self):                                           # rc20-fail
        g = read("docs/gates.md")
        t = section(g, "## Review fixes (release candidate rc21)") + section(g, "## Known limits (rc21)")
        t += "\n".join(l for l in read("docs/roles/sql-analyst.md").splitlines() + read("docs/roles/lead-designer.md").splitlines()
                       if "rc21" in l)
        self.assertTrue(t)
        self.assertIsNone(re.search(r"(?i)\b(codex|grok|claude|gpt|openai|anthropic|cursor)\b", t))


if __name__ == "__main__":
    unittest.main()
