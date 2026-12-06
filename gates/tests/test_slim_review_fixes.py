"""Regression tests for the slimming-review fixes (SLIM_REVIEW_v02 sections 1C, 2C, 4C and section 7 changes 1-4, 7, 10,
16) and for past observed failures. Every new check has at least one planted failure that must be caught; every
false-alarm fix has a case that must still FAIL on a genuinely untraced number."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest

from gates import approval as AP
from gates import close as CL
from gates import receipt as RC
from gates import stakeholder as SH
from gates.run import run_gate
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, build_stage12, build_through_g4d, check_result, failed, tmpdir

PKG = F.PKG
DEC, FRAME = "artifacts/stage1_decision.json", "artifacts/stage2_framing.json"
FEAS = "artifacts/stage2f_feasibility.json"


def cli(*args):
    p = subprocess.run([sys.executable, "-m", *args], capture_output=True, text=True, cwd=PKG,
                       env=dict(os.environ, PYTHONPATH=PKG))
    return p.returncode, p.stdout + p.stderr


# ---------------------------------------------------------------------------------------------- change 1 (unit)
class NumberTrace(unittest.TestCase):
    BRIEF = "Assess a branch only if it reported more than zero visitors in every one of the twelve months in both years."

    def extra(self, q):
        return SH.numbers(q) - SH.numbers(self.BRIEF, words=True)

    def test_digit_for_spelled_number_traces(self):          # v03 ST1-20 false alarm
        self.assertEqual(self.extra("more than zero visitors in all 12 months"), set())

    def test_clock_time_is_not_a_quantity(self):             # v03 ST1-23 false alarm
        self.assertEqual(self.extra("as I said at 9:41, list every difference"), set())
        self.assertEqual(self.extra("at 09:41:05 am"), set())
        self.assertEqual(self.extra("by 23:59 tonight"), set())

    def test_invented_numbers_still_flagged(self):            # the check must still catch a real invented number
        self.assertEqual(self.extra("only branches up more than 20%"), {"20.0"})
        self.assertEqual(self.extra("assess 11 of the months"), {"11.0"})
        self.assertEqual(self.extra("thirteen months, so 13"), {"13.0"})   # statement words are not read; 13 is untraced
        self.assertEqual(SH.numbers("a decline of -2.5%"), {"-2.5"})      # signed decimal kept

    def test_ratio_and_impossible_clock_stay_numbers(self):
        self.assertEqual(self.extra("a 7:3 ratio"), {"7.0", "3.0"})
        self.assertEqual(self.extra("score 25:70"), {"25.0", "70.0"})

    def test_spelled_compounds_on_the_brief_side_only(self):
        self.assertEqual(SH.numbers("twenty-five and thirty one", words=True), {"25.0", "31.0"})
        self.assertEqual(SH.numbers("twenty-five"), set())


@unittest.skipUnless(F.r_available(), "Rscript and the R repo (GATES_R_REPO) are needed")
class Stage12(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("slim-s12-")
        cls.c = Copies(build_stage12(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def copy(self):
        return self.c.copy()

    def edit(self, r, rel, fn):
        d = F.rj(r, rel)
        fn(d)
        F.wj(r, rel, d)

    def test_00_base_g1_g2_pass(self):
        for g in ("G1", "G2"):
            rec = run_gate(g, self.c.base, record=False)
            self.assertEqual(rec["result"], "PASS", failed(rec))
            self.assertEqual(check_result(rec, f"Stage {g[1]} owner lock: structured receipt checked before the lock")["result"], "PASS")

    # -- change 1 on G1: the v03 false alarms no longer fire; an invented number still does
    def test_g1_twelve_and_clock_time_do_not_false_alarm(self):
        r = self.copy()
        q = "Yes, all 12 months, and as I said at 9:41, list every difference."
        SH.capture(r, "1", "S1-M05", "stakeholder", "2026-11-09T09:04:00-06:00", q.encode())
        SH.statement(r, "1", "ST5", "S1-M05", "clarification", q)
        rec = run_gate("G1", r, record=False)
        self.assertEqual(check_result(rec, "Stage 1 chat: stakeholder numbers traced to the brief")["result"], "PASS")
        self.assertEqual(rec["result"], "PASS", failed(rec))

    def test_g1_invented_number_still_untraced(self):
        r = self.copy()
        q = "Only branches up more than 20% count."
        SH.capture(r, "1", "S1-M05", "stakeholder", "2026-11-09T09:04:00-06:00", q.encode())
        SH.statement(r, "1", "ST5", "S1-M05", "clarification", q)
        c = check_result(run_gate("G1", r, record=False), "Stage 1 chat: stakeholder numbers traced to the brief")
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("20.0", c["detail"])

    # -- change 1 on G2 (probe P5): a threshold number the brief spells traces
    def test_g2_threshold_spelled_in_brief_traces(self):
        r = self.copy()
        self.edit(r, FRAME, lambda d: d.update(threshold="above 10 in all 12 months"))
        c = check_result(run_gate("G2", r, record=False), "Framing threshold traced to the brief or an owner capture")
        self.assertEqual(c["result"], "PASS", c["detail"])

    # -- practice run 2026-11-23 F5: wait-trigger numbers placed in the threshold. Must still FAIL (check kept whole).
    def test_g2_wait_trigger_in_threshold_still_fails(self):
        r = self.copy()
        self.edit(r, FRAME, lambda d: d.update(threshold=(
            "A customer qualifies if the total is above 10. Wait trigger (owner, S1-C18 / ST1-40): a customer's months show "
            "a drop between 15% and 25%, within 5 points of the line.")))
        c = check_result(run_gate("G2", r, record=False), "Framing threshold traced to the brief or an owner capture")
        self.assertEqual(c["result"], "FAIL")
        for n in ("15.0", "25.0", "5.0"):
            self.assertIn(n, c["detail"])

    def test_g2_wait_trigger_in_own_field_passes_threshold_trace(self):
        r = self.copy()
        self.edit(r, FRAME, lambda d: d.update(wait_trigger="drop between 15% and 25%"))
        c = check_result(run_gate("G2", r, record=False), "Framing threshold traced to the brief or an owner capture")
        self.assertEqual(c["result"], "PASS", c["detail"])

    # -- practice run F5: review files missing -> G2 FAIL on parse + coverage for both reviewers
    def test_g2_missing_review_files_fail(self):
        r = self.copy()
        for rel in ("artifacts/stage2/reviews/second_designer_critique.json", "artifacts/stage2/reviews/risk_reviewer_framing_check.json"):
            os.remove(os.path.join(r, rel))
        f = failed(run_gate("G2", r, record=False))
        for n in ("Second Designer critique review coverage", "Risk Reviewer framing check review coverage"):
            self.assertIn(n, f)

    # -- prelock pattern: before the owner lock, only the owner-lock checks fail (expected, explained failure)
    def test_g2_prelock_fails_only_on_owner_lock(self):
        r = self.copy()
        os.remove(os.path.join(r, SH.lock_rel("2")))
        f = failed(run_gate("G2", r, record=False))
        self.assertTrue(f)
        self.assertTrue(all(x.startswith("Stage 2 owner lock") for x in f), f)

    # -- change 3: strictly later (probe P6), seconds precision, expected digest, owner capture first
    def test_g1_lock_tie_refused(self):
        r = self.copy()
        SH.capture(r, "1", "S1-M05", "owner", "2026-11-09T09:03:00-06:00", b"Lock it.")   # same second as cited S1-M03
        self.edit(r, SH.lock_rel("1"), lambda d: d.update(capture="S1-M05", quote="Lock it."))
        c = check_result(run_gate("G1", r, record=False), "Stage 1 owner lock: after every message it relies on")
        self.assertEqual(c["result"], "FAIL")
        os.remove(os.path.join(r, SH.lock_rel("1")))
        with self.assertRaises(SH.Refused):
            SH.lock(r, "1", "S1-M05", "Lock it.")

    def test_lock_before_owner_capture_refused(self):
        r = self.copy()
        os.remove(os.path.join(r, SH.lock_rel("2")))
        with self.assertRaises(SH.Refused):                      # no capture S2-M09 yet
            SH.lock(r, "2", "S2-M09", "Lock it.")
        F.wj(r, SH.lock_rel("2"), dict(F.rj(self.c.base, SH.lock_rel("2")), capture="S2-M09", quote="Lock it."))
        self.assertEqual(check_result(run_gate("G2", r, record=False),
                                      "Stage 2 owner lock: owner's own words (Stakeholder approval never counts)")["result"], "FAIL")

    def test_capture_needs_seconds(self):
        r = self.copy()
        with self.assertRaises(SH.Refused):
            SH.capture(r, "2", "S2-M05", "owner", "2026-11-09T10:06-06:00", b"Lock it.")

    def test_lock_expected_digest(self):
        r = self.copy()
        os.remove(os.path.join(r, SH.lock_rel("2")))
        SH.capture(r, "2", "S2-M05", "owner", "2026-11-09T10:06:00-06:00", b"Lock it.")
        cur = F.sha(os.path.join(r, FRAME))
        for bad in ("1b18a24c", cur[:-1] + ("0" if cur[-1] != "0" else "1")):
            with self.assertRaises(SH.Refused):
                SH.lock(r, "2", "S2-M05", "Lock it.", expect_sha256=bad)
        code, out = cli("gates.stakeholder", "lock", r, "--stage", "2", "--capture", "S2-M05", "--quote", "Lock it.")
        self.assertEqual(code, 1, out)                           # CLI requires --expect-sha256
        code, out = cli("gates.stakeholder", "lock", r, "--stage", "2", "--capture", "S2-M05", "--quote", "Lock it.",
                        "--expect-sha256", cur)
        self.assertEqual(code, 0, out)
        self.assertEqual(run_gate("G2", r, record=False)["result"], "PASS")

    # -- change 2: structured-receipt step before any lock
    def test_lock_refused_without_rendered_view(self):
        r = self.copy()
        os.remove(os.path.join(r, SH.lock_rel("2")))
        os.remove(os.path.join(r, RC.view_rel(FRAME)))
        SH.capture(r, "2", "S2-M05", "owner", "2026-11-09T10:06:00-06:00", b"Lock it.")
        with self.assertRaises(SH.Refused):
            SH.lock(r, "2", "S2-M05", "Lock it.")

    def test_lock_refused_when_receipt_lacks_a_field(self):
        r = self.copy()
        os.remove(os.path.join(r, SH.lock_rel("1")))
        self.edit(r, DEC, lambda d: d.pop("agreed_question"))
        RC.render_views(r, "1")
        SH.capture(r, "1", "S1-M05", "owner", "2026-11-09T09:06:00-06:00", b"Lock it.")
        with self.assertRaises(SH.Refused):
            SH.lock(r, "1", "S1-M05", "Lock it.")

    def test_edited_view_fails_gate_and_check(self):
        r = self.copy()
        with open(os.path.join(r, RC.view_rel(DEC)), "a", encoding="utf-8") as fh:
            fh.write("hand edit\n")
        self.assertEqual(check_result(run_gate("G1", r, record=False),
                                      "Stage 1 owner lock: structured receipt checked before the lock")["result"], "FAIL")
        code, out = cli("gates.receipt", "check", r, "--stage", "1")
        self.assertEqual(code, 1, out)

    def test_lock_without_precheck_record_fails(self):
        r = self.copy()
        self.edit(r, SH.lock_rel("2"), lambda d: d.pop("receipt_precheck"))
        self.assertEqual(check_result(run_gate("G2", r, record=False),
                                      "Stage 2 owner lock: structured receipt checked before the lock")["result"], "FAIL")

    def test_receipt_card_from_file(self):
        code, out = cli("gates.receipt", "check", self.c.base, "--stage", "2")
        self.assertEqual(code, 0, out)
        card = json.loads(out)["card"]
        self.assertEqual(card[0]["sha256"], F.sha(os.path.join(self.c.base, FRAME)))
        self.assertEqual(card[0]["bytes"], os.path.getsize(os.path.join(self.c.base, FRAME)))
        code, out = cli("gates.receipt", "check", self.c.base, "--stage", "2", "--expect-sha256", card[0]["sha256"][:8])
        self.assertEqual(code, 1, out)

    # -- change 7 (case01 RR-2F-01): question "yes" hiding a "partly" term
    def _g2f_base(self, r, terms, owner=None):
        self.assertEqual(run_gate("G1", r)["result"], "PASS")
        self.assertEqual(run_gate("G2", r)["result"], "PASS")
        F.add_feasibility(r, extra_q={"terms": terms})
        if owner:
            f = F.rj(r, FEAS)
            f["owner_decision"] = owner
            F.wj(r, FEAS, f)
            F.review(r, "artifacts/stage2f/reviews/risk_reviewer_feasibility.json", "risk_reviewer", [FEAS])
        return run_gate("G2F", r, record=False)

    def test_g2f_question_yes_term_partly_fails_then_owner_proceed_passes(self):
        terms = [{"term": "active customer status", "confirmed": "yes"}, {"term": "order amount", "confirmed": "partly"}]
        rec = self._g2f_base(self.copy(), terms)
        f = failed(rec)
        self.assertIn("Question question-1 no term weaker than the question unless the owner ruled", f)
        self.assertIn("Owner decision on partly/no", f)
        od = {"decision": "proceed", "approval_text": "Proceed with the partly confirmed term", "approval_timestamp": "2026-11-09T10:30:00Z"}
        rec = self._g2f_base(self.copy(), terms, od)
        # rc2 (review B1), stricter: an uncaptured approval no longer passes; the owner's captured words do.
        self.assertIn("Owner decision on partly/no", failed(rec))
        r = self.copy()
        rec = self._g2f_base(r, terms, F.owner_2f_decision(r, words="Proceed with the partly confirmed term."))
        self.assertEqual(rec["result"], "PASS", failed(rec))

    def test_g2f_all_yes_terms_pass_and_bad_term_shape_fails(self):
        rec = self._g2f_base(self.copy(), [{"term": "active customer status", "confirmed": "yes"}, {"term": "order amount", "confirmed": "yes"}])
        self.assertEqual(rec["result"], "PASS", failed(rec))
        rec = self._g2f_base(self.copy(), [{"term": "active customer status", "confirmed": "maybe"}])
        self.assertIn("Question question-1 term confirmations well-formed", failed(rec))


@unittest.skipUnless(F.r_available(), "Rscript and the R repo (GATES_R_REPO) are needed")
class Stage35Approvals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("slim-s35-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def copy(self):
        return self.c.copy()

    def test_00_base_g3_g5_pass_with_hardened_checks(self):
        for g in ("G3", "G5"):
            rec = run_gate(g, self.c.base, record=False)
            self.assertEqual(rec["result"], "PASS", failed(rec))

    def test_refusal_and_conditional_design_approval_fail(self):              # probe P1
        for text in ("I do not approve this design; hold it.", "Approve it if the reviewers agree."):
            r = self.copy()
            F.approve_design(r, text=text)
            self.assertIn("Owner design approval: plain approval words", failed(run_gate("G3", r, record=False)))

    def test_design_approval_dated_2020_fails(self):                          # probe P2
        r = self.copy()
        F.approve_design(r, timestamp="2020-01-01T00:00:00-06:00")
        self.assertIn("Owner design approval: strictly later than the previous stage and not in the future",
                      failed(run_gate("G3", r, record=False)))

    def test_design_approval_without_owner_capture_fails(self):
        r = self.copy()
        F.approve_design(r)  # item 5: Stage 3 owner approval is optional; when present it is validated in full
        ap = F.rj(r, AP.APPROVAL["3"]); ap.pop("capture"); F.wj(r, AP.APPROVAL["3"], ap)
        self.assertIn("Owner design approval: owner's own words captured", failed(run_gate("G3", r, record=False)))

    def test_design_approval_minute_precision_fails(self):
        r = self.copy()
        F.approve_design(r)  # item 5: Stage 3 owner approval is optional; when present it is validated in full
        ap = F.rj(r, AP.APPROVAL["3"]); ap["approval_timestamp"] = ap["approval_timestamp"][:16] + "Z"; F.wj(r, AP.APPROVAL["3"], ap)
        self.assertIn("Owner design approval: timestamp with seconds equals the capture time", failed(run_gate("G3", r, record=False)))

    def test_refusal_finish_approval_fails(self):                              # probe P3
        r = self.copy()
        F.approve_finish(r, text="Not approved. Do not send this package.")
        self.assertIn("Owner finish approval: plain approval words", failed(run_gate("G5", r, record=False)))

    def test_finish_approval_dated_2020_fails(self):                          # probe P4
        r = self.copy()
        F.approve_finish(r, timestamp="2020-01-01T00:00:00-06:00")
        self.assertIn("Owner finish approval: strictly later than the previous stage and not in the future",
                      failed(run_gate("G5", r, record=False)))

    def test_finish_approval_receipt_changed_after_precheck_fails(self):
        r = self.copy()
        with open(os.path.join(r, RC.view_rel("artifacts/stage5_claims.json")), "a") as fh:
            fh.write("x\n")
        self.assertIn("Owner finish approval: structured receipt checked before the approval", failed(run_gate("G5", r, record=False)))

    def test_approval_tool(self):
        r = self.copy()
        self.assertFalse(os.path.exists(os.path.join(r, AP.APPROVAL["3"])))  # item 5: Stage 3 owner approval is optional; when present it is validated in full
        ts = F._now_ts()
        AP.capture(r, "3", "A3-90", ts, b"Refused: I do not approve this design.", "REHEARSAL MOCK")
        AP.capture(r, "3", "A3-91", ts, b"Approved: design as listed.", "REHEARSAL MOCK")
        d, gd = F.sha(os.path.join(r, "artifacts/stage3_locked_design.json")), F.sha(os.path.join(r, "artifacts/stage3_grok_design.json"))
        with self.assertRaises(SH.Refused):
            AP.approve(r, "3", "A3-90", "I do not approve this design.", [d, gd])          # refusal words
        with self.assertRaises(SH.Refused):
            AP.approve(r, "3", "A3-91", "Approved: design as listed.", [d[:8], gd])        # shortened hash
        with self.assertRaises(SH.Refused):
            AP.approve(r, "3", "A3-91", "Approved: design as listed.", [gd, d])            # swapped hashes
        with self.assertRaises(SH.Refused):
            AP.capture(r, "3", "A3-92", "2026-11-29T10:00-06:00", b"Approved.")            # no seconds
        AP.approve(r, "3", "A3-91", "Approved: design as listed.", [d, gd])
        rec = run_gate("G3", r, record=False)
        self.assertEqual(rec["result"], "PASS", failed(rec))
        AP.capture(r, "3", "A3-93", "2020-01-01T00:00:00Z", b"Approved.")
        os.remove(os.path.join(r, AP.APPROVAL["3"]))
        with self.assertRaises(SH.Refused):
            AP.approve(r, "3", "A3-93", "Approved.", [d, gd])                                # before Stage 2 completed

    def test_close_refuses_after_g3_fail(self):                               # change 10 / case02 replay
        r = self.copy()
        F.approve_design(r, text="I do not approve this design; hold it.")
        self.assertEqual(run_gate("G3", r)["result"], "FAIL")
        cl = CL.close_check(r, "G3")
        self.assertEqual(cl["result"], "FAIL")
        self.assertEqual([c["result"] for c in cl["checks"] if c["check"] == "G3 PASS and current"], ["FAIL"])
        code, out = cli("gates.close", "G3", r, "--no-record")
        self.assertEqual(code, 1, out)


if __name__ == "__main__":
    unittest.main()
