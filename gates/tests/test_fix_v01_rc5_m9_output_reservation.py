"""rc5 (review recheck v04, M9): an output directory belongs to one live packet.

rc4 checked freshness on disk at prepare only, so two packets prepared one after the other against the same still-empty
output directory (a copied output path) were both accepted; once one child wrote, the other packet's send-record accepted
that file as its own. rc5: every live packet in the index reserves the directories of its EXPECTED OUTPUT, and prepare
(and send-record) refuse a packet naming a directory another live packet named. The packet being superseded releases its
directory (rc5; rc6 reverses this: a replacement uses a fresh directory, see
test_fix_v01_rc6_m9_superseded_reservation). Synthetic projects only. Tests marked rc4-fail fail on rc4 (6e0f647) and pass on rc5."""
from __future__ import annotations

import os
import shutil
import unittest

from gates import handoff as H
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_item2_handoff import REQUIRED_S3_RISK, base_project

CHECK = "output directory not reserved by another packet"


class OutputReservation(unittest.TestCase):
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

    def prep(self, pid, out, **kw):
        return H.prepare(self.root, pid, self.body(pid, out), self.exp(), ledger=self.ledger, **kw)

    def test_second_packet_naming_the_same_empty_directory_is_refused(self):              # rc4-fail
        self.prep("RS-1", "work/risk_reviewer/shared/review_rs1.json")
        with self.assertRaises(H.Stop) as cm:
            self.prep("RS-2", "work/risk_reviewer/shared/review_rs2.json")
        self.assertIn(CHECK, str(cm.exception))

    def test_cross_packet_file_is_never_accepted_at_send(self):                           # rc4-fail
        # the copied path is refused at prepare, so the other child's file can never be sent as this packet's output
        self.prep("RS-3", "work/risk_reviewer/shared3/review.json")
        with self.assertRaises(H.Stop):
            self.prep("RS-4", "work/risk_reviewer/shared3/review.json")
        F.wt(self.root, "work/risk_reviewer/shared3/review.json", '{"from": "RS-3"}\n')
        self.assertNotIn("RS-4", [p["id"] for p in F.rj(self.root, H.INDEX)["packets"]])

    def test_packets_in_their_own_directories_pass(self):
        self.prep("RS-5", "work/risk_reviewer/RS-5/review.json")
        self.prep("RS-6", "work/risk_reviewer/RS-6/review.json")
        ids = [p["id"] for p in F.rj(self.root, H.INDEX)["packets"]]
        self.assertIn("RS-5", ids)
        self.assertIn("RS-6", ids)

    def test_superseding_packet_must_use_a_fresh_directory(self):
        # rc6 (review recheck v05, M9) reverses the rc5 rule: the packet being replaced keeps its directory reserved
        self.prep("RS-7", "work/risk_reviewer/RS-7/review.json")
        with self.assertRaises(H.Stop) as cm:
            self.prep("RS-7B", "work/risk_reviewer/RS-7/review.json", supersedes="RS-7", reason="input corrected")
        self.assertIn(CHECK, str(cm.exception))
        self.prep("RS-7C", "work/risk_reviewer/RS-7C/review.json", supersedes="RS-7", reason="input corrected")
        row = [p for p in F.rj(self.root, H.INDEX)["packets"] if p["id"] == "RS-7"][0]
        self.assertEqual(row.get("superseded_by"), "RS-7C")

if __name__ == "__main__":
    unittest.main()
