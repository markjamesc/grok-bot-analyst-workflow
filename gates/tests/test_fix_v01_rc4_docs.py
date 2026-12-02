"""rc4 (review recheck v03r2, M10 residual): the operative docs agree with the lock split and the runner.

- no operative doc lists an "owner hash approval" (or owner design approval) as a G3 requirement;
- the Stage 3 lock precheck is timed against the Stage 3 technical lock, not only against an owner approval;
- no Parent duty in docs/handoff.md has the Parent keep the packet index, the clerical ledger lines or supersession by
  hand (the runner does);
- the 2F owner touchpoint in docs/stages.md names the within-conditions exception;
- no doc says send-record refuses a used output directory (rc4: prepare only).
The detectors are shown to flag the rc3 wording. Reads the repo docs only. Tests marked rc3-fail fail on rc3 (5cc198a)."""
from __future__ import annotations

import glob
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OPERATIVE = ["docs/rules.md", "docs/stages.md", "docs/gates.md", "docs/handoff.md"] + \
    sorted(os.path.relpath(p, REPO) for p in glob.glob(os.path.join(REPO, "docs/roles/*.md")))

RC3_GATES_14 = "| G3 | Design lock | Python (this repo) | Gate Runner | — | Required fields, review coverage, G3S and G3K PASS, owner hash approval; every field |"
RC3_HANDOFF_46 = ("- List every packet in `artifacts/packets/index.json` (id, path, status draft/sent/answered, sealed sha256, and "
                  "the sealed reply once answered) and have the Gate Runner run G0 before each send and after each capture.")
RC3_HANDOFF_49 = "- Record send time, the packet hash, and the captured reply hash in the run ledger."
RC3_HANDOFF_53 = ("- When a packet is replaced (for example a sent packet that failed G0), mark the old row in "
                  "`artifacts/packets/index.json` with `superseded_by` (the newer packet id).")
RC3_STAGES_27 = "| 2→3 Feasibility | SQL Analyst | Risk Reviewer | G2F feasibility | Only on `partly` / `no` |"


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
        return fh.read()


def owner_hash_approval_required(text):
    return [ln for ln in text.splitlines()
            if re.search(r"(?i)\bowner\s+(hash|design)\s+approval\b", ln) and not re.search(r"(?i)\boptional\b|\bno routine\b", ln)]


def parent_clerical(section):
    """Parent-duty bullets that have the Parent keep the index, clerical ledger lines or supersession by hand."""
    out = []
    for ln in section.splitlines():
        if not ln.lstrip().startswith("- "):
            continue
        clerical = re.search(r"(?i)index\.json|run ledger|superseded_by", ln)
        by_runner = re.search(r"(?i)\b(runner|Gate Runner)('s)?\b[^.;]{0,80}\b(lists|records|marks|keeps|writes)\b|\bnever edit", ln)
        if clerical and re.match(r"\s*-\s*(List|Record|Mark|Write|Update|Keep)\b", ln) and not by_runner:
            out.append(ln)
        elif clerical and re.search(r"(?i)\b(mark|record|list)\s+the\s+old\s+row|\brecord send time\b", ln) and not by_runner:
            out.append(ln)
    return out


def parent_duties(text):
    m = re.search(r"## Parent duties\n(.*?)(\n## |\Z)", text, re.S)
    return m.group(1) if m else ""


def stage2f_row_ok(text):
    rows = [ln for ln in text.splitlines() if re.match(r"\|\s*2→3 Feasibility\s*\|", ln)]
    return bool(rows) and all(re.search(r"(?i)within|condition", r.strip().strip("|").split("|")[-1]) for r in rows)


class DocsAgree(unittest.TestCase):
    def test_detectors_flag_the_rc3_wording(self):
        self.assertTrue(owner_hash_approval_required(RC3_GATES_14))
        self.assertTrue(parent_clerical(RC3_HANDOFF_46))
        self.assertTrue(parent_clerical(RC3_HANDOFF_49))
        self.assertTrue(parent_clerical(RC3_HANDOFF_53))
        self.assertFalse(stage2f_row_ok(RC3_STAGES_27))

    def test_no_doc_requires_an_owner_hash_approval_for_g3(self):                         # rc3-fail
        bad = [(rel, ln[:120]) for rel in OPERATIVE for ln in owner_hash_approval_required(read(rel))]
        self.assertEqual(bad, [])

    def test_lock_precheck_is_timed_against_the_technical_lock(self):                     # rc3-fail
        bullet = [ln for ln in read("docs/gates.md").splitlines() if ln.startswith("- **Lock precheck before any Stage 3 card")]
        self.assertEqual(len(bullet), 1)
        self.assertIn("no later than the Stage 3 technical lock", bullet[0])

    def test_parent_duties_keep_no_clerical_record_by_hand(self):                          # rc3-fail
        self.assertEqual(parent_clerical(parent_duties(read("docs/handoff.md"))), [])

    def test_stage2f_touchpoint_names_the_within_conditions_exception(self):              # rc3-fail
        self.assertTrue(stage2f_row_ok(read("docs/stages.md")))

    def test_no_doc_says_send_record_refuses_a_used_output_directory(self):               # rc3-fail
        bad = [(rel, ln[:120]) for rel in OPERATIVE for ln in read(rel).splitlines()
               if re.search(r"(?i)prepare`?\s+and\s+`?send-record`?\s+refuse", ln)]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
