"""rc6 (review recheck v05, M9): a superseded packet keeps its output directory reserved until it is closed.

rc5 released a packet's directory as soon as it was superseded, so a replacement (or any later packet) could name the
old directory while the old child, already sent its packet, was still writing there; the old child's file was then
accepted as the new packet's output. rc6: a superseded packet reserves its directories until its reply is captured or
the runner records that its child is stopped (`gates.handoff child-stopped`); rc7: a superseded draft too (it may have
been delivered before its send was recorded). The packet being superseded always reserves against its replacement (a fresh directory is required).
Synthetic projects only. Tests marked rc5-fail fail on rc5 (5ad97c3) and pass on rc6."""
from __future__ import annotations

import json
import os
import shutil
import unittest

from gates import handoff as H
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_item2_handoff import REQUIRED_S3_RISK, base_project

CHECK = "output directory not reserved by another packet"


class SupersededReservation(unittest.TestCase):
    def setUp(self):
        self.root = base_project()
        self.ledger = os.path.join(self.root, "control/run_ledger.jsonl")
        H._CRASH_AT = None

    def tearDown(self):
        H._CRASH_AT = None
        shutil.rmtree(self.root, ignore_errors=True)

    def exp(self):
        return H.ledger_prefix(self.ledger)

    def body(self, pid, expected):
        return F.packet_text(self.root, pid, role="Risk Reviewer", stage="3",
                             inputs=["docs/design_note.md"] + REQUIRED_S3_RISK, expected=expected)

    def prep(self, pid, out, **kw):
        return H.prepare(self.root, pid, self.body(pid, out), self.exp(), ledger=self.ledger, **kw)

    def send(self, pid):
        return H.send_record(self.root, pid, "delivered msg-1", self.exp(), ai="provider-a", ledger=self.ledger)

    def row(self, pid):
        return [p for p in F.rj(self.root, H.INDEX)["packets"] if p["id"] == pid][0]

    def sent_then_superseded(self):
        self.prep("RS-1", "work/risk_reviewer/RS-1/review.json")
        self.send("RS-1")
        self.prep("RS-1B", "work/risk_reviewer/RS-1B/review.json", supersedes="RS-1", reason="input corrected")
        self.assertEqual(self.row("RS-1").get("superseded_by"), "RS-1B")

    def test_replacement_cannot_reuse_the_old_directory(self):                           # rc5-fail
        self.prep("RS-1", "work/risk_reviewer/RS-1/review.json")
        self.send("RS-1")
        with self.assertRaises(H.Stop) as cm:
            self.prep("RS-1B", "work/risk_reviewer/RS-1/review.json", supersedes="RS-1", reason="input corrected")
        self.assertIn(CHECK, str(cm.exception))

    def test_later_packet_cannot_take_a_sent_superseded_directory(self):                 # rc5-fail
        self.sent_then_superseded()
        with self.assertRaises(H.Stop) as cm:
            self.prep("RS-9", "work/risk_reviewer/RS-1/review.json")
        self.assertIn(CHECK, str(cm.exception))
        self.assertIn("RS-1", str(cm.exception))

    def test_child_stopped_releases_the_directory(self):                                 # rc5-fail
        self.sent_then_superseded()
        n_before = len(open(self.ledger).read().splitlines())
        out = H.child_stopped(self.root, "RS-1", self.exp(), reason="session closed by the Parent", ledger=self.ledger)
        self.assertIn("child_stopped_at", out)
        self.assertTrue(self.row("RS-1").get("child_stopped_at"))
        lines = open(self.ledger).read().splitlines()
        self.assertEqual(len(lines), n_before + 1)
        self.assertEqual(json.loads(lines[-1])["event"], "child_stopped")
        self.prep("RS-9", "work/risk_reviewer/RS-1/review.json")
        self.assertIn("RS-9", [p["id"] for p in F.rj(self.root, H.INDEX)["packets"]])

    def test_captured_superseded_packet_releases_the_directory(self):                    # rc5-fail
        self.sent_then_superseded()
        idx = F.rj(self.root, H.INDEX)
        for r in idx["packets"]:
            if r["id"] == "RS-1":
                r["status"] = "captured"
        F.wj(self.root, H.INDEX, idx)
        self.assertTrue(H.packet_closed(self.row("RS-1")))
        self.prep("RS-9", "work/risk_reviewer/RS-1/review.json")

    def test_superseded_draft_reserves_until_child_stopped(self):
        # rc7 (review recheck v06, M9): a draft may already be delivered, so it is not closed by being a draft
        self.prep("RS-2", "work/risk_reviewer/RS-2/review.json")
        self.prep("RS-2B", "work/risk_reviewer/RS-2B/review.json", supersedes="RS-2", reason="typo")
        with self.assertRaises(H.Stop):
            self.prep("RS-10", "work/risk_reviewer/RS-2/review.json")
        H.child_stopped(self.root, "RS-2", self.exp(), reason="never delivered", ledger=self.ledger)
        self.prep("RS-10B", "work/risk_reviewer/RS-2/review.json")

    def test_child_stopped_is_refused_for_a_live_packet(self):                           # rc5-fail
        self.prep("RS-3", "work/risk_reviewer/RS-3/review.json")
        with self.assertRaises(H.Stop):
            H.child_stopped(self.root, "RS-3", self.exp(), reason="x", ledger=self.ledger)

    def test_child_stopped_needs_the_current_ledger_prefix_and_a_reason(self):           # rc5-fail
        self.sent_then_superseded()
        with self.assertRaises(H.Stop):
            H.child_stopped(self.root, "RS-1", self.exp(), reason="", ledger=self.ledger)
        stale = self.exp()
        H.append_ledger(self.ledger, {"actor": "parent", "event": "note"})
        with self.assertRaises(H.Stop):
            H.child_stopped(self.root, "RS-1", stale, reason="stopped", ledger=self.ledger)

    def test_cli(self):                                                                  # rc5-fail
        self.sent_then_superseded()
        e = self.exp()
        rc = H.main(["child-stopped", self.root, "--packet-id", "RS-1", "--reason", "stopped",
                     "--expect-ledger", f"{e['lines']}:{e['sha256']}", "--ledger", self.ledger])
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
