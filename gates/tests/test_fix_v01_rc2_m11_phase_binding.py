"""rc2 review m11: prerequisites classified per check, and END_REPLY binding required for every packet of this release.

- a malformed check contract FAILs at once (it is its own evidence), even while the design receipts are absent;
- a packet without END_REPLY binding FAILs G0 whatever the index flag says, unless its row is marked pre-fix history
  (answered only); intake refuses an unbound reply for a packet that is not bound.
Synthetic projects only. Tests marked rc1-fail fail on rc1 (deedf82) and pass on rc2."""
from __future__ import annotations

import os
import shutil
import unittest

from gates import handoff as H
from gates import readiness as RD
from gates.packet import g0
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_item2_handoff import base_project, packet_body

CONTRACT = "artifacts/stage3/check_contract.json"


def unbound(root, pid):
    """An unbound packet/reply pair (as written before the END_REPLY fix)."""
    out = f"work/risk_reviewer/{pid}_review.json"
    F.wt(root, out, "{}\n")
    return packet_body(root, pid), F.reply_text(pid, produced=(out,))


class PhaseAndBinding(unittest.TestCase):
    def setUp(self):
        self.root = base_project()
        self.ledger = os.path.join(self.root, "control/run_ledger.jsonl")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    # ------------------------------------------------------------ per-check evidence kinds
    def test_malformed_check_contract_fails_at_once_without_design_receipts(self):     # rc1-fail
        F.wt(self.root, CONTRACT, '{"checks": [{"id": "C1"}], "negatives": []}\n')
        rec = RD.design_readiness_checks(self.root, "first_send")
        cc = [c for c in rec["checks"] if c["check"].startswith("Check contract")]
        self.assertTrue(cc)
        self.assertTrue(all(c["result"] == "FAIL" for c in cc if c["check"].startswith(
            "Check contract: every check states")), cc)
        self.assertEqual(rec["result"], "FAIL")

    def test_missing_check_contract_stays_pending_before_it_is_due(self):
        os.remove(os.path.join(self.root, CONTRACT))
        rec = RD.design_readiness_checks(self.root, "first_send")
        cc = [c for c in rec["checks"] if c["check"].startswith("Check contract")]
        self.assertTrue(cc and all(c["result"] == "PENDING" for c in cc), cc)

    # ------------------------------------------------------------ universal reply binding
    def test_unbound_packet_fails_g0_without_the_index_flag(self):                        # rc1-fail
        body, rep = unbound(self.root, "L-2")
        F.add_packets(self.root, [("L-2", body, "answered", rep, {"pre_fix_history": False})])
        idx = F.rj(self.root, H.INDEX)
        idx["packets"][0].pop("pre_fix_history", None)
        F.wj(self.root, H.INDEX, idx)
        # write the unbound bytes back (add_packets binds unmarked rows); the index carries no reply_binding flag
        F.wt(self.root, idx["packets"][0]["path"], body)
        F.wt(self.root, idx["packets"][0]["reply"]["path"], rep)
        idx["packets"][0]["sha256"] = F.ref(self.root, idx["packets"][0]["path"])["sha256"]
        idx["packets"][0]["reply"] = F.ref(self.root, idx["packets"][0]["reply"]["path"])
        F.wj(self.root, H.INDEX, idx)
        res = {c["check"]: c["result"] for c in g0(self.root)["checks"]}
        self.assertEqual(res["Packet L-2 END_REPLY binding in the reply contract"], "FAIL")

    def test_pre_fix_history_mark_only_for_answered_packets(self):                       # rc1-fail
        body, rep = unbound(self.root, "L-3")
        F.add_packets(self.root, [("L-3", body, "captured", rep, {"pre_fix_history": True})])
        res = {c["check"]: c["result"] for c in g0(self.root)["checks"]}
        self.assertEqual(res["Packet L-3 pre-fix history packet"], "FAIL")

    def test_marked_pre_fix_history_answered_packet_passes(self):
        body, rep = unbound(self.root, "L-4")
        F.add_packets(self.root, [("L-4", body, "answered", rep, {"pre_fix_history": True})])
        F.pre_fix_pin(self.root, ["L-4"])     # rc3 NEW-2 (stricter): proof that L-4 predates the END_REPLY fix
        res = {c["check"]: c["result"] for c in g0(self.root)["checks"]}
        self.assertEqual(res["Packet L-4 pre-fix history packet"], "PASS")
        self.assertNotIn("Packet L-4 END_REPLY binding in the reply contract", res)

    def test_intake_refuses_an_unbound_reply_for_an_unbound_packet(self):                # rc1-fail
        body, rep = unbound(self.root, "L-5")
        F.wt(self.root, "packets/stage3/L-5.md", body)
        F.wj(self.root, H.INDEX, {"packets": [{"id": "L-5", "path": "packets/stage3/L-5.md", "status": "sent",
                                               "sha256": F.ref(self.root, "packets/stage3/L-5.md")["sha256"]}],
                                  "forbidden_path_prefixes": ["keys/"]})
        with self.assertRaises(H.Stop):
            H.intake(self.root, "L-5", rep.encode(), H.ledger_prefix(self.ledger), ledger=self.ledger)
        self.assertFalse(os.path.exists(os.path.join(self.root, "transcripts/design/L-5_reply.md")))


if __name__ == "__main__":
    unittest.main()
