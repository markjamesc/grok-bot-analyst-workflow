"""rc22 (owner ruling of 2026-12-01, 02:27-02:35 CT, docs): the docs state the REFUSE / FLAG split, the flag close rule
and the Risk Reviewer's duty; the rc21 known limits are marked superseded; the rc22 sections name roles only.
Reads the repo docs only. Tests marked rc21-fail fail on rc21 (421a485) and pass on rc22."""
from __future__ import annotations

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def section(text, head):
    i = text.index(head)
    m = re.search(r"\n## ", text[i + len(head):])
    return text[i:i + len(head) + (m.start() if m else len(text))]


class Rc22Docs(unittest.TestCase):
    def test_gates_doc_has_the_split_and_known_limits(self):                              # rc21-fail
        g = read("docs/gates.md")
        self.assertIn("## REFUSE and FLAG (release candidate rc22)", g)
        self.assertIn("## Known limits (rc22)", g)
        self.assertIn("Superseded by the rc22 list below", section(g, "## Known limits (rc21)"))
        t = section(g, "## REFUSE and FLAG (release candidate rc22)")
        for phrase in ("Flag (Risk Reviewer must clear): FL-", "artifacts/flags/", "returned", "rc22_moved_to_flag.json",
                       "test_fix_v01_rc22_flags.py", "date(julianday(start_date) + duration)", "cfg$orders_path"):
            self.assertIn(phrase, t)

    def test_every_flag_code_in_the_code_is_documented(self):                             # rc21-fail
        t = section(read("docs/gates.md"), "## REFUSE and FLAG (release candidate rc22)")
        t += section(read("docs/gates.md"), "## rc23")
        codes = set(re.findall(r'flag\("([a-z-]+)"', read("gates/sql_tree.py")))
        codes |= set(re.findall(r'"([a-z]+(?:-[a-z]+)+)"\)', read("gates/path_literals.py").split("_PATH_FLAG_CODES", 1)[1].split("def ", 1)[0]))
        codes.add("unresolved-read-path")
        self.assertTrue(codes)
        self.assertEqual(sorted(c for c in codes if f"`{c}`" not in t), [])

    def test_risk_reviewer_clears_flags(self):                                            # rc21-fail
        r = read("docs/roles/risk-reviewer.md")
        for phrase in ("Gate flags (rc22)", "cleared", "returned", "with a reason", "artifacts/flags/flag_clearance_vNN.json",
                       "cannot close"):
            self.assertIn(phrase, r)

    def test_plain_style_rules(self):                                                     # rc21-fail
        s = read("docs/roles/sql-analyst.md")
        for phrase in ("rc22 (plain style)", "`ORDER BY amount`, not `ORDER BY 1`", "Risk Reviewer must clear every flag"):
            self.assertIn(phrase, s)
        l = read("docs/roles/lead-designer.md")
        for phrase in ("Read paths, plain style (rc22)", "cfg$orders_path", "Risk Reviewer must clear"):
            self.assertIn(phrase, l)
        self.assertIn("Gate flags (rc22)", read("docs/roles/gate-runner.md"))

    def test_rc22_docs_name_roles_only(self):                                             # rc21-fail
        g = read("docs/gates.md")
        t = section(g, "## REFUSE and FLAG (release candidate rc22)") + section(g, "## Known limits (rc22)")
        for word in ("Codex", "Claude", "GPT", "Grok", "Cursor"):
            self.assertNotIn(word, t)


if __name__ == "__main__":
    unittest.main()
