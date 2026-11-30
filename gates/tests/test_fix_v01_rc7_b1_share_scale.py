"""rc7 (review recheck v06, B1 scale): a share is compared on one scale.

rc6 matched the kind but compared the measured number with the owner's number as written, so "no more than 3 out of 100
customers" recorded as max 3 accepted an honest fractional measurement 0.20 (20%, far above 3%). rc7: the owner's share
is converted to a fraction of 1 (10% -> 0.10, 3 out of 100 -> 0.03, a decimal under 1 with a share word -> itself), and a
share measurement is recorded as {"count": n, "of": d}, so neither side's scale is guessed; a bare number for a share
measure is refused (the limit escalates). Counts are unchanged. Synthetic projects only. Tests marked rc6-fail fail on rc6
(417bf77) and pass on rc7."""
from __future__ import annotations

import unittest

from gates import feasibility_ruling as FR
from gates.tests.slim_bases import failed
from gates.tests.test_fix_v01_rc4_b1_bounds import ESC, RULING_CHECK, _Bounds


class OutOfHundred(_Bounds):
    WORDS = ("Feasibility ruling: if active customer status is missing for no more than 3 out of 100 customers, proceed "
             "and state that limit. Anything else comes back to me.")
    QUOTE = "if active customer status is missing for no more than 3 out of 100 customers, proceed and state that limit"
    LIMIT = "active customer status is missing for no more than 3 out of 100 customers"
    B = {"measure": "missing_customer_share", "max": 3}

    def test_bare_fraction_measurement_is_not_passed(self):                              # rc6-fail
        rec = self.g2f(bound=self.B, measured={"missing_customer_share": 0.20})
        self.assertNotEqual(rec["result"], "PASS")
        self.assertIn(ESC, failed(rec))

    def test_twenty_of_hundred_escalates(self):                                          # rc6-fail
        rec = self.g2f(bound=self.B, measured={"missing_customer_share": {"count": 20, "of": 100}})
        self.assertNotIn(RULING_CHECK, failed(rec))
        self.assertIn(ESC, failed(rec))

    def test_two_of_hundred_proceeds(self):                                              # rc6-fail
        rec = self.g2f(bound=self.B, measured={"missing_customer_share": {"count": 2, "of": 100}})
        self.assertEqual(rec["result"], "PASS", failed(rec))

    def test_thirty_of_thousand_is_at_the_limit_and_proceeds(self):                      # rc6-fail
        rec = self.g2f(bound=self.B, measured={"missing_customer_share": {"count": 30, "of": 1000}})
        self.assertEqual(rec["result"], "PASS", failed(rec))


class Percent(_Bounds):
    WORDS = ("Feasibility ruling: if active customer status is missing for no more than 10% of customers, proceed and "
             "state that limit. Anything else comes back to me.")
    QUOTE = "if active customer status is missing for no more than 10% of customers, proceed and state that limit"
    LIMIT = "active customer status is missing for no more than 10% of customers"
    B = {"measure": "share_missing", "max": 10}

    def test_percent_owner_with_fraction_measured_above_escalates(self):                 # rc6-fail
        rec = self.g2f(bound=self.B, measured={"share_missing": 0.12})
        self.assertNotEqual(rec["result"], "PASS")
        rec = self.g2f(bound=self.B, measured={"share_missing": {"count": 12, "of": 100}})
        self.assertIn(ESC, failed(rec))

    def test_malformed_share_measurement_escalates(self):                                # rc6-fail
        rec = self.g2f(bound=self.B, measured={"share_missing": {"count": 5, "of": 0}})
        self.assertIn(ESC, failed(rec))


class Helpers(unittest.TestCase):
    def test_owner_fraction(self):                                                       # rc6-fail
        self.assertAlmostEqual(FR.owner_fraction("no more than 10% of customers", 10, ""), 0.10)
        self.assertAlmostEqual(FR.owner_fraction("no more than 3 out of 100 customers", 3, ""), 0.03)
        self.assertAlmostEqual(FR.owner_fraction("no more than 3 per thousand customers", 3, ""), 0.003)
        self.assertAlmostEqual(FR.owner_fraction("a share of at least 0.9", 0.9, "a share of at least 0.9"), 0.9)
        self.assertIsNone(FR.owner_fraction("no more than 10 customers", 10, "no more than 10 customers"))

    def test_measured_share(self):                                                       # rc6-fail
        self.assertEqual(FR.measured_share({"count": 1, "of": 4}), (0.25, None))
        self.assertIsNotNone(FR.measured_share(0.25)[1])
        self.assertIsNotNone(FR.measured_share({"count": 5, "of": 4})[1])


if __name__ == "__main__":
    unittest.main()
