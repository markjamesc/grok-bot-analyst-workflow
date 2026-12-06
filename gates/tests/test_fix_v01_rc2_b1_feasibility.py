"""rc2 review finding B1: the Stage 2F conditional ruling enforces the owner's actual conditions.

Each test here FAILs on rc1 (deedf82) and PASSes on rc2. Self-contained (no rc2-only helpers) so it runs on rc1 too.
Synthetic projects only; no case data."""
from __future__ import annotations

import os
import shutil
import unittest

from gates.run import run_gate
from gates.tests import fixture_project as F
from gates.tests import test_fix_v01_item5_lock_split as I5
from gates.tests.slim_bases import Copies, build_stage12, failed, tmpdir

FEAS = "artifacts/stage2f_feasibility.json"
LIMIT = "active customer status can only be partly confirmed from the data"
RULING_CHECK = "Owner's conditional 2F ruling captured at the Stage 2 lock"


def capture_2f(root, cid, ts, words, speaker="owner"):
    """An owner capture under captures/stage2F_owner/ in the layout gates.approval capture writes."""
    rel = f"captures/stage2F_owner/{cid}.txt"
    F.wt(root, rel, f"CAPTURE_ID: {cid}\nSTAGE: 2F\nSPEAKER: {speaker}\nTIMESTAMP: {ts}\n---\n{words}")
    return {"path": rel, "sha256": F.sha(os.path.join(root, rel))}


class RulingEnforcesConditions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        I5.FeasibilityRuling.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def project(self, confirmed="partly", feas="partly", accept=("partly",), limit=LIMIT, rec_limit=LIMIT, bound=None,
                measured=None, owner_decision=None, quote=I5.QUOTE, r=None):
        r = r or self.c.copy()
        t1 = {"term": "active customer status", "confirmed": confirmed, "meaning_holds": True, "reason": "status flag only partly populated"}
        if rec_limit is not None:
            t1["limit"] = rec_limit
        if measured is not None:
            t1["measured"] = measured
        F.add_feasibility(r, feas=feas, extra_q={"terms": [t1, {"term": "order amount", "confirmed": "yes"}]})
        if owner_decision is not None:
            d = F.rj(r, FEAS)
            d["owner_decision"] = owner_decision
            F.wj(r, FEAS, d)
            F.review(r, "artifacts/stage2f/reviews/risk_reviewer_feasibility.json", "risk_reviewer", [FEAS])
        cond = {"term": "active customer status", "accept": list(accept), "limit": limit}
        if bound is not None:
            cond["bound"] = bound
        F.wj(r, "artifacts/stage2_feasibility_ruling.json", {"capture": "S2-M02R", "quote": quote, "conditions": [cond]})
        return run_gate("G2F", r, record=False)

    # -- the line: within the stated limit proceeds (positive control)
    def test_within_stated_limit_proceeds(self):
        rec = self.project()
        self.assertEqual(rec["result"], "PASS", failed(rec))

    # -- same term and level, but the recorded limit is not the owner's stated limit -> escalates
    def test_same_term_outside_limit_escalates(self):
        rec = self.project(rec_limit="status missing for most customers")
        self.assertIn("Owner decision on partly/no", failed(rec))

    def test_same_term_no_limit_recorded_escalates(self):
        rec = self.project(rec_limit=None)
        self.assertIn("Owner decision on partly/no", failed(rec))

    # -- accept levels are tied to the owner's words: "no" cannot ride on words that only allow "partly"
    def test_accept_no_not_in_owner_words_invalid(self):
        rec = self.project(confirmed="no", feas="no", accept=("no",))
        self.assertIn(RULING_CHECK, failed(rec))

    # -- the limit itself must be the owner's words
    def test_limit_not_in_owner_words_invalid(self):
        rec = self.project(limit="anything up to half the customers", rec_limit="anything up to half the customers")
        self.assertIn(RULING_CHECK, failed(rec))

    # -- numeric bound: the number must be the owner's, and the measured value is checked against it
    def test_bound_number_not_stated_invalid(self):
        rec = self.project(bound={"measure": "share_unconfirmed", "max": 0.5}, measured={"share_unconfirmed": 0.1})
        self.assertIn(RULING_CHECK, failed(rec))

    # -- an explicit owner stop is honoured in the within-conditions branch
    def test_owner_stop_honoured_within_conditions(self):
        r = self.c.copy()
        od = {"decision": "stop", "approval_text": "Stop the run here.", "approval_timestamp": "2026-11-09T11:00:00-06:00",
              "capture": capture_2f(r, "D2F-STOP", "2026-11-09T11:00:00-06:00", "Stop the run here.")}
        rec = self.project(owner_decision=od, r=r)
        self.assertIn("Owner decided to proceed", failed(rec))

    # -- escalation needs the owner's captured words, not approval text plus a timestamp
    def test_escalation_uncaptured_text_fails(self):
        od = {"decision": "proceed", "approval_text": "Proceed with the missing status limit stated.",
              "approval_timestamp": "2026-11-09T10:30:00-06:00"}
        rec = self.project(confirmed="no", feas="no", owner_decision=od)
        self.assertIn("Owner decision on partly/no", failed(rec))

    def test_escalation_capture_by_stakeholder_fails(self):
        r = self.c.copy()
        w = "Proceed with the missing status limit stated."
        od = {"decision": "proceed", "approval_text": w, "approval_timestamp": "2026-11-09T10:30:00-06:00",
              "capture": capture_2f(r, "D2F-SH", "2026-11-09T10:30:00-06:00", w, speaker="stakeholder")}
        rec = self.project(confirmed="no", feas="no", owner_decision=od, r=r)
        self.assertIn("Owner decision on partly/no", failed(rec))

    def test_escalation_with_captured_owner_words_passes(self):
        r = self.c.copy()
        w = "Proceed with the missing status limit stated."
        od = {"decision": "proceed", "approval_text": w, "approval_timestamp": "2026-11-09T10:30:00-06:00",
              "capture": capture_2f(r, "D2F-OK", "2026-11-09T10:30:00-06:00", w)}
        rec = self.project(confirmed="no", feas="no", owner_decision=od, r=r)
        self.assertEqual(rec["result"], "PASS", failed(rec))


if __name__ == "__main__":
    unittest.main()
