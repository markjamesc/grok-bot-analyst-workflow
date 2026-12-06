"""Shared synthetic bases for the slimming-review regression tests (no real case data; R-valid receipts from the R repo's
own test writers, as in fixture_project)."""
from __future__ import annotations

import os
import shutil
import tempfile

from gates.run import run_gate
from gates.tests import fixture_project as F

# The brief spells numbers and the Stakeholder writes digits and a clock time (v03 ST1-20 / ST1-23 shape).
BRIEF_SPELLED = F.BRIEF + "Count a customer only if it ordered in every one of the twelve months.\n"


def failed(rec):
    return [c["check"] for c in rec["checks"] if c["result"] != "PASS"]


def check_result(rec, name):
    hit = [c for c in rec["checks"] if c["check"] == name]
    assert hit, f"no check {name!r}"
    return hit[0]


def build_stage12(tmp, spelled_brief=True, name="s12"):
    """Stages 1-2 locked through the hardened lock (receipt views rendered first)."""
    base = os.path.join(tmp, name)
    old = F.BRIEF
    try:
        if spelled_brief:
            F.BRIEF = BRIEF_SPELLED
        F.build_r_project(base, last=2)
        F.add_stage2(base, os.path.join(tmp, "pin12"))
    finally:
        F.BRIEF = old
    return base


def build_through_g4d(tmp, design_extra=None):
    """All five stages on an R-certified project: G1..G4d recorded PASS, Stage 5 ledger, reviews and owner approval."""
    base = os.path.join(tmp, "s15")
    F.build_r_certified_project(base)
    F.add_stage2(base, os.path.join(tmp, "pin15"))
    F.add_feasibility(base)
    F.add_stage3(base, design_extra=design_extra)
    F.add_stage4_outputs(base)
    for g in ("G1", "G2", "G2F", "G3S", "G3K", "G3", "G4a", "G4b", "G4c", "G4d"):
        if g == "G4c":
            F.add_g4c_review(base)
        F.before_gate(base, g)
        rec = run_gate(g, base)
        assert rec["result"] == "PASS", (g, failed(rec))
    F.add_stage5(base)
    F.approve_finish(base)
    return base


class Copies:
    def __init__(self, base):
        self.base, self.n = base, 0

    def copy(self):
        self.n += 1
        d = f"{self.base}-c{self.n}"
        shutil.copytree(self.base, d, symlinks=True)
        return d


def tmpdir(prefix):
    return tempfile.mkdtemp(prefix=prefix)
