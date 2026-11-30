"""FIX_PLAN_v01 item 3: END_REPLY <send id> <nonce> in every packet; one end-marker rule shared by G0, intake and
the R-port review coverage. Synthetic project only."""
from __future__ import annotations

import json
import os
import shutil
import unittest

from gates import handoff as H
from gates import methodology as M
from gates import reply_binding as RB
from gates.packet import g0, parse_packet
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_item2_handoff import base_project, packet_body

PID, PID2 = "CASE-3-01", "CASE-3-02"


class EndReply(unittest.TestCase):
    def setUp(self):
        self.root = base_project()
        self.ledger = os.path.join(self.root, "control/run_ledger.jsonl")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def exp(self):
        return H.request(self.root, "x", ledger=self.ledger)["ledger_prefix"]

    def sent(self, pid):
        H.prepare(self.root, pid, packet_body(self.root, pid), self.exp(), ledger=self.ledger)
        H.send_record(self.root, pid, "delivered", self.exp(), ai="provider-a", ledger=self.ledger)
        F.wj(self.root, f"work/risk_reviewer/{pid}/review.json", {"role": "risk_reviewer", "findings": []})
        return self.binding(pid)

    def binding(self, pid):
        row = [p for p in F.rj(self.root, H.INDEX)["packets"] if p["id"] == pid][0]
        with open(os.path.join(self.root, row["path"]), encoding="utf-8") as fh:
            body = fh.read()
        return RB.packet_binding(parse_packet(body)) + (body,)

    def reply(self, pid, end, after=""):
        return (f"Done.\n\nPRODUCED FILES:\n- work/risk_reviewer/{pid}/review.json\n\nANSWERED {pid}\n{end}\n{after}").encode("utf-8")

    def refused(self, pid, data, words):
        with self.assertRaises(H.Stop) as cm:
            H.intake(self.root, pid, data, self.exp(), ledger=self.ledger)
        self.assertIn(words, str(cm.exception))
        self.assertFalse(os.path.exists(os.path.join(self.root, f"transcripts/design/{pid}_reply.md")), "nothing saved")
        self.assertFalse([n for n in os.listdir(os.path.join(self.root, H.TX_DIR)) if n.startswith(f"intake-{pid}-")], "no journal")

    # ------------------------------------------------------------------ renderer
    def test_renderer_adds_one_send_id_and_one_nonce(self):
        sid, nonce, body = self.sent(PID)
        self.assertTrue(sid.startswith(PID + "-S"))
        self.assertEqual(len(nonce), 32)
        self.assertEqual(body.count("END_REPLY"), 1)
        self.assertEqual(body.count(nonce), 1)
        self.assertIn(f"SEND_ID: {sid}\n", body)
        self.assertEqual(F.rj(self.root, H.INDEX)["reply_binding"], "end_reply")
        ops = F.rj(self.root, "artifacts/operations/design.json")
        self.assertEqual((ops["sends"][0]["id"], ops["sends"][0]["nonce"]), (sid, nonce))

    # ------------------------------------------------------------------ intake refusals (planted, caught)
    def test_missing_end_reply_refused(self):
        self.sent(PID)
        self.refused(PID, self.reply(PID, ""), "no END_REPLY line")

    def test_wrong_nonce_refused(self):
        sid, nonce, _ = self.sent(PID)
        self.refused(PID, self.reply(PID, f"END_REPLY {sid} {'0' * 32}"), "wrong nonce")

    def test_reused_nonce_from_another_send_refused(self):
        sid1, n1, _ = self.sent(PID)
        H.intake(self.root, PID, self.reply(PID, f"END_REPLY {sid1} {n1}"), self.exp(), ledger=self.ledger)
        self.sent(PID2)
        # the second packet's reply carries the first send's marker (a reused nonce)
        self.refused(PID2, self.reply(PID2, f"END_REPLY {sid1} {n1}"), "wrong send id")

    def test_trailing_text_after_end_reply_refused(self):
        sid, nonce, _ = self.sent(PID)
        self.refused(PID, self.reply(PID, f"END_REPLY {sid} {nonce}", after="P.S. one more thing\n"), "text after the END_REPLY")

    def test_answered_must_precede_end_reply(self):
        sid, nonce, _ = self.sent(PID)
        data = f"Done.\n\nPRODUCED FILES:\n- work/risk_reviewer/{PID}/review.json\n\nEND_REPLY {sid} {nonce}\n".encode()
        self.refused(PID, data, f"ANSWERED {PID}")

    # ------------------------------------------------------------------ both validators accept the same good reply
    def _cov(self):
        F.wj(self.root, "artifacts/stage3_locked_design.json", {"stage": "design"})
        out = {c["check"]: c["result"] for c in M.m_operations(self.root, None, "design")}
        return out

    def test_g0_and_review_coverage_accept_the_same_good_reply(self):
        sid, nonce, _ = self.sent(PID)
        tx = H.intake(self.root, PID, self.reply(PID, f"END_REPLY {sid} {nonce}"), self.exp(), ledger=self.ledger)
        self.assertTrue(tx["done"])
        rec = g0(self.root)
        c = {x["check"]: x["result"] for x in rec["checks"]}
        self.assertEqual(c[f"Packet {PID} reply END_REPLY binding"], "PASS")
        self.assertEqual(c[f"Packet {PID} reply ends with ANSWERED"], "PASS")
        cov = self._cov()
        self.assertEqual(cov[f"Methodology review coverage design capture {sid}"], "PASS")
        self.assertEqual(cov[f"Methodology send identity {sid}"], "PASS", "the runner's send entry satisfies the R send identity")

    def test_g0_and_review_coverage_both_reject_trailing_text(self):
        sid, nonce, _ = self.sent(PID)
        H.intake(self.root, PID, self.reply(PID, f"END_REPLY {sid} {nonce}"), self.exp(), ledger=self.ledger)
        # tamper outside the runner: append text after the marker and re-point every hash at the new bytes
        rel = f"transcripts/design/{PID}_reply.md"
        full = os.path.join(self.root, rel)
        os.chmod(full, 0o644)
        with open(full, "a") as fh:
            fh.write("trailing\n")
        new = F.sha(full)
        idx = F.rj(self.root, H.INDEX)
        [p for p in idx["packets"] if p["id"] == PID][0]["reply"]["sha256"] = new
        F.wj(self.root, H.INDEX, idx)
        ops = F.rj(self.root, "artifacts/operations/design.json")
        cap = ops["sends"][0]["capture"]["path"]
        os.chmod(os.path.join(self.root, cap), 0o644)
        F.wj(self.root, cap, dict(F.rj(self.root, cap), reply={"path": rel, "sha256": new}, capture_sha256=new))
        ops["sends"][0]["reply"]["sha256"] = new
        ops["sends"][0]["capture"]["sha256"] = F.sha(os.path.join(self.root, cap))
        F.wj(self.root, "artifacts/operations/design.json", ops)
        c = {x["check"]: x["result"] for x in g0(self.root)["checks"]}
        self.assertEqual(c[f"Packet {PID} reply END_REPLY binding"], "FAIL")
        self.assertEqual(self._cov()[f"Methodology review coverage design capture {sid}"], "FAIL")

    # ------------------------------------------------------------------ G0 on the index
    def test_g0_refuses_unbound_packet_in_a_bound_run(self):
        self.sent(PID)
        body = packet_body(self.root, PID2)
        F.wt(self.root, f"packets/stage3/{PID2}.md", body)
        idx = F.rj(self.root, H.INDEX)
        idx["packets"].append({"id": PID2, "path": f"packets/stage3/{PID2}.md", "status": "draft"})
        F.wj(self.root, H.INDEX, idx)
        c = {x["check"]: x["result"] for x in g0(self.root)["checks"]}
        self.assertEqual(c[f"Packet {PID2} END_REPLY binding in the reply contract"], "FAIL")

    def test_g0_refuses_a_reused_nonce_across_packets(self):
        sid, nonce, body = self.sent(PID)
        b2 = body.replace(PID, PID2)            # a second packet carrying the same nonce
        F.wt(self.root, f"packets/stage3/{PID2}.md", b2)
        idx = F.rj(self.root, H.INDEX)
        idx["packets"].append({"id": PID2, "path": f"packets/stage3/{PID2}.md", "status": "draft"})
        F.wj(self.root, H.INDEX, idx)
        c = {x["check"]: x["result"] for x in g0(self.root)["checks"]}
        self.assertEqual(c["Packet send ids and nonces unique"], "FAIL")

    def test_legacy_unbound_packet_unchanged(self):
        # rc2 review m11 (stricter): an unbound packet passes G0 only when its index row is marked pre-fix history
        root = self.root
        F.wt(root, "work/risk_reviewer/L-1_review.json", "{}\n")
        F.add_packets(root, [("L-1", packet_body(root, "L-1"), "answered",
                              F.reply_text("L-1", produced=("work/risk_reviewer/L-1_review.json",)), {"pre_fix_history": True})])
        F.pre_fix_pin(root, ["L-1"])          # rc3 NEW-2 (stricter): proof that L-1 predates the END_REPLY fix
        rec = g0(root)
        self.assertEqual(rec["reply_binding"], "legacy")
        res = {x["check"]: x["result"] for x in rec["checks"]}
        self.assertEqual(res["Packet L-1 reply ends with ANSWERED"], "PASS")
        self.assertEqual(res["Packet L-1 pre-fix history packet"], "PASS")

    def test_shared_rule_matches_r_trimws(self):
        self.assertTrue(RB.end_reply_ok("x\nEND_REPLY s1 abcdefgh\n\t \n", "s1", "abcdefgh"))
        self.assertFalse(RB.end_reply_ok("END_REPLY s1 abcdefgh\nmore", "s1", "abcdefgh"))
        # R trimws() strips only space, tab, CR, LF: a trailing no-break space is text after the marker
        self.assertFalse(RB.end_reply_ok("END_REPLY s1 abcdefgh\u00a0", "s1", "abcdefgh"))


if __name__ == "__main__":
    unittest.main()
