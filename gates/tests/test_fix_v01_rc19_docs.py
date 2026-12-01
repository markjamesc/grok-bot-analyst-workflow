"""rc19 (review recheck v18, docs): the docs state the rc19 rules and known limits exactly.

- docs/gates.md lists the rc19 fixes and known limits; the rc18 known-limits section is marked superseded; the effects
  on existing shapes are reported (not widened);
- the (c) wording: the rc18 limits no longer say derived text at a number site is repaired by a CAST; the real repairs
  (declare the column numeric, or keep text operations on text) are named;
- the SQL Analyst and Lead Designer roles carry rc19 bullets; the rc19 sections name roles only.
Reads the repo docs only. Tests marked rc18-fail fail on rc18 (07a9dc9) and pass on rc19."""
from __future__ import annotations

import os
import re
import unittest

from gates.tests.test_fix_v01_rc11_docs import read, section, REPO


class DocsAgreeRc19(unittest.TestCase):
    def test_gates_doc_lists_rc19_fixes_and_known_limits(self):                          # rc18-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc19)", g)
        self.assertIn("## Known limits (rc19)", g)
        self.assertIn("Superseded by the rc19 list below", section(g, "## Known limits (rc18)"))

    def test_rc19_fix_table(self):                                                      # rc18-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc19)")
        for f in ("test_fix_v01_rc19_findings.py", "test_fix_v01_rc19_sql_sweep.py", "test_fix_v01_rc19_path_forms.py",
                  "test_fix_v01_rc19_docs.py"):
            self.assertIn(f, t)
            self.assertTrue(os.path.isfile(os.path.join(REPO, "gates", "tests", f)), f)
        for fix in ("F5 JSON values", "Unknown next to a number", "F1 positional terms", "F1 alias and input",
                    "F2 date modifiers", "Quoted literal at a number site", "Aggregates over a literal",
                    "Deduplication sites", "F3 receivers", "F4 binding count", "(c) wording"):
            self.assertIn(f"| {fix} |", t)
        for phrase in ("`json_quote()` is typed as text", "write the column", "rename the alias", "`'unixepoch'`",
                       "write the number without quotes", "write `count(*)`", "`UNION ALL`", "match captures",
                       "exactly one binding", "`GATE_TABLE_<name>`/`GATE_OUTPUT`", "bind the path to its own name once"):
            self.assertIn(phrase, t)

    def test_effects_are_reported(self):                                                # rc18-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc19)")
        for phrase in ("Effects on existing shapes (reported, not widened)", "`count(1)`", "`ORDER BY 1`",
                       "`json_quote(amount) > 5`", "`rowid > 2` now passes"):
            self.assertIn(phrase, t)

    def test_c_wording_corrected(self):                                                 # rc18-fail
        k18 = section(read("docs/gates.md"), "## Known limits (rc18)")
        self.assertNotIn("(`CAST` it)", k18)
        k19 = section(read("docs/gates.md"), "## Known limits (rc19)")
        for k in (k18, k19):
            flat = " ".join(k.split())
            self.assertIn("declare the column numeric if it holds a quantity", flat)
            self.assertIn("keep text operations on text", flat)
        self.assertIn("4b, 4c (A2) and 4d", k19)

    def test_role_docs_rc19(self):                                                      # rc18-fail
        s = read("docs/roles/sql-analyst.md")
        for phrase in ("rc19:", "`ORDER BY 1` is refused", "`AS code_out`", "`'unixepoch'`", "`count(*)`",
                       "`json_quote()` is text", "keep text operations on text"):
            self.assertIn(phrase, s)
        d = read("docs/roles/lead-designer.md")
        for phrase in ("Read paths (rc19)", "exactly one binding", "match captures", "`for (p in ...)`", "`cfg$path`"):
            self.assertIn(phrase, d)

    def test_rc19_docs_name_roles_only(self):                                           # rc18-fail
        g = read("docs/gates.md")
        t = section(g, "## Review fixes (release candidate rc19)") + section(g, "## Known limits (rc19)")
        t += "\n".join(l for l in read("docs/roles/sql-analyst.md").splitlines() + read("docs/roles/lead-designer.md").splitlines()
                       if "rc19" in l)
        self.assertTrue(t)
        self.assertIsNone(re.search(r"(?i)\b(codex|grok|claude|gpt|openai|anthropic|cursor)\b", t))


if __name__ == "__main__":
    unittest.main()
