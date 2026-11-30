"""rc4 (review recheck v03r2, B1 residual): Stage 2F bounds read the owner's words exactly.

- "no more than" / "not more than" are max and "no less than" / "not less than" are min (rc3 read both directions and
  refused the ruling);
- "less than 10" is strict: recorded as max_exclusive, and a measured 10 is outside (rc3 accepted it as max 10);
- the bound's measure must be named in the owner's words (rc3 never compared the measure name).
Synthetic projects only. Tests marked rc3-fail fail on rc3 (5cc198a) and pass on rc4."""
from __future__ import annotations

import shutil
import unittest

from gates import feasibility_ruling as FR
from gates.run import run_gate
from gates.tests import fixture_project as F
from gates.tests import test_fix_v01_item5_lock_split as I5
from gates.tests.slim_bases import Copies, build_stage12, failed, tmpdir

RULING_CHECK = "Owner's conditional 2F ruling captured at the Stage 2 lock"
ESC = "Owner decision on partly/no"


def _base(tmp, words):
    old = (F.CHAT2, F.add_live_stakeholder)
    chat = [F.CHAT2[0], ("S2-M02R", "owner", "2026-11-09T10:04:00-06:00", words),
            ("S2-M03", "owner", "2026-11-09T10:05:00-06:00", "Approved, lock the framing.")]

    def live(root):
        F.wt(root, "inputs/public/brief.md", F.BRIEF)
        F.wt(root, "inputs/stakeholder/persona.md", F.PERSONA)
        F.render_receipt_views(root, "1", "2")
        F.add_conversation(root, "1", F.CHAT1, F.STATEMENTS1, "S1-M04", "Confirm Stage 1 as written, lock it.")
        F.add_conversation(root, "2", chat, F.STATEMENTS2, "S2-M03", "Approved, lock the framing.")
    try:
        F.add_live_stakeholder = live
        base = build_stage12(tmp)
    finally:
        F.CHAT2, F.add_live_stakeholder = old
    for g in ("G1", "G2"):
        rec = run_gate(g, base)
        assert rec["result"] == "PASS", (g, failed(rec))
    return Copies(base)


class _Bounds(unittest.TestCase):
    WORDS = QUOTE = LIMIT = ""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("rc4b1-")
        cls.c = _base(cls.tmp, cls.WORDS)
        cls.h = I5.FeasibilityRuling("test_within_conditions_proceeds_without_pause")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def g2f(self, **kw):
        kw.setdefault("quote", self.QUOTE)
        kw.setdefault("limit", self.LIMIT)
        kw.setdefault("rec_limit", self.LIMIT)
        kw.setdefault("confirmed", "no")
        kw.setdefault("feas", "no")
        kw.setdefault("accept", ("no",))
        return run_gate("G2F", self.h.project(base=self.c.copy(), **kw), record=False)


class NoMoreThan(_Bounds):
    WORDS = ("Feasibility ruling: if active customer status is missing for no more than 10% of customers, proceed and "
             "state that limit. Anything else comes back to me.")
    QUOTE = "if active customer status is missing for no more than 10% of customers, proceed and state that limit"
    LIMIT = "active customer status is missing for no more than 10% of customers"

    def test_no_more_than_recorded_as_max_is_valid_and_within(self):                       # rc3-fail
        rec = self.g2f(bound={"measure": "share_missing", "max": 10}, measured={"share_missing": {"count": 10, "of": 100}})
        self.assertEqual(rec["result"], "PASS", failed(rec))

    def test_no_more_than_measured_above_escalates(self):
        rec = self.g2f(bound={"measure": "share_missing", "max": 10}, measured={"share_missing": {"count": 11, "of": 100}})
        self.assertNotIn(RULING_CHECK, failed(rec))
        self.assertIn(ESC, failed(rec))

    def test_measure_not_named_in_the_owner_words_is_invalid(self):                        # rc3-fail
        rec = self.g2f(bound={"measure": "order_amount_missing", "max": 10}, measured={"order_amount_missing": 5})
        self.assertIn(RULING_CHECK, failed(rec))
        det = [c["detail"] for c in rec["checks"] if c["check"] == RULING_CHECK][0]
        self.assertIn("is not named in the owner's words", det)


class LessThan(_Bounds):
    WORDS = ("Feasibility ruling: if active customer status is missing for less than 10% of customers, proceed and "
             "state that limit. Anything else comes back to me.")
    QUOTE = "if active customer status is missing for less than 10% of customers, proceed and state that limit"
    LIMIT = "active customer status is missing for less than 10% of customers"

    def test_less_than_recorded_as_inclusive_max_is_invalid(self):                         # rc3-fail
        # rc3 accepted max 10 here, so a measured 10 (not less than 10) proceeded without the owner
        rec = self.g2f(bound={"measure": "share_missing", "max": 10}, measured={"share_missing": {"count": 10, "of": 100}})
        self.assertIn(RULING_CHECK, failed(rec))

    def test_less_than_as_max_exclusive_measured_at_the_limit_escalates(self):
        rec = self.g2f(bound={"measure": "share_missing", "max_exclusive": 10}, measured={"share_missing": {"count": 10, "of": 100}})
        self.assertNotIn(RULING_CHECK, failed(rec))
        self.assertIn(ESC, failed(rec))

    def test_less_than_as_max_exclusive_measured_below_proceeds(self):                    # rc3-fail
        rec = self.g2f(bound={"measure": "share_missing", "max_exclusive": 10}, measured={"share_missing": {"count": 19, "of": 200}})
        self.assertEqual(rec["result"], "PASS", failed(rec))


class DirectionHelper(unittest.TestCase):
    def test_negated_comparatives_read_one_direction(self):                                # rc3-fail
        self.assertEqual(FR.bound_direction("missing for no more than 10% of customers", 10), {"max"})
        self.assertEqual(FR.bound_direction("not more than 10 orders", 10), {"max"})
        self.assertEqual(FR.bound_direction("no less than 90% recorded", 90), {"min"})
        self.assertEqual(FR.bound_direction("not less than 90% recorded", 90), {"min"})

    def test_strict_comparatives_are_exclusive(self):                                      # rc3-fail
        self.assertEqual(FR.bound_direction("less than 10% missing", 10), {"max_exclusive"})
        self.assertEqual(FR.bound_direction("under 10% missing", 10), {"max_exclusive"})
        self.assertEqual(FR.bound_direction("more than 3 orders", 3), {"min_exclusive"})

    def test_inclusive_forms_unchanged(self):
        self.assertEqual(FR.bound_direction("missing for at most 10% of customers", 10), {"max"})
        self.assertEqual(FR.bound_direction("at least 10 orders recorded", 10), {"min"})
        self.assertEqual(FR.bound_direction("10% or less of customers", 10), {"max"})
        self.assertEqual(FR.bound_direction("about 10 customers", 10), set())


if __name__ == "__main__":
    unittest.main()
