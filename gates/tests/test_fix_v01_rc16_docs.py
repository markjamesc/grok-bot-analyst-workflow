"""rc16 (review recheck v15, docs): the docs state the rc16 rules and known limits exactly.

- docs/gates.md lists the rc16 fixes and known limits; the rc15 known-limits section is marked superseded;
- the hashing wording matches the tracer: files opened for reading are hashed, a file opened write-only is not (the
  v15 review's (c) item: the docs said every opened file was hashed "written or read");
- the rc16 known limits keep 4b, 4c (A2) and 4d as structural limits and say what 4b still covers after N4;
- the SQL Analyst role names the quoted-literal repair and "not provably text"; the Lead Designer role names literal
  paths, declared files of any extension and unparseable helpers;
- the rc16 sections name roles only.
Reads the repo docs only. Tests marked rc15-fail fail on rc15 (9d5c851) and pass on rc16."""
from __future__ import annotations

import os
import re
import unittest

from gates.tests.test_fix_v01_rc11_docs import read, section, REPO


class DocsAgreeRc16(unittest.TestCase):
    def test_gates_doc_lists_rc16_fixes_and_known_limits(self):                          # rc15-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc16)", g)
        self.assertIn("## Known limits (rc16)", g)
        self.assertIn("Superseded by the rc16 list below", section(g, "## Known limits (rc15)"))

    def test_hashing_wording_matches_the_tracer(self):                                  # rc15-fail
        g = read("docs/gates.md")
        self.assertNotIn("is bound and hashed, written or read", g)
        self.assertIn("a file opened write-only is not hashed", g)
        self.assertIn("a file opened write-only is not", read("docs/roles/lead-designer.md"))

    def test_rc16_fix_table_names_each_test_file_and_fix(self):                         # rc15-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc16)")
        for f in ("test_fix_v01_rc16_findings.py", "test_fix_v01_rc16_sql_corpus.py", "test_fix_v01_rc16_path_forms.py",
                  "test_fix_v01_rc16_docs.py"):
            self.assertIn(f, t)
            self.assertTrue(os.path.isfile(os.path.join(REPO, "gates", "tests", f)), f)
        for fix in ("N1 total typing", "N2 brackets", "N3 write destination", "N4 unresolved paths", "N5 untyped files",
                    "N6 parse failures"):
            self.assertIn(f"| {fix} |", t)
        self.assertIn("Unknown counts as not text", t)

    def test_rc16_structural_limits(self):                                              # rc15-fail
        k = section(read("docs/gates.md"), "## Known limits (rc16)")
        for phrase in ("structural limits", "4b, a path computed at run time on a branch the fixtures never take",
                       "refuses every path-building call it cannot", "4c (A2), an honest but wrong explicit type",
                       "locked, trusted data dictionary", "Data Dictionary role", "future work",
                       "4d, mutable external inputs off the fixture path", "a file opened write-only is not hashed"):
            self.assertIn(phrase, k)

    def test_role_docs_rc16(self):                                                      # rc15-fail
        s = read("docs/roles/sql-analyst.md")
        for phrase in ("rc16:", "a quoted literal (`code = '10'`, not `code = 10`)", "not provably text"):
            self.assertIn(phrase, s)
        d = read("docs/roles/lead-designer.md")
        for phrase in ("Literal paths and declared files (rc16)", "string literals only", "whatever its extension",
                       "cannot be parsed is refused"):
            self.assertIn(phrase, d)

    def test_rc16_docs_name_roles_only(self):                                           # rc15-fail
        g = read("docs/gates.md")
        t = section(g, "## Review fixes (release candidate rc16)") + section(g, "## Known limits (rc16)")
        self.assertIsNone(re.search(r"(?i)\b(codex|grok|claude|gpt|openai|anthropic|cursor)\b", t))


if __name__ == "__main__":
    unittest.main()
