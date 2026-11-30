"""rc6 (review recheck v05, B1): the share/count kind check runs both ways.

rc5 refused a share measure against a plain count, but accepted a count measure when the owner stated a share in words
("the covered customer share is at least 0.9"): a count of 1 then passed 1 >= 0.9 although the share was 0.01. rc6 reads
how the owner states the number: a percentage, 'X out of Y' (or 'of every', 'in every', 'per'), or a decimal under 1
with a share word is a share, and a count measure is refused; a plain number with no share word is a count, and a share
measure is refused; a share word with a plain number is ambiguous and the ruling is invalid (it escalates).
Synthetic projects only. Tests marked rc5-fail fail on rc5 (5ad97c3) and pass on rc6."""
from __future__ import annotations

import unittest

from gates import feasibility_ruling as FR
from gates.tests.slim_bases import failed
from gates.tests.test_fix_v01_rc4_b1_bounds import ESC, RULING_CHECK, _Bounds


class WordedShare(_Bounds):
    WORDS = ("Feasibility ruling: if active customer status is partly confirmed for a customer share of at least 0.9, proceed "
             "and state that limit. Anything else comes back to me.")
    QUOTE = "if active customer status is partly confirmed for a customer share of at least 0.9, proceed and state that limit"
    LIMIT = "active customer status is partly confirmed for a customer share of at least 0.9"

    def g2f(self, **kw):
        kw.setdefault("confirmed", "partly")
        kw.setdefault("feas", "partly")
        kw.setdefault("accept", ("partly",))
        return super().g2f(**kw)

    def test_count_measure_against_a_worded_share_is_invalid(self):                       # rc5-fail
        rec = self.g2f(bound={"measure": "confirmed_customer_count", "min": 0.9}, measured={"confirmed_customer_count": 1})
        self.assertIn(RULING_CHECK, failed(rec))
        det = [c["detail"] for c in rec["checks"] if c["check"] == RULING_CHECK][0]
        # rc8: a decimal next to a share word is no longer read as a share (fixed grammar); it is ambiguous, still invalid
        self.assertIn("state 0.9 as a plain number", det)

    def test_share_measure_within_escalates_under_the_fixed_grammar(self):
        # rc8 (review recheck v07, B1): "a customer share of at least 0.9" is outside the fixed grammar (a share is N% or
        # 'N out of M'), so the ruling is invalid and the limit escalates to the owner (was: proceeds on rc6/rc7)
        rec = self.g2f(bound={"measure": "confirmed_customer_share", "min": 0.9}, measured={"confirmed_customer_share": {"count": 95, "of": 100}})
        self.assertIn(RULING_CHECK, failed(rec))
        self.assertIn(ESC, failed(rec))

    def test_share_measure_below_escalates(self):
        rec = self.g2f(bound={"measure": "confirmed_customer_share", "min": 0.9}, measured={"confirmed_customer_share": {"count": 50, "of": 100}})
        self.assertIn(ESC, failed(rec))           # rc8: escalates because the ruling is invalid (fixed grammar)


class OutOf(_Bounds):
    WORDS = ("Feasibility ruling: if active customer status is missing for no more than 3 out of 100 customers, proceed "
             "and state that limit. Anything else comes back to me.")
    QUOTE = "if active customer status is missing for no more than 3 out of 100 customers, proceed and state that limit"
    LIMIT = "active customer status is missing for no more than 3 out of 100 customers"

    def test_count_measure_against_x_out_of_y_is_invalid(self):                           # rc5-fail
        rec = self.g2f(bound={"measure": "missing_customers", "max": 3}, measured={"missing_customers": 3})
        self.assertIn(RULING_CHECK, failed(rec))


class Helpers(unittest.TestCase):
    def test_owner_states(self):                                                           # rc5-fail
        # rc8: a decimal next to a share word is ambiguous (fixed grammar), never read as a share
        self.assertEqual(FR.owner_states("customer share of at least 0.9", 0.9, "customer share of at least 0.9"), "ambiguous")
        self.assertEqual(FR.owner_states("no more than 3 out of 100", 3, ""), "share")
        self.assertEqual(FR.owner_states("no more than 10%", 10, ""), "share")
        self.assertEqual(FR.owner_states("no more than 10 customers", 10, "no more than 10 customers"), "count")
        self.assertEqual(FR.owner_states("a share of at most 10", 10, "a share of at most 10"), "ambiguous")

    def test_kind_check_both_ways(self):
        w = "covered customer share is at least 0.9"
        self.assertIsNotNone(FR.measure_kind_problem("covered_customer_count", 0.9, w, w))
        self.assertIsNotNone(FR.measure_kind_problem("covered_customer_share", 0.9, w, w))   # rc8: ambiguous both ways
        c = "no more than 10 missing customers"
        self.assertIsNotNone(FR.measure_kind_problem("missing_share", 10, c, c))
        self.assertIsNone(FR.measure_kind_problem("missing_customers", 10, c, c))


if __name__ == "__main__":
    unittest.main()
