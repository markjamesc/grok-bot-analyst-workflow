"""rc7 (review recheck v06, M9): a superseded draft keeps its output directory reserved too.

rc6 treated a superseded draft as closed, but a packet is delivered before its send is recorded, so a draft's child may
already be writing. rc7: a superseded packet (draft or sent) reserves its directories until its reply is captured or the
runner's `child-stopped` records that its child is stopped or never started. Synthetic projects only. Tests marked rc6-fail
fail on rc6 (417bf77) and pass on rc7."""
from __future__ import annotations

import os
import shutil
import unittest

from gates import handoff as H
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_item2_handoff import REQUIRED_S3_RISK, base_project

CHECK = "output directory not reserved by another packet"


class DraftReservation(unittest.TestCase):
    def setUp(self):
        self.root = base_project()
        self.ledger = os.path.join(self.root, "control/run_ledger.jsonl")
        H._CRASH_AT = None

    def tearDown(self):
        H._CRASH_AT = None
        shutil.rmtree(self.root, ignore_errors=True)

    def exp(self):
        return H.ledger_prefix(self.ledger)

    def prep(self, pid, out, **kw):
        body = F.packet_text(self.root, pid, role="Risk Reviewer", stage="3",
                             inputs=["docs/design_note.md"] + REQUIRED_S3_RISK, expected=out)
        return H.prepare(self.root, pid, body, self.exp(), ledger=self.ledger, **kw)

    def superseded_draft(self):
        self.prep("RD-1", "work/risk_reviewer/RD-1/review.json")
        self.prep("RD-1B", "work/risk_reviewer/RD-1B/review.json", supersedes="RD-1", reason="corrected input")

    def test_later_packet_cannot_take_a_superseded_draft_directory(self):                # rc6-fail
        self.superseded_draft()
        with self.assertRaises(H.Stop) as cm:
            self.prep("RD-2", "work/risk_reviewer/RD-1/review.json")
        self.assertIn(CHECK, str(cm.exception))

    def test_child_stopped_on_a_superseded_draft_releases_it(self):                      # rc6-fail
        self.superseded_draft()
        H.child_stopped(self.root, "RD-1", self.exp(), reason="delivered; session closed", ledger=self.ledger)
        self.prep("RD-3", "work/risk_reviewer/RD-1/review.json")

    def test_packet_closed(self):                                                        # rc6-fail
        self.assertFalse(H.packet_closed({"status": "draft", "superseded_by": "X"}))
        self.assertTrue(H.packet_closed({"status": "captured", "superseded_by": "X"}))
        self.assertTrue(H.packet_closed({"status": "draft", "superseded_by": "X", "child_stopped_at": "t"}))


if __name__ == "__main__":
    unittest.main()
