"""rc4 (review recheck v03r2, M9): the fresh-output rule is checked at prepare only.

send-record runs after the Parent's delivery acknowledgement, so an honest child may already have written an output or a
working note; rc3 refused the send then (a normal run broke). rc4 keeps the prepare-time refusal of a used output
directory, accepts the child's files at send, and still re-runs every other preflight check at send.
Synthetic projects only. Tests marked rc3-fail fail on rc3 (5cc198a) and pass on rc4."""
from __future__ import annotations

import os
import shutil
import unittest

from gates import handoff as H
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_item2_handoff import REQUIRED_S3_RISK, base_project


class SendAfterChildWrites(unittest.TestCase):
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

    def prep(self, pid):
        H.prepare(self.root, pid, self.body(pid, f"work/risk_reviewer/{pid}/review.json"), self.exp(), ledger=self.ledger)

    def test_child_output_written_before_send_record_is_accepted(self):                    # rc3-fail
        self.prep("SC-1")
        F.wt(self.root, "work/risk_reviewer/SC-1/review.json", '{"draft": true}\n')
        H.send_record(self.root, "SC-1", "delivered", self.exp(), ai="provider-a", ledger=self.ledger)
        self.assertEqual(self.row("SC-1")["status"], "sent")

    def test_child_working_note_before_send_record_is_accepted(self):                      # rc3-fail
        self.prep("SC-2")
        F.wt(self.root, "work/risk_reviewer/SC-2/notes.md", "working note\n")
        H.send_record(self.root, "SC-2", "delivered", self.exp(), ai="provider-a", ledger=self.ledger)
        self.assertEqual(self.row("SC-2")["status"], "sent")

    def test_used_output_directory_still_refused_at_prepare(self):
        F.wt(self.root, "work/risk_reviewer/SC-3/earlier.json", "{}\n")
        with self.assertRaises(H.Stop) as cm:
            self.prep("SC-3")
        self.assertIn("fresh output directory", str(cm.exception))

    def test_other_preflight_checks_still_run_at_send(self):
        self.prep("SC-4")
        idx = F.rj(self.root, H.INDEX)
        idx["forbidden_path_prefixes"] = list(idx.get("forbidden_path_prefixes") or []) + ["work/risk_reviewer/"]
        F.wj(self.root, H.INDEX, idx)
        with self.assertRaises(H.Stop) as cm:
            H.send_record(self.root, "SC-4", "delivered", self.exp(), ai="provider-a", ledger=self.ledger)
        self.assertIn("protected or trap", str(cm.exception))
        self.assertEqual(self.row("SC-4")["status"], "draft")


if __name__ == "__main__":
    unittest.main()
