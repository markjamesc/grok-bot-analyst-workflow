"""rc3 review B3 and run identity: the technical-lock validator re-runs the close check and the lock-precheck fixture
exercise itself, checks the recorded precheck lists exactly the required checks, ignores a caller-set counted:false,
and always requires the run identity (the first lock declares it; a receipt must name exactly that run).

Complete forged bundles (receipt = history copy, ledger line, every ref re-hashed) as in the rc2 tests.
Synthetic projects only. Tests marked rc2-fail fail on rc2 (f5c2108) and pass on rc3."""
from __future__ import annotations

import json
import os
import shutil
import unittest

from gates import handoff as H
from gates import techlock as TL
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, build_through_g4d, tmpdir
from gates.tests.test_fix_v01_rc2_b2b3_techlock import bad, forge, forged_json, writable

ALL = "Stage 3 technical lock: every check passed before the lock"


def precheck_forgery(r, edit):
    """Forge the recorded lock precheck (edit(rec) changes its checks) and re-bind it in a complete forged bundle."""
    def m(rec):
        lp = rec["lockprecheck"]["path"]
        with open(os.path.join(r, lp)) as fh:
            lrec = json.load(fh)
        edit(lrec)
        rec["lockprecheck"].update(forged_json(r, "artifacts/stage3/lockprecheck/LP-forged.json", lrec))
    forge(r, "3", m)


class Revalidate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("rc3b3-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_positive_control_valid_and_run_declared(self):
        r = self.c.copy()
        self.assertEqual(bad(r, "3"), [])
        st = F.rj(r, H.STATE)
        self.assertEqual(F.rj(r, TL.RECEIPT["3"])["run"], st["run"])

    # ------------------------------------------------------------ close re-run
    def test_stage3_packet_sent_unanswered_after_the_lock_fails_close_rerun(self):         # rc2-fail
        r = self.c.copy()
        body, rep = F.bound_packet(r, "CASE-3-09")
        F.wt(r, "packets/grok/CASE-3-09.md", body)
        idx = F.rj(r, "artifacts/packets/index.json")
        idx["packets"].append({"id": "CASE-3-09", "path": "packets/grok/CASE-3-09.md", "status": "sent",
                               "sha256": F.ref(r, "packets/grok/CASE-3-09.md")["sha256"]})
        F.wj(r, "artifacts/packets/index.json", idx)
        self.assertIn(ALL, bad(r, "3"))

    def test_forged_passing_close_record_does_not_hide_a_failing_close(self):                # rc2-fail
        r = self.c.copy()
        os.remove(writable(r, "artifacts/gates/G0.json"))
        ref = forged_json(r, "artifacts/gates/close/G3S-forged.json",
                          {"close": "G3S", "result": "PASS", "checks": [{"check": "G0 PASS and current", "result": "PASS"}],
                           "checked_at_utc": "2026-01-01T00:00:00Z"})
        forge(r, "3", lambda rec: rec.update(close=[ref] + [c for c in rec["close"] if "G3S-" not in c["path"]]))
        self.assertIn(ALL, bad(r, "3"))

    # ------------------------------------------------------------ lock precheck re-run and required names
    def test_forged_precheck_with_a_required_check_dropped_fails(self):                      # rc2-fail
        r = self.c.copy()
        precheck_forgery(r, lambda lrec: lrec.update(checks=[c for c in lrec["checks"]
                                                              if not c["check"].endswith("matches worked answer")]))
        self.assertIn(ALL, bad(r, "3"))

    def test_caller_set_counted_false_is_ignored(self):                                       # rc2-fail
        r = self.c.copy()

        def edit(lrec):
            c = [c for c in lrec["checks"] if c["check"].endswith("exact match")][0]
            c["result"], c["counted"] = "FAIL", False
        precheck_forgery(r, edit)
        self.assertIn(ALL, bad(r, "3"))

    def test_precheck_exercise_rerun_now_fails_when_a_fixture_answer_breaks(self):
        r = self.c.copy()
        d = F.rj(r, "artifacts/stage3_grok_design.json")
        self.assertTrue(d["fixtures"])
        os.chmod(os.path.join(r, d["fixtures"][0]["worked_answer"]["path"]), 0o644)
        F.wt(r, d["fixtures"][0]["worked_answer"]["path"], "customer_id\n")
        self.assertIn(ALL, bad(r, "3"))

    # ------------------------------------------------------------ run identity
    def test_no_declared_run_fails_even_if_the_receipt_names_one(self):                     # rc2-fail
        r = self.c.copy()
        os.remove(os.path.join(r, H.STATE))
        self.assertIn(ALL, bad(r, "3"))

    def test_receipt_naming_another_run_fails(self):
        r = self.c.copy()
        forge(r, "3", lambda rec: rec.update(run="someone-elses-run"))
        self.assertIn(ALL, bad(r, "3"))

    def test_lock_refuses_a_run_other_than_the_declared_one(self):
        r = self.c.copy()
        TL.supersede(r, "3", "rc3 test")
        with self.assertRaises(TL.Refused):
            TL.lock(r, "3", expect=H.ledger_prefix(H.ledger_path(r)), run="another-run")


if __name__ == "__main__":
    unittest.main()
