"""rc3 review (minor): the Stage 4 readiness check set has no duplicated check (the "G4b PASS and current" line came both
from the readiness wrapper and from the shared G4c checks). Check names are unique at every stage and phase.
Synthetic projects only. The test marked rc2-fail fails on rc2 (f5c2108) and passes on rc3."""
from __future__ import annotations

import collections
import shutil
import unittest

from gates import readiness as RD
from gates.tests import fixture_project as F
from gates.tests.slim_bases import build_through_g4d, tmpdir

PHASES = ("first_send", "intake", "first_candidate", "final_review", "prelock", "lock")


@unittest.skipUnless(F.r_available(), "Rscript and the R repo (GATES_R_REPO) are needed to build an R-certified project")
class UniqueReadiness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("rc3g4b-")
        cls.root = build_through_g4d(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def dups(self, stage, phase):
        names = [c["check"] for c in RD.design_readiness_checks(self.root, phase, stage=stage)["checks"]]
        return [n for n, k in collections.Counter(names).items() if k > 1]

    def test_stage4_readiness_names_g4b_once(self):                                        # rc2-fail
        names = [c["check"] for c in RD.design_readiness_checks(self.root, "prelock", stage="4")["checks"]]
        self.assertEqual(names.count("G4b PASS and current"), 1)
        self.assertEqual(names.count("G4a PASS and current"), 1)

    def test_no_duplicate_check_at_any_stage_or_phase(self):                               # rc2-fail
        bad = {(s, p): self.dups(s, p) for s in ("3", "4") for p in PHASES if self.dups(s, p)}
        self.assertEqual(bad, {})


if __name__ == "__main__":
    unittest.main()
