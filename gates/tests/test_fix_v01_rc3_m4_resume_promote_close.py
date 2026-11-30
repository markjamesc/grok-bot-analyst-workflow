"""rc3 review M4: promote and close are re-judged on resume. A G0 that fails on resume withdraws a promotion made before
the interruption (intake does not complete), and a cached stage close does not survive changed inputs.

Synthetic projects only. Tests marked rc2-fail fail on rc2 (f5c2108) and pass on rc3."""
from __future__ import annotations

import os
import shutil
import unittest

from gates import handoff as H
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, build_through_g4d, tmpdir
from gates.tests.test_fix_v01_item2_handoff import PID, base_project, packet_body, reply_body


def crash(step, fn):
    H._CRASH_AT = step
    try:
        fn()
    except H.Crash:
        return True
    finally:
        H._CRASH_AT = None
    return False


class ResumeIntake(unittest.TestCase):
    def setUp(self):
        self.root = base_project()
        self.ledger = os.path.join(self.root, "control/run_ledger.jsonl")
        H._CRASH_AT = None

    def tearDown(self):
        H._CRASH_AT = None
        shutil.rmtree(self.root, ignore_errors=True)

    def exp(self):
        return H.ledger_prefix(self.ledger)

    def row(self):
        return [p for p in F.rj(self.root, H.INDEX)["packets"] if p["id"] == PID][0]

    def start(self):
        H.prepare(self.root, PID, packet_body(self.root, PID), self.exp(), ledger=self.ledger)
        H.send_record(self.root, PID, "delivered msg-1", self.exp(), ai="provider-a", ledger=self.ledger)
        F.wj(self.root, f"work/risk_reviewer/{PID}_review.json", {"role": "risk_reviewer", "findings": []})

    def test_positive_control_resume_after_promotion_completes(self):
        self.start()
        self.assertTrue(crash("readiness", lambda: H.intake(self.root, PID, reply_body(PID), self.exp(), ledger=self.ledger)))
        self.assertEqual(self.row()["status"], "answered")
        out = [o for o in H.resume(self.root, ledger=self.ledger) if o[0] == "intake"]
        self.assertEqual(out[0][2], "completed", out)
        self.assertEqual(self.row()["status"], "answered")

    def test_g0_fail_on_resume_after_promotion_blocks_intake(self):                     # rc2-fail
        self.start()
        self.assertTrue(crash("readiness", lambda: H.intake(self.root, PID, reply_body(PID), self.exp(), ledger=self.ledger)))
        self.assertEqual(self.row()["status"], "answered", "promoted before the interruption")
        F.wt(self.root, "docs/design_note.md", "Changed while the runner was down.\n")     # an input of the packet
        out = [o for o in H.resume(self.root, ledger=self.ledger) if o[0] == "intake"]
        self.assertTrue(out and out[0][2].startswith("STOP"), out)
        self.assertEqual(self.row()["status"], "captured", "the stale promotion is withdrawn")


class ResumeClose(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("rc3m4-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_cached_close_does_not_survive_changed_inputs(self):                         # rc2-fail
        r = self.c.copy()
        led = H.ledger_path(r)
        self.assertTrue(crash("ledger", lambda: H.close(r, "G3S", H.ledger_prefix(led), ledger=led)))
        idx = F.rj(r, "artifacts/packets/index.json")       # a packet sent while the runner was down
        body, _ = F.bound_packet(r, "CASE-3-08")
        F.wt(r, "packets/grok/CASE-3-08.md", body)
        idx["packets"].append({"id": "CASE-3-08", "path": "packets/grok/CASE-3-08.md", "status": "sent",
                               "sha256": F.ref(r, "packets/grok/CASE-3-08.md")["sha256"]})
        F.wj(r, "artifacts/packets/index.json", idx)
        out = [o for o in H.resume(r, ledger=led) if o[0] == "close"]
        self.assertTrue(out and out[0][2].startswith("STOP"), out)

    def test_positive_control_cached_close_resumes_when_unchanged(self):
        r = self.c.copy()
        led = H.ledger_path(r)
        self.assertTrue(crash("ledger", lambda: H.close(r, "G3S", H.ledger_prefix(led), ledger=led)))
        out = [o for o in H.resume(r, ledger=led) if o[0] == "close"]
        self.assertEqual(out[0][2], "completed", out)


if __name__ == "__main__":
    unittest.main()
