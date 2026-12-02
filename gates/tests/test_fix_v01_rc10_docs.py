"""rc10 (review recheck v09, docs): the docs state the rc10 rules and known limits exactly.

- docs/gates.md lists the rc10 fixes and the rc10 known limits, and the rc9 known-limits section is marked superseded;
- the rc9 wording "even when the string is only a comment" is corrected (a '#' comment is ignored);
- the rc10 known limits separate declared fail-closed refusals from residual gaps, say computed paths are refused until
  producer.reads is declared, and call the unused-path-string refusal by design;
- the Lead Designer role names producer.reads and the input-folder rule; the SQL Analyst role names the per-column
  text_columns rule, case, and text functions.
Reads the repo docs only. Tests marked rc9-fail fail on rc9 (06c1492) and pass on rc10."""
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


class DocsAgreeRc10(unittest.TestCase):
    def test_gates_doc_lists_rc10_fixes_and_known_limits(self):                          # rc9-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc10)", g)
        self.assertIn("## Known limits (rc10)", g)
        self.assertIn("Superseded by the rc10 list below", section(g, "## Known limits (rc9)"))

    def test_comment_wording_is_fixed(self):                                             # rc9-fail
        k9 = section(read("docs/gates.md"), "## Known limits (rc9)")
        self.assertNotIn("even when the string is only a comment", k9)
        self.assertIn("a `#` comment is ignored", k9)

    def test_rc10_known_limits_separate_refusals_from_residual_gaps(self):              # rc9-fail
        k = section(read("docs/gates.md"), "## Known limits (rc10)")
        for phrase in ("declared fail-closed refusals", "residual gaps", "until `producer.reads` is declared",
                       "by design", "code or config under `fixtures/` or `data/`", "text function on an undeclared"):
            self.assertIn(phrase, k)
        self.assertNotIn("warning for computed", k)

    def test_role_docs_name_rc10_rules(self):                                            # rc9-fail
        ld = read("docs/roles/lead-designer.md")
        self.assertIn("`producer.reads`", ld)
        self.assertIn("only data tables (.csv, .tsv, .sqlite, .sqlite3, .db, .parquet) are inputs", ld)
        sa = read("docs/roles/sql-analyst.md")
        self.assertIn("`text_columns` acts only among the columns you declare", sa)
        self.assertIn("without regard to case", sa)
        self.assertIn("A text function", sa)

    def test_rc10_fix_table_names_each_test_file(self):                                  # rc9-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc10)")
        for f in ("test_fix_v01_rc10_m6_fail_closed.py", "test_fix_v01_rc10_sql_declared_per_column.py",
                  "test_fix_v01_rc10_docs.py"):
            self.assertIn(f, t)
            self.assertTrue(os.path.isfile(os.path.join(REPO, "gates/tests", f)), f)


if __name__ == "__main__":
    unittest.main()
