"""rc8 (review recheck v07, B1): the owner's bound is read with one small fixed grammar, never with number words.

rc7 read "3 out of a million customers" as a share (the 'a ' after 'out of') but could not read the denominator, so the
bound fell back to 3 and an honest {count: 20, of: 100} passed. rc8 stops parsing number words: the owner's limit must hold
exactly one bound, digits with an optional %, or 'N out of M' with both in digits, next to a supported comparator phrase.
Anything else (number words such as 'a million' or 'ten', 'percent' spelled out, 'per' / 'of every' ratios, a second
number, a number glued to letters) makes the ruling invalid, so the limit escalates to the owner and his captured decision
governs. Synthetic projects only. Tests marked rc7-fail fail on rc7 (9fe3873) and pass on rc8."""
from __future__ import annotations

import unittest

from gates import feasibility_ruling as FR
from gates.tests.slim_bases import failed
from gates.tests.test_fix_v01_rc4_b1_bounds import ESC, RULING_CHECK, _Bounds


def _words(limit):
    return (f"Feasibility ruling: if active customer status is missing for {limit}, proceed and state that limit. "
            f"Anything else comes back to me.")


class AMillion(_Bounds):
    # v07 finding 1, reproduced: 'a million' is not digits, so the ruling is invalid and the limit escalates
    LIMIT = "active customer status is missing for no more than 3 out of a million customers"
    WORDS = _words("no more than 3 out of a million customers")
    QUOTE = "if active customer status is missing for no more than 3 out of a million customers, proceed and state that limit"

    def test_v07_reproduction_a_million_does_not_pass_twenty_of_hundred(self):           # rc7-fail
        rec = self.g2f(bound={"measure": "missing_customer_share", "max": 3},
                       measured={"missing_customer_share": {"count": 20, "of": 100}})
        self.assertNotEqual(rec["result"], "PASS")
        self.assertIn(RULING_CHECK, failed(rec))
        self.assertIn(ESC, failed(rec))
        det = [c["detail"] for c in rec["checks"] if c["check"] == RULING_CHECK][0]
        self.assertIn("outside the fixed bound grammar", det)
        self.assertIn("million", det)

    def test_even_a_tiny_measurement_escalates(self):                                    # rc7-fail
        rec = self.g2f(bound={"measure": "missing_customer_share", "max": 3},
                       measured={"missing_customer_share": {"count": 0, "of": 100}})
        self.assertIn(RULING_CHECK, failed(rec))
        self.assertIn(ESC, failed(rec))


class DigitsMillion(_Bounds):
    # the same limit in digits is inside the grammar: 3 out of 1,000,000 is the share 0.000003
    LIMIT = "active customer status is missing for no more than 3 out of 1,000,000 customers"
    WORDS = _words("no more than 3 out of 1,000,000 customers")
    QUOTE = ("if active customer status is missing for no more than 3 out of 1,000,000 customers, proceed and state that "
             "limit")
    B = {"measure": "missing_customer_share", "max": 3}

    def test_twenty_of_hundred_escalates(self):
        rec = self.g2f(bound=self.B, measured={"missing_customer_share": {"count": 20, "of": 100}})
        self.assertNotIn(RULING_CHECK, failed(rec))
        self.assertIn(ESC, failed(rec))

    def test_two_of_a_million_proceeds(self):
        rec = self.g2f(bound=self.B, measured={"missing_customer_share": {"count": 2, "of": 1000000}})
        self.assertEqual(rec["result"], "PASS", failed(rec))


class PercentSpelledOut(_Bounds):
    LIMIT = "active customer status is missing for no more than 10 percent of customers"
    WORDS = _words("no more than 10 percent of customers")
    QUOTE = "if active customer status is missing for no more than 10 percent of customers, proceed and state that limit"

    def test_percent_spelled_out_escalates(self):                                        # rc7-fail
        rec = self.g2f(bound={"measure": "missing_share", "max": 10}, measured={"missing_share": {"count": 5, "of": 100}})
        self.assertIn(RULING_CHECK, failed(rec))
        self.assertIn(ESC, failed(rec))


class PerThousand(_Bounds):
    LIMIT = "active customer status is missing for no more than 3 per 1000 customers"
    WORDS = _words("no more than 3 per 1000 customers")
    QUOTE = "if active customer status is missing for no more than 3 per 1000 customers, proceed and state that limit"

    def test_per_ratio_escalates(self):                                                  # rc7-fail
        rec = self.g2f(bound={"measure": "missing_share", "max": 3}, measured={"missing_share": {"count": 1, "of": 1000}})
        self.assertIn(RULING_CHECK, failed(rec))
        self.assertIn(ESC, failed(rec))


class SecondNumber(_Bounds):
    LIMIT = "active customer status is missing for no more than 10 customers in 2025"
    WORDS = _words("no more than 10 customers in 2025")
    QUOTE = "if active customer status is missing for no more than 10 customers in 2025, proceed and state that limit"

    def test_a_second_number_escalates(self):                                            # rc7-fail
        rec = self.g2f(bound={"measure": "missing_customers", "max": 10}, measured={"missing_customers": 2})
        self.assertIn(RULING_CHECK, failed(rec))
        self.assertIn(ESC, failed(rec))


class Grammar(unittest.TestCase):
    def test_inside_the_grammar(self):                                                   # rc7-fail
        p = FR.parse_owner_bound("no more than 10% of customers")
        self.assertEqual((p["form"], p["value"], p["keys"]), ("percent", 10.0, {"max"}))
        self.assertAlmostEqual(p["fraction"], 0.10)
        p = FR.parse_owner_bound("less than 3 out of 100 customers")
        self.assertEqual((p["form"], p["keys"]), ("ratio", {"max_exclusive"}))
        self.assertAlmostEqual(p["fraction"], 0.03)
        p = FR.parse_owner_bound("up to 1,000 rows")
        self.assertEqual((p["form"], p["value"], p["keys"]), ("count", 1000.0, {"max"}))

    def test_outside_the_grammar(self):                                                  # rc7-fail
        for lim in ("no more than 3 out of a million", "no more than 3 out of one million", "no more than ten customers",
                    "no more than 10 percent", "no more than 3 per 1000", "no more than 3 of every 100",
                    "no more than 10k rows", "no more than half the customers", "no more than a dozen rows",
                    "no more than 10 customers in 2025", "no more than 3 out of 0 customers"):
            self.assertIn("problem", FR.parse_owner_bound(lim), lim)

    def test_no_share_read_from_words(self):                                             # rc7-fail
        self.assertIsNone(FR.owner_fraction("missing for no more than 3 out of a million customers", 3, "missing"))
        self.assertEqual(FR.owner_states("missing for no more than 3 out of a million customers", 3, "missing"), "invalid")
        self.assertEqual(FR.owner_states("a share of at least 0.9", 0.9, "a share of at least 0.9"), "ambiguous")


if __name__ == "__main__":
    unittest.main()
