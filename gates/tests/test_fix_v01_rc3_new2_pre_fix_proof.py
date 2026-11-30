"""rc3 review NEW-2 (m11 residual): pre_fix_history needs proof that the packet predates the fix (rc3 also refused it in
any bound run; rc5 lets the proof decide, so a migrated run keeps its genuine pre-fix packets): a ledger line naming the packet before the Gate Runner's write-once END_REPLY fix pin.

Synthetic projects only. Tests marked rc2-fail fail on rc2 (f5c2108) and pass on rc3."""
from __future__ import annotations

import json
import os
import shutil
import unittest

from gates import handoff as H
from gates import reply_binding as RB
from gates.packet import g0
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_item2_handoff import base_project, packet_body

HIST = "Packet {} pre-fix history packet"
BIND = "Packet {} END_REPLY binding in the reply contract"


def unbound(root, pid):
    out = f"work/risk_reviewer/{pid}_review.json"
    F.wt(root, out, "{}\n")
    return packet_body(root, pid), F.reply_text(pid, produced=(out,))


class PreFixProof(unittest.TestCase):
    def setUp(self):
        self.root = base_project()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def add(self, pid, bound_run=False):
        body, rep = unbound(self.root, pid)
        F.add_packets(self.root, [(pid, body, "answered", rep, {"pre_fix_history": True})])
        if bound_run:
            idx = F.rj(self.root, H.INDEX)
            idx[RB.INDEX_FLAG[0]] = RB.INDEX_FLAG[1]
            F.wj(self.root, H.INDEX, idx)

    def res(self):
        return {c["check"]: c["result"] for c in g0(self.root)["checks"]}

    def test_positive_control_ledger_line_before_the_pin(self):
        self.add("L-1")
        F.pre_fix_pin(self.root, ["L-1"])
        r = self.res()
        self.assertEqual(r[HIST.format("L-1")], "PASS")
        self.assertNotIn(BIND.format("L-1"), r)

    def test_flag_without_any_proof_fails(self):                                        # rc2-fail
        self.add("L-2")
        r = self.res()
        self.assertEqual(r[HIST.format("L-2")], "FAIL")
        self.assertEqual(r[BIND.format("L-2")], "FAIL", "an unproven flag never exempts the packet from binding")

    def test_flag_in_a_bound_run_passes_with_ledger_proof(self):
        # rc5 (review recheck v04, migration): rc3 refused the flag in any bound run, so the first prepare after a
        # migration made genuine pre-fix packets fail G0. The ledger proof now decides; without it the flag still fails
        # (test_fix_v01_rc5_pre_fix_migration).
        self.add("L-3", bound_run=True)
        F.pre_fix_pin(self.root, ["L-3"])
        r = self.res()
        self.assertEqual(r[HIST.format("L-3")], "PASS")
        self.assertNotIn(BIND.format("L-3"), r)

    def test_packet_named_only_after_the_pin_fails(self):                               # rc2-fail
        self.add("L-4")
        F.pre_fix_pin(self.root, [], after=["L-4"])
        self.assertEqual(self.res()[HIST.format("L-4")], "FAIL")

    def test_pin_edited_after_its_ledger_line_fails(self):                              # rc2-fail
        self.add("L-5")
        F.pre_fix_pin(self.root, ["L-5"])
        full = os.path.join(self.root, RB.FIX_PIN)
        os.chmod(full, 0o644)
        d = json.load(open(full))
        d["commit"] = "other"
        with open(full, "w") as fh:
            json.dump(d, fh)
        os.chmod(full, 0o444)
        self.assertEqual(self.res()[HIST.format("L-5")], "FAIL")

    def test_backdated_timestamp_on_the_row_is_not_proof(self):                         # rc2-fail
        self.add("L-6")
        idx = F.rj(self.root, H.INDEX)
        idx["packets"][0]["sent_at_utc"] = "2020-01-01T00:00:00Z"
        F.wj(self.root, H.INDEX, idx)
        self.assertEqual(self.res()[HIST.format("L-6")], "FAIL")

    def test_pin_is_write_once(self):
        led = H.ledger_path(self.root)
        H.pin_fix(self.root, "abc", H.ledger_prefix(led), ledger=led)
        with self.assertRaises(H.Stop):
            H.pin_fix(self.root, "abc", H.ledger_prefix(led), ledger=led)


if __name__ == "__main__":
    unittest.main()
