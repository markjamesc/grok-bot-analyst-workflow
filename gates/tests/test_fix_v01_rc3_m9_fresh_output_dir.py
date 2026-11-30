"""rc3 review M9: a fresh output directory is enforced, and an existing output is not dropped at send.

- prepare refuses a packet whose output directory already holds files (fresh file names alone do not isolate earlier
  outputs);
- send_record runs the full preflight again and refuses a packet whose output (or output directory) was filled between
  prepare and send.
Synthetic projects only. Every test marked rc2-fail fails on rc2 (f5c2108) and passes on rc3."""
from __future__ import annotations

import os
import shutil
import unittest

from gates import handoff as H
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_item2_handoff import REQUIRED_S3_RISK, base_project


class FreshOutputDir(unittest.TestCase):
    def setUp(self):
        self.root = base_project()
        self.ledger = os.path.join(self.root, "control/run_ledger.jsonl")
        H._CRASH_AT = None

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def exp(self):
        return H.ledger_prefix(self.ledger)

    def body(self, pid, expected):
        return F.packet_text(self.root, pid, role="Risk Reviewer", stage="3",
                             inputs=["docs/design_note.md"] + REQUIRED_S3_RISK, expected=expected)

    def row(self, pid):
        return [p for p in F.rj(self.root, H.INDEX)["packets"] if p["id"] == pid][0]

    def test_fresh_directory_passes(self):
        H.prepare(self.root, "FD-1", self.body("FD-1", "work/risk_reviewer/FD-1/review.json"), self.exp(), ledger=self.ledger)
        H.send_record(self.root, "FD-1", "delivered", self.exp(), ai="provider-a", ledger=self.ledger)
        self.assertEqual(self.row("FD-1")["status"], "sent")

    def test_output_directory_with_earlier_files_is_refused_at_prepare(self):           # rc2-fail
        F.wt(self.root, "work/risk_reviewer/shared/earlier_review.json", "{}\n")
        with self.assertRaises(H.Stop) as cm:
            H.prepare(self.root, "FD-2", self.body("FD-2", "work/risk_reviewer/shared/FD-2_review.json"), self.exp(),
                      ledger=self.ledger)
        self.assertIn("fresh output directory", str(cm.exception))
        self.assertFalse(os.path.exists(os.path.join(self.root, "packets/stage3/FD-2.md")))

    def test_output_written_before_send_is_refused_at_send(self):                       # rc2-fail
        H.prepare(self.root, "FD-3", self.body("FD-3", "work/risk_reviewer/FD-3/review.json"), self.exp(), ledger=self.ledger)
        F.wt(self.root, "work/risk_reviewer/FD-3/review.json", "{}\n")
        with self.assertRaises(H.Stop) as cm:
            H.send_record(self.root, "FD-3", "delivered", self.exp(), ai="provider-a", ledger=self.ledger)
        self.assertIn("already exist", str(cm.exception))
        self.assertEqual(self.row("FD-3")["status"], "draft")

    def test_other_file_in_the_output_directory_before_send_is_refused(self):           # rc2-fail
        H.prepare(self.root, "FD-4", self.body("FD-4", "work/risk_reviewer/FD-4/review.json"), self.exp(), ledger=self.ledger)
        F.wt(self.root, "work/risk_reviewer/FD-4/notes.md", "an earlier note\n")
        with self.assertRaises(H.Stop) as cm:
            H.send_record(self.root, "FD-4", "delivered", self.exp(), ai="provider-a", ledger=self.ledger)
        self.assertIn("fresh output directory", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
