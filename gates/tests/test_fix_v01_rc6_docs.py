"""rc6 (review recheck v05, docs): the known-limits intro is accurate and the operative docs name the rc6 rules.

- docs/gates.md no longer calls every known limit "forged records or deliberate tampering" (the natural-language and
  bare-measure limits are deliberate restrictions that escalate);
- docs/gates.md lists the rc6 fixes and rc6 known limits;
- no doc says the packet being superseded releases its output directory;
- the Gate Runner role names `child-stopped`, the Lead Designer role the dependency closure, the SQL Analyst role
  `text_columns`.
Reads the repo docs only. Tests marked rc5-fail fail on rc5 (5ad97c3) and pass on rc6."""
from __future__ import annotations

import glob
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OPERATIVE = ["docs/rules.md", "docs/stages.md", "docs/gates.md", "docs/handoff.md"] + \
    sorted(os.path.relpath(p, REPO) for p in glob.glob(os.path.join(REPO, "docs/roles/*.md")))
RC5_GATES_126 = "These are logged, not fixed, under the review stopping rule (they need forged records or deliberate tampering)."
RC5_HANDOFF = "(rc5: one directory per live packet; the packet being superseded releases its directory)."


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
        return fh.read()


def blanket_forged(text):
    return [ln for ln in text.splitlines() if re.search(r"(?i)they need forged records or deliberate tampering", ln)]


def superseded_releases(text):
    return [ln for ln in text.splitlines()
            if re.search(r"(?i)(packet being superseded|superseded packet) releases its directory", ln)
            and not re.search(r"(?i)rc6 reverses|rc5 let", ln)]


class DocsAgreeRc6(unittest.TestCase):
    def test_known_limits_intro_is_accurate(self):                                       # rc5-fail
        g = read("docs/gates.md")
        self.assertEqual(blanket_forged(g), [])
        self.assertIn("deliberate restrictions", g)

    def test_gates_doc_lists_rc6_fixes_and_known_limits(self):                           # rc5-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc6)", g)
        self.assertIn("## Known limits (rc6)", g)

    def test_no_doc_lets_a_superseded_packet_release_its_directory(self):                # rc5-fail
        hits = {rel: superseded_releases(read(rel)) for rel in OPERATIVE}
        self.assertEqual({k: v for k, v in hits.items() if v}, {})

    def test_role_docs_name_the_rc6_rules(self):                                         # rc5-fail
        self.assertIn("gates.handoff child-stopped", read("docs/roles/gate-runner.md"))
        self.assertIn("gates.check_contract closure", read("docs/roles/lead-designer.md"))
        self.assertIn("text_columns", read("docs/roles/sql-analyst.md"))

    def test_detectors_flag_the_rc5_wording(self):
        self.assertTrue(blanket_forged(RC5_GATES_126))
        self.assertTrue(superseded_releases(RC5_HANDOFF))


if __name__ == "__main__":
    unittest.main()
