"""rc5 (review recheck v04, NEW-2 migration): a migrated run keeps its genuine pre-fix packets.

rc3/rc4 refused pre_fix_history in any bound run, and the first `prepare` after a migration binds the index, so genuine
pre-fix packets with ledger proof failed G0 as soon as the run continued (a normal migration broke). rc5: the ledger proof
decides. The flag still fails without proof, and a packet the runner prepared (it carries binding fields) never qualifies.
Synthetic projects only. Tests marked rc4-fail fail on rc4 (6e0f647) and pass on rc5."""
from __future__ import annotations

import shutil
import unittest

from gates import handoff as H
from gates import reply_binding as RB
from gates.packet import g0
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_item2_handoff import base_project, packet_body
from gates.tests.test_fix_v01_rc3_new2_pre_fix_proof import BIND, HIST, unbound


class Migration(unittest.TestCase):
    def setUp(self):
        self.root = base_project()
        self.led = H.ledger_path(self.root)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def res(self):
        return {c["check"]: c["result"] for c in g0(self.root)["checks"]}

    def old_packet(self, pid):
        body, rep = unbound(self.root, pid)
        F.add_packets(self.root, [(pid, body, "answered", rep, {"pre_fix_history": True})])

    def test_pre_fix_packet_with_proof_passes_after_the_first_new_prepare(self):          # rc4-fail
        self.old_packet("OLD-1")
        F.pre_fix_pin(self.root, ["OLD-1"])
        H.prepare(self.root, "NEW-1", packet_body(self.root, "NEW-1"), H.ledger_prefix(self.led), ledger=self.led)
        self.assertEqual(F.rj(self.root, H.INDEX).get(RB.INDEX_FLAG[0]), RB.INDEX_FLAG[1], "the prepare bound the run")
        r = self.res()
        self.assertEqual(r[HIST.format("OLD-1")], "PASS")
        self.assertNotIn(BIND.format("OLD-1"), r)

    def test_flag_without_proof_still_fails_in_a_bound_run(self):
        self.old_packet("OLD-2")
        F.pre_fix_pin(self.root, [])
        H.prepare(self.root, "NEW-2", packet_body(self.root, "NEW-2"), H.ledger_prefix(self.led), ledger=self.led)
        r = self.res()
        self.assertEqual(r[HIST.format("OLD-2")], "FAIL")
        self.assertEqual(r[BIND.format("OLD-2")], "FAIL")

    def test_runner_prepared_packet_never_qualifies_even_if_pinned_later(self):
        H.prepare(self.root, "NEW-3", packet_body(self.root, "NEW-3"), H.ledger_prefix(self.led), ledger=self.led)
        F.pre_fix_pin(self.root, [])             # the pin comes after the runner's prepare line naming NEW-3
        idx = F.rj(self.root, H.INDEX)
        for row in idx["packets"]:
            if row["id"] == "NEW-3":
                row["pre_fix_history"] = True
                row["status"] = "answered"
        F.wj(self.root, H.INDEX, idx)
        self.assertEqual(self.res()[HIST.format("NEW-3")], "FAIL", "a runner-prepared packet carries binding fields")


if __name__ == "__main__":
    unittest.main()
