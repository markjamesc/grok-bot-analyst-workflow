"""rc9 (review recheck v08, docs): the docs state the rc9 rules and known limits exactly.

- docs/gates.md lists the rc9 fixes and the rc9 known limits, and the rc8 known-limits section is marked superseded;
- the rc9 known limits name the residual gaps plainly (computed paths; a quantity listed in text_columns with two
  spellings) instead of classing every misdeclaration as class b;
- the rc8 claim that equality always reads the same both ways is qualified;
- the SQL Analyst role names the text_columns exemption; the Lead Designer role names the full-folder hash and refusal.
Reads the repo docs only. Tests marked rc8-fail fail on rc8 (c46fd7f) and pass on rc9."""
from __future__ import annotations

import os
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
        return fh.read()


def section(text, heading):
    i = text.index(heading)
    j = text.find("\n## ", i + len(heading))
    return text[i:j if j >= 0 else len(text)]


class DocsAgreeRc9(unittest.TestCase):
    def test_gates_doc_lists_rc9_fixes_and_known_limits(self):                           # rc8-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc9)", g)
        self.assertIn("## Known limits (rc9)", g)
        self.assertIn("Superseded by the rc9 list below", section(g, "## Known limits (rc8)"))

    def test_rc9_known_limits_name_residual_gaps(self):                                  # rc8-fail
        k = section(read("docs/gates.md"), "## Known limits (rc9)")
        for phrase in ("residual gaps", "computed", "text_columns", "fail closed and never pass a wrong result",
                       "forged records (class b, adversarial only)", "Two spellings of one number"):
            self.assertIn(phrase, k)
        self.assertNotIn("declaration duties (class b, a misdeclaration)", k)

    def test_equality_claim_is_qualified(self):                                          # rc8-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc8)")
        self.assertIn("rc9: equality agrees only while each number has one spelling", t)

    def test_role_docs_name_rc9_rules(self):                                             # rc8-fail
        sa = read("docs/roles/sql-analyst.md")
        self.assertIn("list those columns in `text_columns`", sa)
        self.assertIn("never use it for a quantity", sa)
        ld = read("docs/roles/lead-designer.md")
        self.assertIn("every file (code and data) under the producer's folder tree and under `helper_roots` is hashed", ld)
        self.assertIn("makes the check fail until you declare it", ld)

    def test_rc9_fix_table_names_each_test_file(self):                                   # rc8-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc9)")
        for f in ("test_fix_v01_rc9_sql_probe_exactness.py", "test_fix_v01_rc9_m6_declared_or_refused.py",
                  "test_fix_v01_rc9_docs.py"):
            self.assertIn(f, t)
            self.assertTrue(os.path.isfile(os.path.join(REPO, "gates/tests", f)), f)


if __name__ == "__main__":
    unittest.main()
