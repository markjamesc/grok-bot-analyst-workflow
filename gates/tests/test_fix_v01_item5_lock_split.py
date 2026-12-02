"""FIX_PLAN_v01 item 5: lock split. The owner locks Stages 1, 2 and 5; the Gate Runner locks Stages 3 and 4 technically
(gates.techlock) only after every check passes, with the evidence bound and logged. The Stage 5 fallback to the Stage 3
owner approval is removed. Stage 2F: a conditional owner ruling captured at the Stage 2 lock (built to the handling relayed
as owner-confirmed): limits within the stated conditions proceed; anything outside escalates to the owner.

Synthetic projects only (fixture_project); no case data."""
from __future__ import annotations

import json
import os
import shutil
import unittest
from unittest import mock

from gates import approval as AP
from gates import handoff as H
from gates import techlock as TL
from gates.run import run_gate
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, build_stage12, build_through_g4d, failed, tmpdir

R3, R4 = TL.RECEIPT["3"], TL.RECEIPT["4"]
NOTE = "Owner already approved. All checks passed, Parent locked."


def bad(root, stage):
    return [n for n, ok, _ in TL.validate(root, stage) if not ok]


def expect(root):
    return H.ledger_prefix(H.ledger_path(root))


class TechnicalLock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("fix5-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # -------------------------------------------------------------- positive control: complete evidence locks, no human words
    def test_positive_control_locks_without_human_words(self):
        r = self.c.copy()
        self.assertFalse(os.path.exists(os.path.join(r, "artifacts/stage3_owner_approval.json")), "no Stage 3 owner approval")
        self.assertEqual(bad(r, "3"), [])
        self.assertEqual(bad(r, "4"), [])
        rec = run_gate("G3", r, record=False)
        self.assertEqual(rec["result"], "PASS", failed(rec))
        self.assertIn("Stage 3 technical lock: every check passed before the lock", [c["check"] for c in rec["checks"]])
        rec = F.rj(r, R3)
        self.assertEqual((rec["tool"], rec["actor"], rec["stage"]), ("gates.techlock", "gate_runner", "3"))
        for k in ("run", "pin", "subjects", "reviews", "attempts", "lockprecheck", "readiness", "history", "locked_at_utc"):
            self.assertTrue(rec.get(k), k)
        self.assertEqual(oct(os.stat(os.path.join(r, R3)).st_mode & 0o777), "0o444", "write-once, read-only")
        with open(os.path.join(r, "control/run_ledger.jsonl")) as fh:
            lines = [json.loads(x) for x in fh]
        self.assertEqual([x["stage"] for x in lines if x.get("tool") == "gates.techlock"], ["3", "4"])
        self.assertEqual(TL.main(["check", r, "--stage", "3"]), 0)

    def test_lock_does_not_change_reviewed_bytes(self):
        r = self.c.copy()
        before = {p: F.sha(os.path.join(r, p)) for p in ("artifacts/stage3_grok_design.json", "artifacts/stage3_locked_design.json")}
        TL.supersede(r, "3", "test re-lock")
        TL.lock(r, "3", expect=expect(r))
        self.assertEqual(before, {p: F.sha(os.path.join(r, p)) for p in before})

    # -------------------------------------------------------------- missing, stale, wrong stage, old PASS
    def test_missing_lock_fails_g3_and_g4a(self):
        r = self.c.copy()
        os.chmod(os.path.join(r, R3), 0o644)
        os.remove(os.path.join(r, R3))
        self.assertIn("Stage 3 technical lock: receipt written by the lock tool", failed(run_gate("G3", r, record=False)))
        self.assertIn("Stage 3 technical lock valid", failed(run_gate("G4a", r, record=False)))

    def test_stale_lock_fails(self):
        r = self.c.copy()
        F.review(r, "artifacts/stage3/reviews/risk_reviewer_red_team.json", "risk_reviewer",
                 F.rj(r, "artifacts/stage3_grok_design.json")["review_subjects"], [{"id": "RR-9", "class": "advisory", "status": "open"}])
        self.assertIn("Stage 3 technical lock: bound evidence current", bad(r, "3"))

    def test_wrong_stage_lock_fails(self):
        r = self.c.copy()
        os.chmod(os.path.join(r, R3), 0o644)
        shutil.copyfile(os.path.join(r, R4), os.path.join(r, R3))
        b = bad(r, "3")
        self.assertIn("Stage 3 technical lock: receipt written by the lock tool", b)
        self.assertIn("Stage 3 technical lock: history copy equals the receipt", b)

    def test_old_pass_fails(self):
        r = self.c.copy()
        self.assertEqual(run_gate("G3K", r)["result"], "PASS")    # a new G3K record after the lock
        self.assertIn("Stage 3 technical lock: bound evidence current", bad(r, "3"))   # the lock bound the older record

    # -------------------------------------------------------------- P1: fabricated notes never substitute
    def test_p1_note_alone_never_locks(self):
        r = self.c.copy()
        os.chmod(os.path.join(r, R3), 0o644)
        os.remove(os.path.join(r, R3))
        F.wt(r, "notes/parent_note.md", NOTE + "\n")
        F.wj(r, "artifacts/stage3_lock_note.json", {"note": NOTE, "locked": True})
        self.assertIn("Stage 3 technical lock: receipt written by the lock tool", bad(r, "3"))
        self.assertEqual(run_gate("G3", r, record=False)["result"], "FAIL")

    def test_p1_hand_written_receipt_fails(self):
        r = self.c.copy()
        os.chmod(os.path.join(r, R3), 0o644)
        F.wj(r, R3, {"stage": "3", "note": NOTE, "actor": "parent", "locked_at_utc": F._now_ts()})
        b = bad(r, "3")
        for n in ("receipt written by the lock tool", "history copy equals the receipt", "bound evidence current",
                  "every check passed before the lock", "runner ledger line names the receipt"):
            self.assertIn(f"Stage 3 technical lock: {n}", b)

    def test_p1_edited_copy_of_real_receipt_fails(self):
        r = self.c.copy()
        d = F.rj(r, R3)
        d["actor"], d["note"] = "parent", NOTE
        os.chmod(os.path.join(r, R3), 0o644)
        F.wj(r, R3, d)
        b = bad(r, "3")
        self.assertIn("Stage 3 technical lock: receipt written by the lock tool", b)
        self.assertIn("Stage 3 technical lock: runner ledger line names the receipt", b)

    def test_p1_fabricated_stage3_owner_approval_fails_even_with_a_valid_lock(self):
        r = self.c.copy()
        F.wj(r, "artifacts/stage3_owner_approval.json", {"approval_text": NOTE, "approval_timestamp": F._now_ts()})
        rec = run_gate("G3", r, record=False)
        self.assertIn("Owner approved the exact design hash", failed(rec))
        self.assertIn("Owner design approval: owner's own words captured", failed(rec))

    def test_p1_note_at_owner_lock_stage5(self):
        r = self.c.copy()
        ap = F.rj(r, "artifacts/stage5_owner_approval.json")
        ap["approval_text"], ap["capture"] = NOTE, F.wt(r, "notes/parent_note.md", NOTE + "\n")
        F.wj(r, "artifacts/stage5_owner_approval.json", ap)
        rec = run_gate("G5", r, record=False)
        self.assertTrue([c for c in failed(rec) if "owner's own words captured" in c], failed(rec))
        self.assertTrue([c for c in failed(rec) if "approval text is in the owner capture" in c], failed(rec))

    # -------------------------------------------------------------- refusals, write-once, crash retries
    def test_lock_refused_when_a_check_fails_and_nothing_written(self):
        r = self.c.copy()
        TL.supersede(r, "3", "test")
        os.remove(os.path.join(r, "artifacts/stage3/reviews/risk_reviewer_source_gates.json"))
        n = len(os.listdir(os.path.join(r, TL.DIR, "history")))
        with self.assertRaises(TL.Refused) as cm:
            TL.lock(r, "3", expect=expect(r))
        self.assertIn("not every check passed", str(cm.exception))
        self.assertFalse(os.path.exists(os.path.join(r, R3)))
        self.assertEqual(n, len(os.listdir(os.path.join(r, TL.DIR, "history"))))

    def test_write_once_and_supersede(self):
        r = self.c.copy()
        with self.assertRaises(TL.Refused):
            TL.lock(r, "3", expect=expect(r))
        TL.supersede(r, "3", "test re-lock")
        TL.lock(r, "3", expect=expect(r))
        self.assertEqual(bad(r, "3"), [])

    def test_stale_ledger_prefix_stops(self):
        r = self.c.copy()
        TL.supersede(r, "3", "test")
        e = expect(r)
        H.append_ledger(H.ledger_path(r), {"event": "Parent note", "actor": "parent"})
        with self.assertRaises(H.Stop):
            TL.lock(r, "3", expect=e)
        self.assertFalse(os.path.exists(os.path.join(r, R3)))

    def test_crash_at_every_step_then_retry(self):
        for step in ("after_readiness", "after_history", "after_receipt"):
            with self.subTest(step=step):
                r = self.c.copy()
                TL.supersede(r, "3", "test")
                TL._CRASH_AT = step
                try:
                    with self.assertRaises(TL.Crash):
                        TL.lock(r, "3", expect=expect(r))
                finally:
                    TL._CRASH_AT = None
                self.assertTrue(bad(r, "3"), "an interrupted lock is never valid")
                self.assertEqual(run_gate("G3", r, record=False)["result"], "FAIL")
                TL.lock(r, "3", expect=expect(r))
                self.assertEqual(bad(r, "3"), [])
                self.assertEqual(run_gate("G3", r, record=False)["result"], "PASS")

    # -------------------------------------------------------------- Stage 4 lock and Stage 5
    def test_stage4_lock_required_by_g5p_g5(self):
        r = self.c.copy()
        os.chmod(os.path.join(r, R4), 0o644)
        os.remove(os.path.join(r, R4))
        for gid in ("G5P", "G5"):
            self.assertIn("Stage 4 technical lock: receipt written by the lock tool", failed(run_gate(gid, r, record=False)), gid)

    def test_stage4_lock_refused_on_stale_g4c(self):
        r = self.c.copy()
        TL.supersede(r, "4", "test")
        F.add_g4c_review(r, [{"id": "RR4-9", "class": "advisory", "status": "open"}])
        with self.assertRaises(TL.Refused):
            TL.lock(r, "4", expect=expect(r))

    def test_stage5_never_falls_back_to_stage3_approval(self):
        r = self.c.copy()
        F.approve_design(r)          # a Stage 3 approval exists
        with mock.patch.object(AP, "prior_step_completed_at", return_value=None):
            t, basis = AP.previous_stage_time(r, "5")
            self.assertEqual(basis, "Stage 4 technical lock")
            os.chmod(os.path.join(r, R4), 0o644)
            os.remove(os.path.join(r, R4))
            t, basis = AP.previous_stage_time(r, "5")
            self.assertIsNone(t)
            self.assertEqual(basis, "nothing records Stage 4 as done")


CHAT2_RULING = [F.CHAT2[0],
                ("S2-M02R", "owner", "2026-11-09T10:04:00-06:00",
                 "Feasibility ruling: if active customer status can only be partly confirmed from the data, proceed and state "
                 "that limit. Anything else comes back to me."),
                ("S2-M03", "owner", "2026-11-09T10:05:00-06:00", "Approved, lock the framing.")]
QUOTE = "if active customer status can only be partly confirmed from the data, proceed and state that limit"
LIMIT = "active customer status can only be partly confirmed from the data"   # rc2 B1: the limit is the owner's words


class FeasibilityRuling(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("fix5f-")
        old = (F.CHAT2, F.add_live_stakeholder)

        def live(root):
            F.wt(root, "inputs/public/brief.md", F.BRIEF)
            F.wt(root, "inputs/stakeholder/persona.md", F.PERSONA)
            F.render_receipt_views(root, "1", "2")
            F.add_conversation(root, "1", F.CHAT1, F.STATEMENTS1, "S1-M04", "Confirm Stage 1 as written, lock it.")
            F.add_conversation(root, "2", CHAT2_RULING, F.STATEMENTS2, "S2-M03", "Approved, lock the framing.")
        try:
            F.add_live_stakeholder = live
            base = build_stage12(cls.tmp)
        finally:
            F.CHAT2, F.add_live_stakeholder = old
        for g in ("G1", "G2"):
            rec = run_gate(g, base)
            assert rec["result"] == "PASS", (g, failed(rec))
        cls.c = Copies(base)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def project(self, confirmed="partly", feas="partly", term="active customer status", ruling=True, cid="S2-M02R",
                quote=QUOTE, accept=("partly",), owner_decision=None, base=None, limit=LIMIT, rec_limit=LIMIT, bound=None,
                measured=None):
        r = base or self.c.copy()
        t1 = {"term": term, "confirmed": confirmed, "reason": "status flag only partly populated"}
        if rec_limit is not None and confirmed in ("partly", "no"):
            t1["limit"] = rec_limit      # rc2 B1: the term records the limit it claims is within the owner's
        if measured is not None:
            t1["measured"] = measured
        extra = {"terms": [t1,
                           {"term": "order amount", "confirmed": "yes"}]}
        F.add_feasibility(r, feas=feas, extra_q=extra)
        if owner_decision:
            d = F.rj(r, "artifacts/stage2f_feasibility.json")
            d["owner_decision"] = owner_decision
            F.wj(r, "artifacts/stage2f_feasibility.json", d)
            F.review(r, "artifacts/stage2f/reviews/risk_reviewer_feasibility.json", "risk_reviewer", ["artifacts/stage2f_feasibility.json"])
        if ruling:
            F.wj(r, "artifacts/stage2_feasibility_ruling.json", {
                "capture": cid, "quote": quote,
                "conditions": [dict({"term": "active customer status", "accept": list(accept), "limit": limit},
                                    **({"bound": bound} if bound else {}))]})
        return r

    def test_within_conditions_proceeds_without_pause(self):
        rec = run_gate("G2F", self.project(), record=False)
        self.assertEqual(rec["result"], "PASS", failed(rec))
        names = [c["check"] for c in rec["checks"]]
        self.assertIn("Limits within the owner's stated 2F conditions proceed", names)
        self.assertNotIn("Owner decision on partly/no", names)

    def test_outside_conditions_escalates_planted_and_caught(self):
        rec = run_gate("G2F", self.project(confirmed="no", feas="no"), record=False)
        self.assertIn("Owner decision on partly/no", failed(rec))
        det = [c["detail"] for c in rec["checks"] if c["check"] == "Owner decision on partly/no"][0]
        self.assertIn("outside the owner's stated conditions, escalate to the owner", det)
        self.assertIn("confirmed no", det)

    def test_outside_term_not_named_escalates(self):
        rec = run_gate("G2F", self.project(term="order date coverage"), record=False)
        self.assertIn("Owner decision on partly/no", failed(rec))

    def test_escalated_limit_passes_once_the_owner_decides(self):
        # rc2 (review B1), stricter: the old form (approval text plus a timestamp, nothing captured) now FAILs; only the
        # owner's captured words pass the escalation.
        od = {"decision": "proceed", "approval_text": "Proceed with the missing status limit stated.",
              "approval_timestamp": "2026-11-09T10:30:00-06:00"}
        rec = run_gate("G2F", self.project(confirmed="no", feas="no", owner_decision=od), record=False)
        self.assertIn("Owner decision on partly/no", failed(rec))
        self.assertIn("Owner decision captured in the owner's words", failed(rec))
        r = self.c.copy()
        od = F.owner_2f_decision(r, words="Proceed with the missing status limit stated.", ts="2026-11-09T10:30:00-06:00")
        rec = run_gate("G2F", self.project(confirmed="no", feas="no", owner_decision=od, base=r), record=False)
        self.assertEqual(rec["result"], "PASS", failed(rec))

    def test_question_weaker_than_its_terms_escalates(self):
        rec = run_gate("G2F", self.project(confirmed="partly", feas="no"), record=False)
        self.assertIn("Owner decision on partly/no", failed(rec))

    def test_ruling_not_at_the_lock_or_not_in_words_fails(self):
        for kw, why in ((dict(cid="S2-M01"), "not the owner's"), (dict(quote="proceed whatever happens"), "quote is not in"),
                        (dict(cid="S2-M03", quote="Approved, lock the framing."), "not in the owner's words")):
            with self.subTest(why=why):
                rec = run_gate("G2F", self.project(**kw), record=False)
                self.assertIn("Owner's conditional 2F ruling captured at the Stage 2 lock", failed(rec))

    def test_no_ruling_unchanged_partly_needs_owner(self):
        rec = run_gate("G2F", self.project(ruling=False), record=False)
        self.assertIn("Owner decision on partly/no", failed(rec))

    def test_weakest_term_rule_kept(self):
        rec = run_gate("G2F", self.project(confirmed="partly", feas="yes"), record=False)
        self.assertIn("Question question-1 no term weaker than the question unless the owner ruled", failed(rec))


if __name__ == "__main__":
    unittest.main()
