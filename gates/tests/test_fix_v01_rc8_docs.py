"""rc8 (review recheck v07, docs): the docs state the rc8 rules and known limits exactly.

- docs/gates.md lists the rc8 fixes and the rc8 known limits, and the rc7 known-limits section is marked superseded;
- the rc8 known limits classify the declaration duties as class b and the owner-escalation rule as a restriction;
- no operative doc still says an unrecognised bound always escalates while a number word is read (the rc7 claim);
- the SQL Analyst role says every fixture column is text unless declared `table.column`;
- the Lead Designer role names the folder-tree hash and `helper_roots`; the Parent role names the bound grammar.
Reads the repo docs only. Tests marked rc7-fail fail on rc7 (9fe3873) and pass on rc8."""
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


class DocsAgreeRc8(unittest.TestCase):
    def test_gates_doc_lists_rc8_fixes_and_known_limits(self):                           # rc7-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc8)", g)
        self.assertIn("## Known limits (rc8)", g)
        self.assertIn("Superseded by the rc8 list below", section(g, "## Known limits (rc7)"))

    def test_rc8_known_limits_state_classes(self):                                       # rc7-fail
        k = section(read("docs/gates.md"), "## Known limits (rc8)")
        self.assertIn("declaration duties (class b, a misdeclaration)", k)
        self.assertIn("forged records (class b, adversarial only)", k)
        self.assertIn("fail closed and never pass a wrong result", k)
        for phrase in ("Fixed bound grammar", "Undeclared numeric SQL columns", "Code outside the hashed locations",
                       "helper_roots", "numeric_columns"):
            self.assertIn(phrase, k)
        self.assertNotIn("pooled", k.lower())

    def test_role_docs_name_rc8_rules(self):                                             # rc7-fail
        self.assertIn('every fixture column is text unless the run lists it in `numeric_columns` as `"table.column"`',
                      read("docs/roles/sql-analyst.md"))
        ld = read("docs/roles/lead-designer.md")
        self.assertIn("folder tree", ld)
        self.assertIn("--helper-root", ld)
        self.assertIn("`N out of M` in digits", read("docs/roles/parent.md"))

    def test_rc8_fix_table_names_each_test_file(self):                                   # rc7-fail
        t = section(read("docs/gates.md"), "## Review fixes (release candidate rc8)")
        for f in ("test_fix_v01_rc8_b1_fixed_grammar.py", "test_fix_v01_rc8_sql_declared_types.py",
                  "test_fix_v01_rc8_m6_folder_hash.py", "test_fix_v01_rc8_docs.py"):
            self.assertIn(f, t)
            self.assertTrue(os.path.isfile(os.path.join(REPO, "gates/tests", f)), f)


if __name__ == "__main__":
    unittest.main()
