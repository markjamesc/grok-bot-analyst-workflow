"""rc18 (review recheck v17, docs): the docs state the rc18 rules and known limits exactly.

- docs/gates.md lists the rc18 fixes (N1a, N1b, N2, N3, N4, (c)) and known limits; the rc17 known-limits section is
  marked superseded; the effects on existing shapes are reported (not widened);
- the rc18 known limits keep 4b, 4c (A2) and 4d, and state the mixed-output, literal-text and json_quote gaps;
- the SQL Analyst's rc9 quoted-number sentence is marked superseded (the v17 review's (c));
- the SQL Analyst role names the mixed rule and the number sites; the Lead Designer role names read content as a path,
  aliases, bindings, the environment-variable message and the missing-Rscript message;
- the rc18 sections name roles only.
Reads the repo docs only. Tests marked rc17-fail fail on rc17 (901f702) and pass on rc18."""
from __future__ import annotations

import os
import re
import unittest

from gates.tests.test_fix_v01_rc11_docs import read, section, REPO


class DocsAgreeRc18(unittest.TestCase):
    def test_gates_doc_lists_rc18_fixes_and_known_limits(self):                          # rc17-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc18)", g)
        self.assertIn("## Known limits (rc18)", g)
        self.assertIn("Superseded by the rc18 list below", section(g, "## Known limits (rc17)"))

    def test_rc18_fix_table_names_each_test_file_and_fix(self):                         # rc17-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc18)")
        for f in ("test_fix_v01_rc18_findings.py", "test_fix_v01_rc18_sql_sweep.py", "test_fix_v01_rc18_path_forms.py",
                  "test_fix_v01_rc18_docs.py"):
            self.assertIn(f, t)
            self.assertTrue(os.path.isfile(os.path.join(REPO, "gates", "tests", f)), f)
        for fix in ("N1a mixed results", "N1b number sites", "N2 read content as a path", "N3 bindings",
                    "N4 JSON types and messages", "(c) wordings"):
            self.assertIn(f"| {fix} |", t)
        for phrase in ("typed only when every branch agrees", "A `CAST` to a number or to text is the repair",
                       "`printf`/`format` number conversions", "A generated sweep", "handle or connection constructor",
                       "content another read call returns", "Every replacement or indirect assignment is a binding",
                       "`json_extract` and `->>` are mixed", "`json_quote` and every `jsonb_*` function are unknown",
                       "names the operand the check cannot type", "cannot be checked by R's parser"):
            self.assertIn(phrase, t)

    def test_effects_are_reported(self):                                                # rc17-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc18)")
        for phrase in ("Effects on existing shapes (reported, not widened)", "`coalesce(amount, '0') > 5`",
                       "`printf('%d', upper(code))`", "`json_object(...) = 'x'` now passes",
                       "`read.csv(readLines('cfg/current.txt'))`", "`p[[1]] <- ...`"):
            self.assertIn(phrase, t)

    def test_rc18_known_limits(self):                                                   # rc17-fail
        k = section(read("docs/gates.md"), "## Known limits (rc18)")
        for phrase in ("4b, 4c (A2) and 4d", "final output column", "`LIMIT upper('2')`",
                       "`json_quote` is kept unknown as ruled", "scope is still not tracked"):
            self.assertIn(phrase, k)

    def test_sql_analyst_rc9_sentence_superseded(self):                                 # rc17-fail
        s = read("docs/roles/sql-analyst.md")
        self.assertNotIn("A declared numeric column compares quoted numbers as numbers", s)
        self.assertIn("(rc9, superseded by rc17:", s)

    def test_role_docs_rc18(self):                                                      # rc17-fail
        s = read("docs/roles/sql-analyst.md")
        for phrase in ("rc18:", "can be text or a number", "`coalesce(amount, 0)`", "`printf('%d', upper(code))`",
                       "`json_extract()` is mixed", "`CAST(<operand> AS TEXT)`"):
            self.assertIn(phrase, s)
        d = read("docs/roles/lead-designer.md")
        for phrase in ("Read paths (rc18)", "Text returned by any other read", "`from pathlib import Path as P`",
                       "every replacement or indirect assignment is another binding", "`os.environ.get('REGION', ...)`",
                       "`GATE_RSCRIPT`"):
            self.assertIn(phrase, d)

    def test_rc18_docs_name_roles_only(self):                                           # rc17-fail
        g = read("docs/gates.md")
        t = section(g, "## Review fixes (release candidate rc18)") + section(g, "## Known limits (rc18)")
        t += "\n".join(l for l in read("docs/roles/sql-analyst.md").splitlines() + read("docs/roles/lead-designer.md").splitlines()
                       if "rc18" in l)
        self.assertTrue(t)
        self.assertIsNone(re.search(r"(?i)\b(codex|grok|claude|gpt|openai|anthropic|cursor)\b", t))


if __name__ == "__main__":
    unittest.main()
