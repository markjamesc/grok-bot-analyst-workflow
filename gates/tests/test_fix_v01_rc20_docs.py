"""rc20 (review recheck v19, docs): the docs state the rc20 rules and known limits exactly.

- docs/gates.md lists the rc20 fixes and known limits; the rc19 known-limits section is marked superseded; the effects
  on existing shapes are reported (not widened);
- the rc20 limits keep 4b, 4c (A2) and 4d and drop the literal-text-at-a-number-site gap (now refused);
- the SQL Analyst and Lead Designer roles carry rc20 bullets; the rc20 sections name roles only.
Reads the repo docs only. Tests marked rc19-fail fail on rc19 (3d16655) and pass on rc20."""
from __future__ import annotations

import os
import re
import unittest

from gates.tests.test_fix_v01_rc11_docs import read, section, REPO


class DocsAgreeRc20(unittest.TestCase):
    def test_gates_doc_lists_rc20_fixes_and_known_limits(self):                          # rc19-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc20)", g)
        self.assertIn("## Known limits (rc20)", g)
        self.assertIn("Superseded by the rc20 list below", section(g, "## Known limits (rc19)"))

    def test_rc20_fix_table(self):                                                      # rc19-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc20)")
        for f in ("test_fix_v01_rc20_findings.py", "test_fix_v01_rc20_sql_sweep.py", "test_fix_v01_rc20_path_forms.py",
                  "test_fix_v01_rc20_docs.py"):
            self.assertIn(f, t)
            self.assertTrue(os.path.isfile(os.path.join(REPO, "gates", "tests", f)), f)
        for fix in ("N1 constant terms", "N1 COLLATE", "N4 column-free values", "N5 date repairs", "N2 open receivers",
                    "N3 indirect binders", "(c) indirect advice"):
            self.assertIn(f"| {fix} |", t)
        for phrase in ("names no column", "`lower(code) AS code_k`", "`CAST(NULL AS ...)` excepted",
                       "`strftime` format kept", "runs every named repair in SQLite", "archive handle",
                       "write the literal path in the read itself", "Nothing is loosened"):
            self.assertIn(phrase, t)

    def test_effects_are_reported(self):                                                # rc19-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc20)")
        for phrase in ("Effects on existing shapes (reported, not widened)", "`ORDER BY random()`", "every `COLLATE`",
                       "`CAST('5' AS REAL)`", "`sum(-1)`"):
            self.assertIn(phrase, t)

    def test_rc20_known_limits(self):                                                   # rc19-fail
        k = section(read("docs/gates.md"), "## Known limits (rc20)")
        for phrase in ("4b", "4c (A2)", "4d", "final output column", "scope is still not tracked", "right assignment"):
            self.assertIn(phrase, k)
        self.assertNotIn("LIMIT upper('2')", k)

    def test_role_docs_rc20(self):                                                      # rc19-fail
        s = read("docs/roles/sql-analyst.md")
        for phrase in ("rc20:", "`ORDER BY +1`", "`COLLATE` is refused everywhere", "`CAST(NULL AS REAL)` is allowed",
                       "strftime('%Y', 2440587.5 + (seconds) / 86400.0)"):
            self.assertIn(phrase, s)
        d = read("docs/roles/lead-designer.md")
        for phrase in ("Read paths (rc20)", "`cfg.path.open()`", "archive handle", "write the literal path in the read itself"):
            self.assertIn(phrase, d)

    def test_rc20_docs_name_roles_only(self):                                           # rc19-fail
        g = read("docs/gates.md")
        t = section(g, "## Review fixes (release candidate rc20)") + section(g, "## Known limits (rc20)")
        t += "\n".join(l for l in read("docs/roles/sql-analyst.md").splitlines() + read("docs/roles/lead-designer.md").splitlines()
                       if "rc20" in l)
        self.assertTrue(t)
        self.assertIsNone(re.search(r"(?i)\b(codex|grok|claude|gpt|openai|anthropic|cursor)\b", t))


if __name__ == "__main__":
    unittest.main()
