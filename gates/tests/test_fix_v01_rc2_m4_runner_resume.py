"""rc2 review M4: runner resume re-checks the ledger and the state before it advances; a failed intake stays failed.

Synthetic project only. Every test here fails on rc1 (deedf82) and passes on rc2:
- changed-state crash recovery: an interruption after a cached G0 PASS, then a changed attachment or a new Parent line;
  the resume must not seal or promote on the old PASS;
- failed-intake redelivery: an identical retry of a failed intake stops again (it is never returned as done);
- transitions are serialized (a second runner on the same project is refused)."""
from __future__ import annotations

import fcntl
import json
import os
import shutil
import unittest

from gates import handoff as H
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_item2_handoff import PID, base_project, packet_body, reply_body


class RunnerResume(unittest.TestCase):
    def setUp(self):
        self.root = base_project()
        self.ledger = os.path.join(self.root, "control/run_ledger.jsonl")
        H._CRASH_AT = None

    def tearDown(self):
        H._CRASH_AT = None
        shutil.rmtree(self.root, ignore_errors=True)

    def exp(self):
        return H.request(self.root, "x", ledger=self.ledger)["ledger_prefix"]

    def row(self):
        return [p for p in F.rj(self.root, H.INDEX)["packets"] if p["id"] == PID][0]

    def write_output(self):
        F.wj(self.root, f"work/risk_reviewer/{PID}/review.json", {"role": "risk_reviewer", "findings": []})

    def crash(self, step, fn):
        H._CRASH_AT = step
        try:
            with self.assertRaises(H.Crash):
                fn()
        finally:
            H._CRASH_AT = None

    def send(self):
        return H.send_record(self.root, PID, "delivered msg-1", self.exp(), ai="provider-a", ledger=self.ledger)

    def outcomes(self):
        return [o for o in H.resume(self.root, ledger=self.ledger) if o[0] in ("send-record", "intake")]

    # ---------------------------------------------------------------- changed-state crash recovery
    def test_send_interrupted_after_g0_then_attachment_changed_does_not_seal(self):
        H.prepare(self.root, PID, packet_body(self.root, PID), self.exp(), ledger=self.ledger)
        self.crash("seal", self.send)                      # G0 PASS is cached in the journal, nothing sealed yet
        F.wt(self.root, "docs/design_note.md", "Changed while the runner was down.\n")
        out = self.outcomes()
        self.assertTrue(out and all(o[2].startswith("STOP") for o in out), out)
        self.assertEqual(self.row()["status"], "draft", "a stale cached G0 PASS must not seal the packet")
        with self.assertRaises(H.Stop):
            self.send()                                    # a direct retry also refuses (G0 runs again)
        self.assertEqual(self.row()["status"], "draft")

    def test_send_interrupted_then_parent_line_added_resume_stops(self):
        H.prepare(self.root, PID, packet_body(self.root, PID), self.exp(), ledger=self.ledger)
        self.crash("seal", self.send)
        with open(self.ledger, "a") as fh:
            fh.write(json.dumps({"event": "Parent ruling written while the runner was down"}) + "\n")
        out = self.outcomes()
        self.assertTrue(out and out[0][2].startswith("STOP") and "ledger changed" in out[0][2], out)
        self.assertEqual(self.row()["status"], "draft")

    def test_intake_interrupted_after_g0_then_input_changed_is_not_promoted(self):
        H.prepare(self.root, PID, packet_body(self.root, PID), self.exp(), ledger=self.ledger)
        self.send()
        self.write_output()
        self.crash("promote", lambda: H.intake(self.root, PID, reply_body(PID), self.exp(), ledger=self.ledger))
        F.wt(self.root, "docs/design_note.md", "Changed while the runner was down.\n")
        out = self.outcomes()
        self.assertTrue(out and out[0][2].startswith("STOP"), out)
        self.assertEqual(self.row()["status"], "captured", "a cached G0 PASS from before the change must not promote")

    # ---------------------------------------------------------------- failed-intake redelivery
    def test_failed_intake_identical_retry_stops_again(self):
        H.prepare(self.root, PID, packet_body(self.root, PID), self.exp(), ledger=self.ledger)
        self.send()
        F.wt(self.root, "docs/design_note.md", "Changed after send.\n")
        self.write_output()
        with self.assertRaises(H.Stop):
            H.intake(self.root, PID, reply_body(PID), self.exp(), ledger=self.ledger)
        with self.assertRaises(H.Stop) as cm:
            H.intake(self.root, PID, reply_body(PID), self.exp(), ledger=self.ledger)
        self.assertIn("fail", str(cm.exception).lower())
        d = os.path.join(self.root, H.TX_DIR)
        txs = [F.rj(self.root, os.path.join(H.TX_DIR, n)) for n in os.listdir(d) if n.startswith("intake-")]
        self.assertTrue(txs and not any(t.get("done") for t in txs), "a failed intake is never marked done")
        self.assertEqual(self.row()["status"], "captured")
        failed = [o for o in self.outcomes() if o[0] == "intake"]
        self.assertTrue(failed and failed[0][2].startswith("STOP"), failed)

    # ---------------------------------------------------------------- serialization
    def test_second_runner_on_the_same_project_is_refused(self):
        path = os.path.join(self.root, "artifacts/handoff/.runner.lock")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            with self.assertRaises(H.Stop):
                H.prepare(self.root, PID, packet_body(self.root, PID), self.exp(), ledger=self.ledger)
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
        H.prepare(self.root, PID, packet_body(self.root, PID), self.exp(), ledger=self.ledger)
        self.assertEqual(self.row()["status"], "draft")


if __name__ == "__main__":
    unittest.main()
