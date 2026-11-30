"""rc3 review B1: the level word must be in the clause of the owner's quote that names the term, and a bound's direction
(max vs min) must be the one the owner's words state, so "at most 10" recorded as min 10 cannot pass.

Synthetic projects only. Tests marked rc2-fail fail on rc2 (f5c2108) and pass on rc3."""
from __future__ import annotations

import shutil
import unittest

from gates import feasibility_ruling as FR
from gates.run import run_gate
from gates.tests import fixture_project as F
from gates.tests import test_fix_v01_item5_lock_split as I5
from gates.tests.slim_bases import Copies, build_stage12, failed, tmpdir

WORDS = ("Feasibility ruling: if active customer status is missing for at most 10% of customers, proceed and state that "
         "limit; order amount can only be partly confirmed. Anything else comes back to me.")
QUOTE = ("if active customer status is missing for at most 10% of customers, proceed and state that limit; order amount "
         "can only be partly confirmed")
LIMIT = "active customer status is missing for at most 10% of customers"
RULING_CHECK = "Owner's conditional 2F ruling captured at the Stage 2 lock"
ESC = "Owner decision on partly/no"


class ClauseAndDirection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("rc3b1-")
        old = (F.CHAT2, F.add_live_stakeholder)
        chat = [F.CHAT2[0], ("S2-M02R", "owner", "2026-11-09T10:04:00-06:00", WORDS),
                ("S2-M03", "owner", "2026-11-09T10:05:00-06:00", "Approved, lock the framing.")]

        def live(root):
            F.wt(root, "inputs/public/brief.md", F.BRIEF)
            F.wt(root, "inputs/stakeholder/persona.md", F.PERSONA)
            F.render_receipt_views(root, "1", "2")
            F.add_conversation(root, "1", F.CHAT1, F.STATEMENTS1, "S1-M04", "Confirm Stage 1 as written, lock it.")
            F.add_conversation(root, "2", chat, F.STATEMENTS2, "S2-M03", "Approved, lock the framing.")
        try:
            F.add_live_stakeholder = live
            base = build_stage12(cls.tmp)
        finally:
            F.CHAT2, F.add_live_stakeholder = old
        for g in ("G1", "G2"):
            rec = run_gate(g, base)
            assert rec["result"] == "PASS", (g, failed(rec))
        cls.c = Copies(base)
        cls.h = I5.FeasibilityRuling("test_within_conditions_proceeds_without_pause")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def g2f(self, **kw):
        kw.setdefault("quote", QUOTE)
        kw.setdefault("limit", LIMIT)
        kw.setdefault("rec_limit", LIMIT)
        return run_gate("G2F", self.h.project(base=self.c.copy(), **kw), record=False)

    def test_positive_control_at_most_recorded_as_max_within(self):
        rec = self.g2f(confirmed="no", feas="no", accept=("no",), bound={"measure": "share_missing", "max": 10},
                       measured={"share_missing": {"count": 8, "of": 100}})
        self.assertEqual(rec["result"], "PASS", failed(rec))

    def test_at_most_measured_above_escalates(self):
        rec = self.g2f(confirmed="no", feas="no", accept=("no",), bound={"measure": "share_missing", "max": 10},
                       measured={"share_missing": {"count": 15, "of": 100}})
        self.assertIn(ESC, failed(rec))

    def test_at_most_misrecorded_as_min_is_invalid(self):                                # rc2-fail
        rec = self.g2f(confirmed="no", feas="no", accept=("no",), bound={"measure": "share_missing", "min": 10},
                       measured={"share_missing": {"count": 50, "of": 100}})
        self.assertNotEqual(rec["result"], "PASS")
        self.assertIn(RULING_CHECK, failed(rec))

    def test_level_word_only_in_another_terms_clause_is_invalid(self):                   # rc2-fail
        # "partly" is in the order amount clause; the active customer status clause only allows "no" (missing)
        rec = self.g2f(confirmed="partly", feas="partly", accept=("partly",))
        self.assertIn(RULING_CHECK, failed(rec))

    def test_direction_helper(self):
        self.assertEqual(FR.bound_direction("missing for at most 10% of customers", 10), {"max"})
        self.assertEqual(FR.bound_direction("at least 10 orders recorded", 10), {"min"})
        self.assertEqual(FR.bound_direction("10% or less of customers", 10), {"max"})
        self.assertEqual(FR.bound_direction("about 10 customers", 10), set())


if __name__ == "__main__":
    unittest.main()
