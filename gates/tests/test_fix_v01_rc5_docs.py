"""rc5 (review recheck v04, docs): the operative docs agree with the runner and the 2F exception.

- no role doc tells the Parent to mark supersession fields in the index (the runner's `prepare --supersedes` does);
- the G2F terms bullet in docs/gates.md names the within-conditions exception for partly/no terms;
- no doc says pre_fix_history is refused in any bound run (rc5: the ledger proof decides);
- docs/gates.md lists the rc5 fixes and the rc5 known limits.
The detectors are shown to flag the rc4 wording. Reads the repo docs only. Tests marked rc4-fail fail on rc4 (6e0f647)."""
from __future__ import annotations

import glob
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OPERATIVE = ["docs/rules.md", "docs/stages.md", "docs/gates.md", "docs/handoff.md"] + \
    sorted(os.path.relpath(p, REPO) for p in glob.glob(os.path.join(REPO, "docs/roles/*.md")))

RC4_PARENT_24 = "- When you replace a packet, mark the old index row `superseded_by`, `superseded_reason`, `superseded_at`. Do not edit or reseal it."
RC4_GATES_51 = ("- **G2F terms.** A question may list `terms` [{term, confirmed yes|partly|no, reason?}]. A term weaker than its "
                "question, or any partly/no term, needs an owner_decision.")
RC4_RUNNER_11 = ("A packet marked `pre_fix_history` is exempt from END_REPLY binding only if a ledger line names it before that "
                 "pin line, and never in a bound run.")


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
        return fh.read()


def parent_marks_supersession(text):
    return [ln for ln in text.splitlines() if "superseded_by" in ln and re.search(r"(?i)\bmark\b", ln)
            and not re.search(r"(?i)gate runner|--supersedes", ln)]


def g2f_terms_without_exception(text):
    return [ln for ln in text.splitlines() if "G2F terms" in ln and re.search(r"(?i)partly/no term", ln)
            and not re.search(r"(?i)within the conditional 2F ruling", ln)]


def bound_run_refusal(text):
    return [ln for ln in text.splitlines()
            if re.search(r"(?i)never in a bound run|only in a run not declared bound|never overrides a bound run", ln)]


class DocsAgreeRc5(unittest.TestCase):
    def test_no_role_doc_has_the_parent_mark_supersession(self):                          # rc4-fail
        self.assertEqual(parent_marks_supersession(read("docs/roles/parent.md")), [])

    def test_g2f_terms_bullet_names_the_within_conditions_exception(self):                # rc4-fail
        self.assertEqual(g2f_terms_without_exception(read("docs/gates.md")), [])
        self.assertIn("within the conditional 2F ruling", read("docs/gates.md"))

    def test_no_doc_refuses_pre_fix_history_in_every_bound_run(self):                     # rc4-fail
        hits = {rel: bound_run_refusal(read(rel)) for rel in OPERATIVE}
        self.assertEqual({k: v for k, v in hits.items() if v}, {})

    def test_gates_doc_lists_rc5_fixes_and_known_limits(self):                            # rc4-fail
        g = read("docs/gates.md")
        self.assertIn("## Review fixes (release candidate rc5)", g)
        self.assertIn("## Known limits (rc5)", g)

    def test_detectors_flag_the_rc4_wording(self):
        self.assertTrue(parent_marks_supersession(RC4_PARENT_24))
        self.assertTrue(g2f_terms_without_exception(RC4_GATES_51))
        self.assertTrue(bound_run_refusal(RC4_RUNNER_11))


if __name__ == "__main__":
    unittest.main()
