"""rc3 review M10: the docs test fails on contradicting text, not only on missing prohibitions.

- no sentence in the Parent's role doc tells the Parent to run or rerun a gate (a gate run there is always the Gate
  Runner's);
- no operative doc says the owner approves the Stage 3 design or its hash (Stage 3 is a technical lock; an owner approval
  is optional);
- the detectors themselves flag the rc2 wording (parent.md:33 "run G3S again", stages.md:28 "Approve the exact design
  hash"), so the test is shown to fail on contradicting text.
Reads the repo docs only. Every test marked rc2-fail fails on rc2 (f5c2108) and passes on rc3."""
from __future__ import annotations

import glob
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OPERATIVE = ["docs/rules.md", "docs/stages.md", "docs/gates.md", "docs/handoff.md"] + \
    sorted(os.path.relpath(p, REPO) for p in glob.glob(os.path.join(REPO, "docs/roles/*.md")))

RUN_GATE = re.compile(r"\b(?i:re-?run|run)\b[^.;]{0,40}?\b(G[0-9][A-Za-z0-9]*|gates?\b|python3 -m gates\.(run|readiness|lockprecheck|techlock))")
OWNER_S3 = [re.compile(r"(?i)approve[sd]?\s+the\s+(exact\s+)?design(\s+hash)?"),
            re.compile(r"(?i)\bowner\b[^.|]{0,60}\b(approves?|locks?)\b[^.|]{0,40}\b(stage 3|design hash)"),
            re.compile(r"(?i)\bstage 3\b[^.|]{0,40}\bowner (approves|locks)\b")]

RC2_PARENT_33 = ("- Bind Stage 4 to the snapshot G3S checked: the G3S manifest names the frozen snapshot (`id`, `sha256`), and "
                 "`artifacts/stage4/outputs.json` names the snapshot Stage 4 ran on. If the snapshot changes, run G3S again on "
                 "the new one before Stage 4.")
RC2_STAGES_28 = ("| 3 Design | Lead Designer; SQL Analyst (source gates) | Second Designer (independent design, then compare), Risk "
                 "Reviewer (red-team and source-gate review) | G3S SQL source gates, G3K early key/count checks, G3 design lock | "
                 "Approve the exact design hash |")


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
        return fh.read()


def sentences(text):
    for i, line in enumerate(text.splitlines(), 1):
        for s in re.split(r"(?<=[.;])\s+", line):
            yield i, s


def parent_runs_a_gate(text):
    """Sentences where the Parent is told to run a gate itself (no Gate Runner named in the same sentence)."""
    return [(i, s) for i, s in sentences(text) if RUN_GATE.search(s) and "Gate Runner" not in s
            and not re.search(r"(?i)\b(never|no|not|don't|do not)\b[^.;]{0,30}\brun|\brun (no|none of the)\b", s)]


def owner_approves_stage3(text):
    out = []
    for i, s in sentences(text):
        if any(p.search(s) for p in OWNER_S3) and not re.search(r"(?i)\boptional\b|\bno (routine )?owner\b|\bnot\b", s):
            out.append((i, s))
    stage3_rows = [ln for ln in text.splitlines() if re.match(r"\|\s*3 Design\s*\|", ln)]
    for ln in stage3_rows:
        owner = ln.strip().strip("|").split("|")[-1]
        if re.search(r"(?i)\bapprov", owner) and not re.search(r"(?i)optional", owner):
            out.append((0, ln))
    return out


class Contradictions(unittest.TestCase):
    def test_detectors_flag_the_rc2_wording(self):
        self.assertTrue(parent_runs_a_gate(RC2_PARENT_33))
        self.assertTrue(owner_approves_stage3(RC2_STAGES_28))
        self.assertTrue(parent_runs_a_gate("Run G3 yourself once the lock is ready."))
        self.assertTrue(owner_approves_stage3("The owner approves the Stage 3 design hash before G3."))

    def test_detectors_accept_the_gate_runner_wording(self):
        self.assertFalse(parent_runs_a_gate("If the snapshot changes, ask the Gate Runner to rerun G3S on the new one."))
        self.assertFalse(parent_runs_a_gate("Never run a gate yourself."))
        self.assertFalse(owner_approves_stage3("A Stage 3 owner approval is optional."))

    def test_parent_doc_never_tells_the_parent_to_run_a_gate(self):                        # rc2-fail
        self.assertEqual(parent_runs_a_gate(read("docs/roles/parent.md")), [])

    def test_no_doc_has_the_owner_approve_the_stage3_design(self):                         # rc2-fail
        bad = [(rel, i, s[:100]) for rel in OPERATIVE for i, s in owner_approves_stage3(read(rel))]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
