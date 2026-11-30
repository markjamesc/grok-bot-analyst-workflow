"""FIX_PLAN_v01 item 2: one resumable clerical runner (gates/handoff.py).

Synthetic project only; no case data. Covers: interrupting every transition, identical and conflicting redelivery,
a Parent line inserted after the request, an input changed after presend, successor indexed before supersede."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest

from gates import handoff as H
from gates.tests import fixture_project as F

PID = "CASE-3-01"


REQUIRED_S3_RISK = ["artifacts/stage2_framing.json", "artifacts/stage3/check_contract.json"]   # rc2 review M9


def packet_body(root, pid, extra=""):
    return F.packet_text(root, pid, role="Risk Reviewer", stage="3", inputs=["docs/design_note.md"] + REQUIRED_S3_RISK,
                         extra=extra, expected=f"work/risk_reviewer/{pid}_review.json")


ROOTS = {}


def reply_body(pid, note="Findings recorded.", tail=None, root=None):
    """A reply that ends with ANSWERED and this send's END_REPLY line (item 3), read from the rendered packet."""
    from gates import reply_binding as RB
    from gates.packet import parse_packet
    root = root or ROOTS["cur"]
    row = [p for p in F.rj(root, H.INDEX)["packets"] if p["id"] == pid][0]
    with open(os.path.join(root, row["path"]), encoding="utf-8") as fh:
        sid, nonce = RB.packet_binding(parse_packet(fh.read()))
    out = f"work/risk_reviewer/{pid}_review.json"
    end = f"END_REPLY {sid} {nonce}\n" if tail is None else tail
    return (f"{note}\n\nPRODUCED FILES:\n- {out}\n\nANSWERED {pid}\n" + end).encode("utf-8")


def base_project():
    root = tempfile.mkdtemp(prefix="fix2-")
    F.wt(root, "docs/design_note.md", "Synthetic design note.\n")
    # the Stage 3 Risk Reviewer's required attachments (rc2 review M9): definitions and validation components
    F.wj(root, "artifacts/stage2_framing.json", {"stage": 2, "decision": "synthetic framing"})
    F.wj(root, "artifacts/stage3/check_contract.json", {"checks": [], "negatives": []})
    F.wj(root, "artifacts/packets/index.json", {"packets": [], "forbidden_path_prefixes": ["keys/"]})
    ROOTS["cur"] = root
    os.makedirs(os.path.join(root, "control"), exist_ok=True)
    with open(os.path.join(root, "control/run_ledger.jsonl"), "w") as fh:
        fh.write(json.dumps({"event": "run started (Parent)"}) + "\n")
        fh.write(json.dumps({"event": "packet drafted (Parent)"}) + "\n")
    return root


class Handoff(unittest.TestCase):
    def setUp(self):
        self.root = base_project()
        self.ledger = os.path.join(self.root, "control/run_ledger.jsonl")
        H._CRASH_AT = None

    def tearDown(self):
        H._CRASH_AT = None
        shutil.rmtree(self.root, ignore_errors=True)

    def exp(self):
        return H.request(self.root, "x", ledger=self.ledger)["ledger_prefix"]

    def write_output(self, pid):
        F.wj(self.root, f"work/risk_reviewer/{pid}_review.json", {"role": "risk_reviewer", "findings": []})

    def full_cycle(self, pid=PID):
        H.prepare(self.root, pid, packet_body(self.root, pid), self.exp(), ledger=self.ledger)
        H.send_record(self.root, pid, "delivered msg-1", self.exp(), ai="provider-a", ledger=self.ledger)
        self.write_output(pid)
        return H.intake(self.root, pid, reply_body(pid), self.exp(), ledger=self.ledger)

    def row(self, pid=PID):
        return [p for p in F.rj(self.root, H.INDEX)["packets"] if p["id"] == pid][0]

    def runner_lines(self):
        with open(self.ledger) as fh:
            return [json.loads(x) for x in fh if json.loads(x).get("actor") == H.RUNNER_ACTOR]

    # ------------------------------------------------------------------ good path
    def test_full_cycle_prepare_send_intake_promote(self):
        tx = self.full_cycle()
        self.assertTrue(tx["done"])
        self.assertEqual(self.row()["status"], "answered")
        ops = F.rj(self.root, "artifacts/operations/design.json")
        s = ops["sends"][0]
        self.assertTrue(s["id"].startswith(PID + "-S"), s["id"])
        self.assertEqual(s["reply"]["path"], f"transcripts/design/{PID}_reply.md")
        self.assertTrue(F.rj(self.root, s["capture"]["path"])["capture_sha256"] == s["reply"]["sha256"])
        self.assertEqual(oct(os.stat(os.path.join(self.root, s["reply"]["path"])).st_mode & 0o777), "0o444")
        lines = self.runner_lines()
        self.assertEqual([x["op"] for x in lines], ["prepare", "send-record", "intake"])
        self.assertEqual([p["line"] for p in lines[0]["parent_lines_named"]], [1, 2], "Parent lines auto-named")
        self.assertEqual(lines[1]["parent_lines_named"], [], "no Parent line since the last runner line")
        self.assertEqual(lines[2]["g0"]["result"], "PASS")
        self.assertTrue(lines[2]["g0"]["attempt_check"])
        self.assertIn("prior_ledger", lines[2])
        self.assertEqual(lines[2]["readiness"]["phase"], "intake")

    # ------------------------------------------------------------------ duplicates
    def test_identical_redelivery_is_processed_once(self):
        self.full_cycle()
        n = len(self.runner_lines())
        before = F.rj(self.root, H.INDEX)
        tx = H.intake(self.root, PID, reply_body(PID), self.exp(), ledger=self.ledger)
        self.assertTrue(tx.get("idempotent"))
        self.assertEqual(len(self.runner_lines()), n)
        self.assertEqual(F.rj(self.root, H.INDEX), before)

    def test_conflicting_redelivery_stops_and_keeps_original(self):
        self.full_cycle()
        rel = f"transcripts/design/{PID}_reply.md"
        orig = F.sha(os.path.join(self.root, rel))
        with self.assertRaises(H.Stop) as cm:
            H.intake(self.root, PID, reply_body(PID, note="Different content."), self.exp(), ledger=self.ledger)
        self.assertIn("conflicting reply", str(cm.exception))
        self.assertEqual(F.sha(os.path.join(self.root, rel)), orig)

    # ------------------------------------------------------------------ stale prefix
    def test_parent_line_after_request_stops_before_any_write(self):
        H.prepare(self.root, PID, packet_body(self.root, PID), self.exp(), ledger=self.ledger)
        req = self.exp()
        with open(self.ledger, "a") as fh:
            fh.write(json.dumps({"event": "Parent ruling written"}) + "\n")
        before = F.rj(self.root, H.INDEX)
        with self.assertRaises(H.Stop) as cm:
            H.send_record(self.root, PID, "delivered", req, ai="provider-a", ledger=self.ledger)
        self.assertIn("stale request", str(cm.exception))
        self.assertEqual(F.rj(self.root, H.INDEX), before)
        # regenerated request names the new Parent line and proceeds
        tx = H.send_record(self.root, PID, "delivered", self.exp(), ai="provider-a", ledger=self.ledger)
        self.assertEqual([p["event"] for p in tx["parent_lines"]], ["Parent ruling written"])

    def test_edited_earlier_ledger_line_stops(self):
        req = self.exp()
        with open(self.ledger) as fh:
            lines = fh.readlines()
        lines[0] = json.dumps({"event": "run started (Parent) EDITED"}) + "\n"
        with open(self.ledger, "w") as fh:
            fh.writelines(lines)
        with self.assertRaises(H.Stop):
            H.prepare(self.root, PID, packet_body(self.root, PID), req, ledger=self.ledger)

    # ------------------------------------------------------------------ inputs changed after presend
    def test_input_changed_after_prepare_refuses_send(self):
        H.prepare(self.root, PID, packet_body(self.root, PID), self.exp(), ledger=self.ledger)
        F.wt(self.root, "docs/design_note.md", "Changed after presend.\n")
        with self.assertRaises(H.Stop) as cm:
            H.send_record(self.root, PID, "delivered", self.exp(), ai="provider-a", ledger=self.ledger)
        self.assertIn("G0 FAIL before send", str(cm.exception))
        self.assertEqual(self.row()["status"], "draft")

    def test_input_changed_after_send_keeps_packet_captured(self):
        H.prepare(self.root, PID, packet_body(self.root, PID), self.exp(), ledger=self.ledger)
        H.send_record(self.root, PID, "delivered", self.exp(), ai="provider-a", ledger=self.ledger)
        F.wt(self.root, "docs/design_note.md", "Changed after send.\n")
        self.write_output(PID)
        with self.assertRaises(H.Stop) as cm:
            H.intake(self.root, PID, reply_body(PID), self.exp(), ledger=self.ledger)
        self.assertIn("not answered", str(cm.exception))
        self.assertEqual(self.row()["status"], "captured")
        self.assertFalse(self.runner_lines()[-1]["promoted"])

    # ------------------------------------------------------------------ interruption of every transition
    def _state(self):
        idx = F.rj(self.root, H.INDEX)
        ops = F.rj(self.root, "artifacts/operations/design.json")
        # nonces are fresh per run, so compare structure plus "every recorded hash is the current file"
        cur = lambda r: bool(r) and F.sha(os.path.join(self.root, r["path"])) == r["sha256"]
        return ([(p["id"], p["status"], cur({"path": p["path"], "sha256": p.get("sha256")}), cur(p.get("reply"))) for p in idx["packets"]],
                [(s["id"].rsplit("-S", 1)[0], cur(s.get("reply")), cur(s.get("capture")), cur(s.get("packet"))) for s in ops["sends"]],
                [x["op"] for x in self.runner_lines()])

    def test_interrupt_every_transition_then_resume(self):
        clean_root = self.root
        self.full_cycle()
        clean = self._state()
        steps = {"prepare": ["preflight", "write_packet", "index", "ledger", "after_ledger_append"],
                 "send-record": ["g0_presend", "seal", "operations", "ledger", "after_ledger_append"],
                 "intake": ["bind", "save_reply", "capture", "index_captured", "operations", "g0", "promote", "readiness", "ledger", "after_ledger_append"]}
        for op, names in steps.items():
            for step in names:
                with self.subTest(op=op, step=step):
                    self.root = base_project()
                    self.ledger = os.path.join(self.root, "control/run_ledger.jsonl")
                    try:
                        if op != "prepare":
                            H.prepare(self.root, PID, packet_body(self.root, PID), self.exp(), ledger=self.ledger)
                        if op == "intake":
                            H.send_record(self.root, PID, "delivered msg-1", self.exp(), ai="provider-a", ledger=self.ledger)
                            self.write_output(PID)
                        H._CRASH_AT = step
                        with self.assertRaises(H.Crash):
                            if op == "prepare":
                                H.prepare(self.root, PID, packet_body(self.root, PID), self.exp(), ledger=self.ledger)
                            elif op == "send-record":
                                H.send_record(self.root, PID, "delivered msg-1", self.exp(), ai="provider-a", ledger=self.ledger)
                            else:
                                H.intake(self.root, PID, reply_body(PID), self.exp(), ledger=self.ledger)
                        H._CRASH_AT = None
                        out = H.resume(self.root, ledger=self.ledger)
                        self.assertEqual([o[2] for o in out], ["completed"], out)
                        if op == "prepare":
                            H.send_record(self.root, PID, "delivered msg-1", self.exp(), ai="provider-a", ledger=self.ledger)
                        if op in ("prepare", "send-record"):
                            self.write_output(PID)
                            H.intake(self.root, PID, reply_body(PID), self.exp(), ledger=self.ledger)
                        self.assertEqual(self._state(), clean)
                        self.assertEqual(H.resume(self.root, ledger=self.ledger), [], "nothing left to resume")
                    finally:
                        H._CRASH_AT = None
                        shutil.rmtree(self.root, ignore_errors=True)
        self.root = clean_root

    # ------------------------------------------------------------------ successor before supersede
    def test_successor_indexed_before_supersede(self):
        self.full_cycle()
        v2 = PID + "-v2"
        H._CRASH_AT = "supersede"
        with self.assertRaises(H.Crash):
            H.prepare(self.root, v2, packet_body(self.root, v2, extra=f"SUPERSEDES: {PID}\n"), self.exp(),
                      supersedes=PID, reason="correction", ledger=self.ledger)
        H._CRASH_AT = None
        idx = {p["id"]: p for p in F.rj(self.root, H.INDEX)["packets"]}
        self.assertIn(v2, idx)
        self.assertNotIn("superseded_by", idx[PID])
        H.resume(self.root, ledger=self.ledger)
        idx = {p["id"]: p for p in F.rj(self.root, H.INDEX)["packets"]}
        self.assertEqual(idx[PID]["superseded_by"], v2)

    def test_second_prepare_with_other_bytes_stops(self):
        H.prepare(self.root, PID, packet_body(self.root, PID), self.exp(), ledger=self.ledger)
        with self.assertRaises(H.Stop):
            H.prepare(self.root, PID, packet_body(self.root, PID).replace("Review", "Re-review"), self.exp(), ledger=self.ledger)

    def test_send_needs_ack(self):
        H.prepare(self.root, PID, packet_body(self.root, PID), self.exp(), ledger=self.ledger)
        with self.assertRaises(H.Stop):
            H.send_record(self.root, PID, "", self.exp(), ai="provider-a", ledger=self.ledger)

    def test_close_refused_on_fail(self):
        with self.assertRaises(H.Stop) as cm:
            H.close(self.root, "G3", self.exp(), ledger=self.ledger)
        self.assertIn("close G3 refused", str(cm.exception))


class SendNeedsProvider(unittest.TestCase):
    def test_send_record_without_provider_label_refused(self):
        root = base_project()
        led = os.path.join(root, "control/run_ledger.jsonl")
        try:
            H.prepare(root, PID, packet_body(root, PID), H.ledger_prefix(led), ledger=led)
            with self.assertRaises(H.Stop):
                H.send_record(root, PID, "delivered", H.ledger_prefix(led), ledger=led)
            self.assertEqual([p["status"] for p in F.rj(root, H.INDEX)["packets"]], ["draft"])
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
