"""rc17 (review recheck v16, docs): the docs state the rc17 rules and known limits exactly.

- docs/gates.md lists the rc17 fixes (F1-F5) and known limits; the rc16 known-limits section is marked superseded;
- the allow-list effects on existing shapes are reported in the rc17 section (a quoted number against a number column,
  a system or temporary file read, a path from the GATE_TABLES map);
- the Lead Designer's rc15 bullet no longer says every opened file is hashed "written or read" (the v16 review's (c));
- the rc17 known limits keep 4b, 4c (A2) and 4d as structural limits and say what 4b covers after the read-call lists;
- the SQL Analyst role names the same-type rule and the unquoted-number repair; the Lead Designer role names the
  read-path allow-list, "hashed but not declared" and R's own parser;
- the rc17 sections name roles only.
Reads the repo docs only. Tests marked rc16-fail fail on rc16 (9e00d9c) and pass on rc17."""
from __future__ import annotations

import os
import re
import unittest

from gates.tests.test_fix_v01_rc11_docs import read, section, REPO


class DocsAgreeRc17(unittest.TestCase):
    def test_gates_doc_lists_rc17_fixes_and_known_limits(self):                          # rc16-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc17)", g)
        self.assertIn("## Known limits (rc17)", g)
        self.assertIn("Superseded by the rc17 list below", section(g, "## Known limits (rc16)"))

    def test_rc17_fix_table_names_each_test_file_and_fix(self):                         # rc16-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc17)")
        for f in ("test_fix_v01_rc17_findings.py", "test_fix_v01_rc17_sql_corpus.py", "test_fix_v01_rc17_path_forms.py",
                  "test_fix_v01_rc17_docs.py"):
            self.assertIn(f, t)
            self.assertTrue(os.path.isfile(os.path.join(REPO, "gates", "tests", f)), f)
        for fix in ("F1 same-type rule", "F2 read-call allow-list", "F3 hashed is not declared", "F4 R parser",
                    "F5 messages"):
            self.assertIn(f"| {fix} |", t)
        for phrase in ("FUNC_TYPES", "A function not in the table is unknown", "derived-text flag",
                       "Only the path argument of a known read call is judged", "GATE_ROOT", "parse(file =)"):
            self.assertIn(phrase, t)

    def test_allow_list_effects_are_reported(self):                                     # rc16-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc17)")
        for phrase in ("Allow-list effects on existing shapes (reported, not widened)", "`amount = '5.0'`",
                       "open('/etc/hostname')", "open(f.name)", "GATE_TABLES"):
            self.assertIn(phrase, t)

    def test_lead_designer_hashing_wording(self):                                       # rc16-fail
        d = read("docs/roles/lead-designer.md")
        self.assertNotIn("Every file the runs open is hashed, written or read", d)
        self.assertIn("Every file the runs open for reading is hashed (a file opened write-only is not)", d)

    def test_rc17_structural_limits(self):                                              # rc16-fail
        k = section(read("docs/gates.md"), "## Known limits (rc17)")
        for phrase in ("structural limits", "4b, a file opened at run time on a branch the fixtures never take",
                       "not on the read-call lists", "A known read call's path is judged on every branch",
                       "4c (A2), an honest but wrong explicit type", "locked, trusted data dictionary",
                       "Data Dictionary role", "future work", "4d, mutable external inputs off the fixture path",
                       "a file opened write-only is not hashed", "assigns it exactly once"):
            self.assertIn(phrase, k)

    def test_role_docs_rc17(self):                                                      # rc16-fail
        s = read("docs/roles/sql-analyst.md")
        for phrase in ("rc17:", "provably the same type", "`amount = 5.0`, not `amount = '5.0'`", "`upper(code) > 10`"):
            self.assertIn(phrase, s)
        d = read("docs/roles/lead-designer.md")
        for phrase in ("Read paths from an allow-list (rc17", "GATE_TABLE_<name>", "hashed but not declared",
                       "R's own parser", "`f'{n} rows/sec'` is fine"):
            self.assertIn(phrase, d)

    def test_rc17_docs_name_roles_only(self):                                           # rc16-fail
        g = read("docs/gates.md")
        t = section(g, "## Review fixes (release candidate rc17)") + section(g, "## Known limits (rc17)")
        self.assertTrue(t)
        self.assertIsNone(re.search(r"(?i)\b(codex|grok|claude|gpt|openai|anthropic|cursor)\b", t))


if __name__ == "__main__":
    unittest.main()
