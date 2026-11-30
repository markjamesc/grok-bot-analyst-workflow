"""FIX_PLAN_v01 item 1: shared readiness function (PASS/FAIL/PENDING with due phases) and the full prelock.

Synthetic projects only (R-valid receipts from the R repo's own writers, as in fixture_project); no case data."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest

from gates import lockprecheck as LP
from gates import readiness as RD
from gates import receipt as RC
from gates.run import run_gate
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, build_through_g4d, tmpdir

PKG = F.PKG
LOCK_PREFIXES = ("Owner design approval", "Owner approved the exact design hash", "Stage 3 technical lock")


def _edit(r, rel, fn):
    d = F.rj(r, rel)
    fn(d)
    F.wj(r, rel, d)


class Readiness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("fix1-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def status(self, rec, name):
        hit = [c for c in rec["checks"] if c["check"] == name]
        self.assertTrue(hit, f"no readiness check {name!r}")
        return hit[0]

    # -------------------------------------------------------------- positive control
    def test_good_project_prelock_pass_nothing_pending(self):
        rec = RD.design_readiness_checks(self.c.copy(), "prelock")
        self.assertEqual(rec["result"], "PASS", [c for c in rec["checks"] if c["result"] != "PASS"])
        self.assertEqual(rec["counts"]["PENDING"], 0)
        self.assertGreater(rec["counts"]["PASS"], 100)

    def test_same_ids_and_results_from_all_three_entry_points(self):
        r = self.c.copy()
        rd = RD.design_readiness_checks(r, "prelock")
        ids = [c["check"] for c in rd["checks"]]
        g3 = run_gate("G3", r, record=False)
        g3_core = [c for c in g3["checks"] if not c["check"].startswith(LOCK_PREFIXES)]
        self.assertEqual([c["check"] for c in g3_core], ids, "G3 runs the same checks under the same ids")
        self.assertEqual([c["result"] for c in g3_core], [c["result"] for c in rd["checks"]])
        pc = RC.precheck(r, "3")
        by = {c["check"]: c["result"] for c in pc}
        self.assertTrue(set(ids) <= set(by), "receipt check --stage 3 lists every readiness id")
        self.assertEqual([by[i] for i in ids], [c["result"] for c in rd["checks"]])
        lp = LP.run(r)
        self.assertEqual(lp["readiness"]["result"], rd["result"])
        self.assertEqual(lp["readiness"]["counts"], rd["counts"])

    # -------------------------------------------------------------- O-type (practice_v04 O1-O8) replay
    def test_o_replay_missing_operations_ledger(self):
        r = self.c.copy()
        os.remove(os.path.join(r, "artifacts/operations/design.json"))
        # due at first send: a FAIL the moment the first packet goes out (never PENDING)
        early = RD.design_readiness_checks(r, "first_send")
        self.assertEqual(self.status(early, "R: Methodology operations ledger design")["result"], "FAIL")
        # review-role coverage waits for replies that do not exist yet: PENDING with its due phase before final review
        mid = RD.design_readiness_checks(r, "first_candidate")
        roles = [c for c in mid["checks"] if c["check"].startswith("R: Methodology review coverage design role ")]
        self.assertTrue(roles)
        self.assertTrue(all(c["result"] == "PENDING" and c["due"] == "final_review" for c in roles), roles)
        # at prelock nothing may be PENDING: every O-type check FAILs, the card and the lock precheck refuse
        pre = RD.design_readiness_checks(r, "prelock")
        self.assertEqual(pre["result"], "FAIL")
        self.assertEqual(pre["counts"]["PENDING"], 0)
        for c in roles:
            self.assertEqual(self.status(pre, c["check"])["result"], "FAIL")
        lp = LP.run(r)
        self.assertEqual(lp["result"], "FAIL")
        self.assertTrue(any(x.startswith("Readiness: R: Methodology operations ledger design") for x in lp["failing"]))
        self.assertFalse(all(c["result"] == "PASS" for c in RC.precheck(r, "3")))

    def test_malformed_existing_reply_fails_at_once(self):
        r = self.c.copy()
        o = F.rj(r, "artifacts/operations/design.json")
        rel = o["sends"][0]["reply"]["path"]
        full = os.path.join(r, rel)
        os.chmod(full, 0o644)
        with open(full, "a", encoding="utf-8") as fh:
            fh.write("\ntrailing text after the end marker\n")
        o["sends"][0]["reply"]["sha256"] = F.sha(full)
        F.wj(r, "artifacts/operations/design.json", o)
        rec = RD.design_readiness_checks(r, "first_send")          # intake not due yet, but the reply exists
        c = self.status(rec, f"R: Methodology review coverage design capture {o['sends'][0]['id']}")
        self.assertEqual(c["result"], "FAIL")
        self.assertEqual(c["due"], "intake")

    def test_send_without_reply_is_pending_until_intake(self):
        r = self.c.copy()
        o = F.rj(r, "artifacts/operations/design.json")
        s = dict(o["sends"][0], id="design-new-send", nonce="TEST-design-new")
        s.pop("reply"); s.pop("capture")
        o["sends"].append(s)
        F.wj(r, "artifacts/operations/design.json", o)
        early = RD.design_readiness_checks(r, "first_send")
        self.assertEqual(self.status(early, "R: Methodology review coverage design capture design-new-send")["result"], "PENDING")
        later = RD.design_readiness_checks(r, "intake")
        self.assertEqual(self.status(later, "R: Methodology review coverage design capture design-new-send")["result"], "FAIL")

    # -------------------------------------------------------------- M-type (practice_v04 M1-M4) replay
    def _m(self, fn):
        r = self.c.copy()
        _edit(r, "artifacts/stage3_locked_design.json", fn)
        return RD.design_readiness_checks(r, "first_candidate")

    def test_m1_exposure_booleans_fail_at_first_candidate(self):
        rec = self._m(lambda d: d["methodology"]["exposure"].update(data_seen=False, results_seen=False))
        self.assertEqual(self.status(rec, "R: Methodology prior exposure")["result"], "FAIL")

    def test_m2_sensitivity_target_relation_fails_at_first_candidate(self):
        def f(d):
            d["methodology"]["sensitivity"].update(required=True, specifications=[
                {"id": "S1", "justification": "alternative window", "target_id": "other", "relation": "robustness_vote"}])
        self.assertEqual(self.status(self._m(f), "R: Methodology sensitivity branches")["result"], "FAIL")

    def test_m3_exact_decision_fields_fail_at_first_candidate(self):
        rec = self._m(lambda d: d["methodology"].update(exact_decision_fields=["field_not_in_any_checkpoint"]))
        self.assertEqual(self.status(rec, "R: Methodology critical fields covered")["result"], "FAIL")

    def test_m4_checkpoint_coverage_fails_at_first_candidate(self):
        rec = self._m(lambda d: d["methodology"].update(checkpoint_coverage=["population", "results"]))
        self.assertEqual(self.status(rec, "R: Methodology checkpoint coverage")["result"], "FAIL")

    # -------------------------------------------------------------- the card and the CLI
    def test_card_withheld_while_any_g3_check_fails(self):
        r = self.c.copy()
        os.remove(os.path.join(r, "artifacts/operations/design.json"))
        p = subprocess.run([sys.executable, "-m", "gates.receipt", "check", r, "--stage", "3"], cwd=PKG, capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)
        self.assertIn('"card": null', p.stdout)
        self.assertIn("R: Methodology operations ledger design", p.stdout)

    def test_cli_no_record_prelock(self):
        r = self.c.copy()
        before = sorted(os.listdir(os.path.join(r, "artifacts/gates")))
        p = subprocess.run([sys.executable, "-m", "gates.readiness", r, "--stage", "3", "--phase", "prelock"], cwd=PKG,
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(before, sorted(os.listdir(os.path.join(r, "artifacts/gates"))), "the prelock writes no record")
        os.remove(os.path.join(r, "artifacts/operations/design.json"))
        p = subprocess.run([sys.executable, "-m", "gates.readiness", r, "--phase", "prelock"], cwd=PKG, capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)

    def test_unknown_phase_is_usage(self):
        with self.assertRaises(ValueError):
            RD.design_readiness_checks(self.c.base, "soon")


if __name__ == "__main__":
    unittest.main()
