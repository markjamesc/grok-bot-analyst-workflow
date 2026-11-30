"""rc2 review M8: reference lint without broad bypasses and with complete closure.

- no whole-line skip on words like "history" or "superseded": only a token with an explicit marker right before it is
  historical (and the plan-allowed leading SQL authorship header);
- the closure starts from every operative file, the review conclusions and the check contract included;
- a dangling unversioned reference FAILs.
Synthetic projects only. Tests marked rc1-fail fail on rc1 (deedf82) and pass on rc2."""
from __future__ import annotations

import shutil
import unittest

from gates import package as PKG
from gates import readiness as RD
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, build_through_g4d, tmpdir

ASSEMBLED = "Assembled design files name the locked design version"
LINT = "Reference lint: no stale or dangling operative reference in the dependency closure"
DESIGN = "artifacts/stage3_grok_design.json"
REVIEW = "artifacts/stage3/reviews/risk_reviewer_red_team.json"
CONTRACT = "artifacts/stage3/check_contract.json"


def _edit(r, rel, fn):
    d = F.rj(r, rel)
    fn(d)
    F.wj(r, rel, d)


@unittest.skipUnless(F.r_available(), "Rscript and the R repo (GATES_R_REPO) are needed to build an R-certified project")
class ReferenceLint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("rc2m8-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def lint(self, r):
        hit = [c for c in RD.design_readiness_checks(r, "prelock")["checks"] if c["check"] == LINT]
        self.assertEqual(len(hit), 1)
        return hit[0]

    def rules(self, r):
        F.wt(r, "docs/rules/rules_v01.md", "rule text, first version\n")
        F.wt(r, "docs/rules/rules_v02.md", "rule text, current version\n")

    def plant(self, r, line):
        self.rules(r)
        F.wt(r, "docs/notes/method_note_v01.md", "Method note.\n" + line + "\n")
        _edit(r, DESIGN, lambda d: d.update(rules=F.ref(r, "docs/rules/rules_v02.md"),
                                             method_note="see docs/notes/method_note_v01.md"))

    def test_positive_control(self):
        r = self.c.copy()
        self.assertEqual(self.lint(r)["result"], "PASS", self.lint(r)["detail"])

    def test_explicit_historical_marker_is_allowed(self):
        r = self.c.copy()
        self.plant(r, "Earlier wording, historical: docs/rules/rules_v01.md; apply docs/rules/rules_v02.md.")
        self.assertEqual(self.lint(r)["result"], "PASS", self.lint(r)["detail"])

    def test_word_history_on_the_line_no_longer_hides_an_operative_reference(self):          # rc1-fail
        r = self.c.copy()
        self.plant(r, "Apply docs/rules/rules_v01.md to each order (see the history section).")
        c = self.lint(r)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("names docs/rules/rules_v01.md", c["detail"])

    def test_word_superseded_on_the_line_no_longer_hides_an_operative_reference(self):       # rc1-fail
        r = self.c.copy()
        self.plant(r, "Superseded notes are archived; use docs/rules/rules_v01.md for the thresholds.")
        self.assertEqual(self.lint(r)["result"], "FAIL")

    def test_stale_reference_reached_only_from_a_review_conclusion_is_caught(self):        # rc1-fail
        r = self.c.copy()
        self.rules(r)
        _edit(r, DESIGN, lambda d: d.update(rules=F.ref(r, "docs/rules/rules_v02.md")))
        F.wt(r, "docs/notes/review_basis_v01.md", "The reviewer checked against docs/rules/rules_v01.md.\n")
        _edit(r, REVIEW, lambda d: d.update(conclusion="Conclusion rests on docs/notes/review_basis_v01.md"))
        c = self.lint(r)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("review_basis_v01.md", c["detail"])

    def test_stale_reference_reached_only_from_the_check_contract_is_caught(self):         # rc1-fail
        r = self.c.copy()
        self.rules(r)
        _edit(r, DESIGN, lambda d: d.update(rules=F.ref(r, "docs/rules/rules_v02.md")))
        _edit(r, CONTRACT, lambda c: c["checks"][0].update(rule="as stated in docs/rules/rules_v01.md"))
        self.assertEqual(self.lint(r)["result"], "FAIL")

    def test_dangling_unversioned_reference_fails(self):                                    # rc1-fail
        r = self.c.copy()
        _edit(r, DESIGN, lambda d: d.update(method_note="see docs/notes/method_note.md"))
        c = self.lint(r)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("referenced file does not exist", c["detail"])

    # ------------------------------------------------------------ G3K/G3 assembled-version check: same rule
    def test_assembled_file_word_superseded_does_not_hide_an_older_design_version(self):  # rc1-fail
        from gates.run import run_gate
        r = self.c.copy()
        F.wt(r, "docs/stage3/DESIGN_GATE_RECORD.md", "Design gate record (synthetic).\n"
             "The superseded draft is gone; build from docs/stage3/ANALYSIS_PLAN_v00.md.\n")
        c = [x for x in run_gate("G3K", r, record=False)["checks"] if x["check"] == ASSEMBLED][0]
        self.assertEqual(c["result"], "FAIL")
        F.wt(r, "docs/stage3/DESIGN_GATE_RECORD.md", "Design gate record (synthetic).\n"
             "History: docs/stage3/ANALYSIS_PLAN_v00.md was superseded by the v01 plan.\n")
        c = [x for x in run_gate("G3K", r, record=False)["checks"] if x["check"] == ASSEMBLED][0]
        self.assertEqual(c["result"], "PASS", c["detail"])

    def test_package_closure_roots_include_reviews_and_contract(self):                     # rc1-fail
        r = self.c.copy()
        rs = PKG.roots(r)
        self.assertIn(REVIEW, rs)
        self.assertIn(CONTRACT, rs)


if __name__ == "__main__":
    unittest.main()
