"""rc7 (review recheck v06, docs): the known-limits intro states each limit's class and effect; docs name the rc7 rules.

- docs/gates.md no longer says every non-forgery limit never passes a wrong result and escalates (the dependency and
  typing limits are declaration duties);
- docs/gates.md lists the rc7 fixes and rc7 known limits;
- no doc says a superseded draft is closed;
- the SQL Analyst role names `numeric_columns` and the {count, of} share measurement.
Reads the repo docs only. Tests marked rc6-fail fail on rc6 (417bf77) and pass on rc7."""
from __future__ import annotations

import glob
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OPERATIVE = ["docs/rules.md", "docs/stages.md", "docs/gates.md", "docs/handoff.md"] + \
    sorted(os.path.relpath(p, REPO) for p in glob.glob(os.path.join(REPO, "docs/roles/*.md")))
RC6_INTRO = ("These are logged, not fixed. The first two need forged records (adversarial only). The others are deliberate "
             "restrictions: they never pass a wrong result; the ruling is invalid and the limit escalates to the owner, whose "
             "captured decision then governs.")
RC6_DRAFT = "recorded that its child is stopped (a superseded draft was never sent and is closed)."


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
        return fh.read()


def blanket_restrictions(text):
    return [ln for ln in text.splitlines() if re.search(r"(?i)the others are deliberate restrictions: they never pass", ln)]


def draft_closed(text):
    return [ln for ln in text.splitlines() if re.search(r"(?i)superseded draft (was never sent and )?is closed", ln)]


class DocsAgreeRc7(unittest.TestCase):
    def test_known_limits_intro_states_each_class(self):                                 # rc6-fail
        g = read("docs/gates.md")
        self.assertEqual(blanket_restrictions(g), [])
        self.assertIn("declaration duties", g)

    def test_gates_doc_lists_rc7_fixes_and_known_limits(self):                           # rc6-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc7)", g)
        self.assertIn("## Known limits (rc7)", g)

    def test_no_doc_says_a_superseded_draft_is_closed(self):                             # rc6-fail
        hits = {rel: draft_closed(read(rel)) for rel in OPERATIVE}
        self.assertEqual({k: v for k, v in hits.items() if v}, {})

    def test_sql_analyst_role_names_rc7_rules(self):                                     # rc6-fail
        s = read("docs/roles/sql-analyst.md")
        self.assertIn("numeric_columns", s)
        self.assertIn('{"count": n, "of": d}', s)

    def test_detectors_flag_the_rc6_wording(self):
        self.assertTrue(blanket_restrictions(RC6_INTRO))
        self.assertTrue(draft_closed(RC6_DRAFT))


if __name__ == "__main__":
    unittest.main()
