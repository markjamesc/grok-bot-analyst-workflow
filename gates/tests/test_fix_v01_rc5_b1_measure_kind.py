"""rc5 (review recheck v04, B1): the 2F bound's measure must match how the owner states the number, and an invalid
ruling no longer blocks G2F once the owner's escalated decision is captured.

- A share/rate measure needs the owner's number stated as a percentage (or his own share/rate word); a count measure needs a
  number not stated as one. rc4 ignored generic words, so "no more than 10 missing customers" could be checked against
  missing_share (5% measured, 5 <= 10, proceeds) although 50 customers were missing.
- Measure words match their ordinary plural or singular (row_count against "rows").
- rc4 left the invalid-ruling check failing even after the owner decided in his captured words, so an unparseable but
  honest ruling broke a normal run. rc5: the captured decision governs; without it the ruling still fails and escalates.
Synthetic projects only. Tests marked rc4-fail fail on rc4 (6e0f647) and pass on rc5."""
from __future__ import annotations

import unittest

from gates import feasibility_ruling as FR
from gates.run import run_gate
from gates.tests.slim_bases import failed
from gates.tests.test_fix_v01_rc2_b1_feasibility import capture_2f
from gates.tests.test_fix_v01_rc4_b1_bounds import ESC, RULING_CHECK, _Bounds


class CountLimit(_Bounds):
    WORDS = ("Feasibility ruling: if active customer status is missing for no more than 10 customers, proceed and "
             "state that limit. Anything else comes back to me.")
    QUOTE = "if active customer status is missing for no more than 10 customers, proceed and state that limit"
    LIMIT = "active customer status is missing for no more than 10 customers"

    def test_count_limit_recorded_against_a_share_measure_is_invalid(self):               # rc4-fail
        rec = self.g2f(bound={"measure": "missing_share", "max": 10}, measured={"missing_share": {"count": 5, "of": 100}})
        self.assertIn(RULING_CHECK, failed(rec))
        det = [c["detail"] for c in rec["checks"] if c["check"] == RULING_CHECK][0]
        self.assertIn("is a share/rate but the owner states 10 as a count", det)

    def test_count_limit_against_a_count_measure_proceeds(self):
        rec = self.g2f(bound={"measure": "missing_customers", "max": 10}, measured={"missing_customers": 10})
        self.assertEqual(rec["result"], "PASS", failed(rec))

    def test_count_limit_against_a_count_measure_above_escalates(self):
        rec = self.g2f(bound={"measure": "missing_customers", "max": 10}, measured={"missing_customers": 50})
        self.assertNotIn(RULING_CHECK, failed(rec))
        self.assertIn(ESC, failed(rec))

    def test_invalid_ruling_with_the_owner_captured_decision_passes(self):                # rc4-fail
        r = self.c.copy()
        w = "Proceed with the missing status as measured."
        od = {"decision": "proceed", "approval_text": w, "approval_timestamp": "2026-11-09T10:30:00-06:00",
              "capture": capture_2f(r, "D2F-RC5", "2026-11-09T10:30:00-06:00", w)}
        rec = run_gate("G2F", self.h.project(base=r, quote=self.QUOTE, limit=self.LIMIT, rec_limit=self.LIMIT,
                                             confirmed="no", feas="no", accept=("no",), owner_decision=od,
                                             bound={"measure": "missing_share", "max": 10}, measured={"missing_share": {"count": 5, "of": 100}}),
                       record=False)
        self.assertEqual(rec["result"], "PASS", failed(rec))
        det = [c["detail"] for c in rec["checks"] if c["check"] == RULING_CHECK][0]
        self.assertIn("the owner's captured decision governs", det)

    def test_invalid_ruling_without_a_decision_still_fails_and_escalates(self):
        rec = self.g2f(bound={"measure": "missing_share", "max": 10}, measured={"missing_share": {"count": 5, "of": 100}})
        self.assertIn(RULING_CHECK, failed(rec))
        self.assertIn(ESC, failed(rec))


class PercentLimit(_Bounds):
    WORDS = ("Feasibility ruling: if active customer status is missing for no more than 10% of customers, proceed and "
             "state that limit. Anything else comes back to me.")
    QUOTE = "if active customer status is missing for no more than 10% of customers, proceed and state that limit"
    LIMIT = "active customer status is missing for no more than 10% of customers"

    def test_percent_limit_recorded_against_a_count_measure_is_invalid(self):             # rc4-fail
        rec = self.g2f(bound={"measure": "missing_customers", "max": 10}, measured={"missing_customers": 8})
        self.assertIn(RULING_CHECK, failed(rec))

    def test_percent_limit_against_a_share_measure_proceeds(self):
        rec = self.g2f(bound={"measure": "share_missing", "max": 10}, measured={"share_missing": {"count": 10, "of": 100}})
        self.assertEqual(rec["result"], "PASS", failed(rec))


class Helpers(unittest.TestCase):
    def test_measure_words_match_plural_or_singular(self):                                # rc4-fail
        self.assertTrue(FR.measure_named("row_count", "up to 10 rows")[0])
        self.assertTrue(FR.measure_named("missing_categories", "missing for at most 2 category")[0])
        self.assertFalse(FR.measure_named("order_amount", "up to 10 rows")[0])

    def test_number_is_percent(self):
        self.assertTrue(FR.number_is_percent("no more than 10% of customers", 10))
        self.assertFalse(FR.number_is_percent("no more than 10 percent of customers", 10))   # rc8: only the % sign
        self.assertFalse(FR.number_is_percent("no more than 10 customers", 10))


if __name__ == "__main__":
    unittest.main()
