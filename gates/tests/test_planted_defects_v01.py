"""Planted-defect suite (5): the defects the frozen pin let through or that a live practice run caught, planted on a
good synthetic project. Each must be caught by the named gate check. Expected: 5/5 caught.

1. Wait-trigger numbers inside the Stage 2 threshold (practice run 2026-11-23, G2 F5) -> G2 threshold trace FAIL.
2. Refusal-worded Stage 3 approval (probe P1)  -> G3 FAIL.   3. Stage 3 approval dated 2020 (probe P2) -> G3 FAIL.
4. Refusal-worded Stage 5 approval (probe P3)  -> G5 FAIL.   5. Stage 5 approval dated 2020 (probe P4) -> G5 FAIL.
"""
from __future__ import annotations

import shutil
import unittest

from gates.run import run_gate
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, build_through_g4d, check_result, failed, tmpdir


@unittest.skipUnless(F.r_available(), "Rscript and the R repo (GATES_R_REPO) are needed")
class PlantedDefects(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("planted-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_1_wait_trigger_in_threshold(self):
        r = self.c.copy()
        d = F.rj(r, "artifacts/stage2_framing.json")
        d["threshold"] = ("Expand when the total is above 10. Wait trigger (owner, S1-C18 / ST1-40): a drop between 15% and "
                          "25%, within 5 points of the line.")
        F.wj(r, "artifacts/stage2_framing.json", d)
        rec = run_gate("G2", r, record=False)
        c = check_result(rec, "Framing threshold traced to the brief or an owner capture")
        self.assertEqual((rec["result"], c["result"]), ("FAIL", "FAIL"))

    def test_2_refusal_design_approval(self):
        r = self.c.copy()
        F.approve_design(r, text="I do not approve this design; hold it.")
        rec = run_gate("G3", r, record=False)
        self.assertEqual(rec["result"], "FAIL")
        self.assertIn("Owner design approval: plain approval words", failed(rec))

    def test_3_design_approval_2020(self):
        r = self.c.copy()
        F.approve_design(r, timestamp="2020-01-01T00:00:00-06:00")
        rec = run_gate("G3", r, record=False)
        self.assertEqual(rec["result"], "FAIL")
        self.assertIn("Owner design approval: strictly later than the previous stage and not in the future", failed(rec))

    def test_4_refusal_finish_approval(self):
        r = self.c.copy()
        F.approve_finish(r, text="Not approved. Do not send this package.")
        rec = run_gate("G5", r, record=False)
        self.assertEqual(rec["result"], "FAIL")
        self.assertIn("Owner finish approval: plain approval words", failed(rec))

    def test_5_finish_approval_2020(self):
        r = self.c.copy()
        F.approve_finish(r, timestamp="2020-01-01T00:00:00-06:00")
        rec = run_gate("G5", r, record=False)
        self.assertEqual(rec["result"], "FAIL")
        self.assertIn("Owner finish approval: strictly later than the previous stage and not in the future", failed(rec))


if __name__ == "__main__":
    unittest.main()
