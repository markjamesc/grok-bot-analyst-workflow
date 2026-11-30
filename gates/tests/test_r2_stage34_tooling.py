"""Round 2 regression tests (slimming review changes 8, 9 and 15), each with the negative cases the review's merged change
list names:
  change 8  - replay of case02 FR-01 (assembled package names the v02 design files) FAILs G3K and G3; corrected PASSes.
  change 9  - case02 v04 shape defects (bare-float tolerance, blank F1 keys) FAIL the lock precheck and no Stage 3 card or
              approval is produced; a well-shaped fixture set PASSes G4a/G4b against itself.
  change 15 - an ACC002-style incomplete build packet FAILs before send; the 20 versioned reports can be produced; a
              superseded FAIL receipt is not current at close (a stale one FAILs G4d).
Synthetic data only."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import unittest

from gates import approval as AP
from gates import lockprecheck as LP
from gates import methodology as M
from gates import packet_kind as PK
from gates import receipt as RC
from gates import stage4_receipts as S4R
from gates import stage_gates as SG
from gates import versioned_reports as VR
from gates.run import run_gate
from gates.packet import promote
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, build_through_g4d, check_result, failed, tmpdir

LP_CHECK = "Lock precheck: G4a/G4b PASS on the exact fixtures (no Stage 3 card before it)"
AP_LP = "Owner design approval: lock precheck (G4a/G4b on the exact fixtures) PASS before the approval"
ASSEMBLED = "Assembled design files name the locked design version"
STALE = "No stale FAIL Stage 4 receipt left current"


def _card(root, stage="3"):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = RC.main(["check", root, "--stage", stage])
    return code, json.loads(buf.getvalue())


@unittest.skipUnless(F.r_available(), "Rscript and the R repo (GATES_R_REPO) are needed")
class Round2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("r2-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def edit(self, r, rel, fn):
        d = F.rj(r, rel)
        fn(d)
        F.wj(r, rel, d)

    # ------------------------------------------------------------------ change 9: lock precheck before any Stage 3 card
    def test_c9_well_shaped_fixtures_pass_g4a_g4b_against_themselves(self):
        r = self.c.copy()
        rec = LP.run(r)
        self.assertEqual(rec["result"], "PASS", rec["failing"])
        counted = {c["check"] for c in rec["checks"] if c["counted"]}
        self.assertIn("Fixture F1 ra matches worked answer", counted)
        self.assertIn("summary: ra vs rb exact match", counted)
        # item 5: the Stage 3 technical lock is made after this precheck, so its G4a/G4b check is not counted here
        self.assertEqual({c["check"] for c in rec["checks"] if not c["counted"]},
                         {"G3 PASS and current (design locked)", "Stage 4 snapshot is the one G3S checked", "G4a PASS and current",
                          "Stage 3 technical lock valid"})

    def test_c9_bare_float_fixture_tolerance_fails_and_no_card(self):
        r = self.c.copy()
        self.edit(r, SG.GROK_DESIGN, lambda d: d["fixtures"][0].update(tolerance=1e-9))
        rec = LP.run(r)
        LP.record(r, rec)
        self.assertEqual(rec["result"], "FAIL")
        self.assertTrue(any("crashed" in c["detail"] for c in rec["checks"] if c["result"] == "FAIL"), rec["failing"])
        F.render_receipt_views(r, "3")
        code, out = _card(r)
        self.assertEqual((code, out["card"]), (1, None))
        self.assertEqual(check_result(out, LP_CHECK)["result"], "FAIL")

    def test_c9_bare_float_output_tolerance_fails(self):
        r = self.c.copy()
        self.edit(r, SG.GROK_DESIGN, lambda d: d["reconciliation"]["outputs"][0].update(tolerance=0.001))
        self.assertEqual(LP.run(r)["result"], "FAIL")

    def test_c9_blank_f1_keys_fail(self):
        r = self.c.copy()
        wa = F.wt(r, "fixtures/F1_expected_blank.csv", "customer_id,total,n_orders,decision\nc1,15.5,2,expand\n,7,1,hold\n")
        self.edit(r, SG.GROK_DESIGN, lambda d: d["fixtures"][0].update(worked_answer=wa))
        rec = LP.run(r)
        self.assertEqual(rec["result"], "FAIL")
        self.assertIn("G4a: Fixture F1 ra matches worked answer", rec["failing"])

    def test_c9_no_precheck_no_card_then_card(self):
        r = self.c.copy()
        for p in (LP.CURRENT,):
            os.remove(os.path.join(r, p))
        code, out = _card(r)
        self.assertEqual((code, out["card"]), (1, None))
        LP.record(r, LP.run(r))
        code, out = _card(r)
        self.assertEqual(code, 0, [c for c in out["checks"] if c["result"] != "PASS"])
        self.assertEqual(len(out["card"]), 4)

    def test_c9_approval_tool_refuses_without_current_precheck(self):
        r = self.c.copy()
        self.assertFalse(os.path.exists(os.path.join(r, AP.APPROVAL["3"])))  # item 5: Stage 3 owner approval is optional; when present it is validated in full
        self.edit(r, SG.GROK_DESIGN, lambda d: d["fixtures"][0].update(tolerance=1e-9))
        F.render_receipt_views(r, "3")
        LP.record(r, LP.run(r))
        AP.capture(r, "3", "A3-90", F._now_ts(), b"Approved: design hash as listed")
        exp = [F.sha(os.path.join(r, x)) for x in RC.RECEIPTS["3"]]
        with self.assertRaises(AP.SH.Refused) as cm:
            AP.approve(r, "3", "A3-90", "Approved: design hash as listed", exp)
        self.assertIn("Lock precheck", str(cm.exception))
        self.assertFalse(os.path.exists(os.path.join(r, AP.APPROVAL["3"])))

    def test_c9_design_changed_after_precheck_fails_g3(self):
        r = self.c.copy()
        F.approve_design(r)  # item 5: Stage 3 owner approval is optional; when present it is validated in full
        self.edit(r, SG.GROK_DESIGN, lambda d: d.update(note="edited after the lock precheck"))
        rec = run_gate("G3", r, record=False)
        self.assertEqual(check_result(rec, AP_LP)["result"], "FAIL")

    def test_c9_approval_citing_no_precheck_fails_g3(self):
        r = self.c.copy()
        F.approve_design(r)  # item 5: Stage 3 owner approval is optional; when present it is validated in full
        self.edit(r, AP.APPROVAL["3"], lambda d: d.pop("lockprecheck"))
        rec = run_gate("G3", r, record=False)
        self.assertEqual(check_result(rec, AP_LP)["result"], "FAIL")

    def test_c9_precheck_after_approval_fails_g3(self):
        r = self.c.copy()
        F.approve_design(r)  # item 5: Stage 3 owner approval is optional; when present it is validated in full
        self.edit(r, AP.APPROVAL["3"], lambda d: d.update(approval_timestamp="2026-01-01T00:00:00Z"))
        rec = run_gate("G3", r, record=False)
        self.assertIn("is not before", check_result(rec, AP_LP)["detail"])
        self.assertEqual(rec["result"], "FAIL")

    def test_c9_base_g3_passes_with_precheck(self):
        r = self.c.copy()
        self.assertEqual(run_gate("G3", r, record=False)["result"], "PASS")   # item 5: no owner approval needed
        F.approve_design(r)  # item 5: Stage 3 owner approval is optional; when present it is validated in full
        rec = run_gate("G3", r, record=False)
        self.assertEqual(rec["result"], "PASS", failed(rec))
        self.assertEqual(check_result(rec, AP_LP)["result"], "PASS")

    # ------------------------------------------------------------------ change 8: assembled package names the locked version
    def _fr01(self, r, line):
        F.wt(r, "docs/stage3/DESIGN_GATE_RECORD.md", "Design gate record (synthetic).\n" + line + "\n")

    def test_c8_fr01_replay_fails_g3k_and_g3(self):
        r = self.c.copy()
        self._fr01(r, "Deliverable plan: see docs/stage3/ANALYSIS_PLAN_v02.md for the build rules.")
        for gid in ("G3K", "G3"):
            rec = run_gate(gid, r, record=False)
            c = check_result(rec, ASSEMBLED)
            self.assertEqual(c["result"], "FAIL", gid)
            self.assertIn("docs/stage3/ANALYSIS_PLAN_v02.md", c["detail"])

    def test_c8_corrected_assembly_passes_g3k(self):
        r = self.c.copy()
        self._fr01(r, "Deliverable plan: see docs/stage3/ANALYSIS_PLAN_v01.md for the build rules.")
        rec = run_gate("G3K", r, record=False)
        self.assertEqual(rec["result"], "PASS", failed(rec))

    def test_c8_superseded_line_may_name_old_version(self):
        r = self.c.copy()
        self._fr01(r, "History: docs/stage3/ANALYSIS_PLAN_v00.md was superseded by the v01 plan.")
        self.assertEqual(check_result(run_gate("G3K", r, record=False), ASSEMBLED)["result"], "PASS")

    def test_c8_fixture_files_use_fixture_version(self):
        r = self.c.copy()
        self._fr01(r, "Fixtures: docs/stage3/fixtures/F1_expected_v03.csv")
        self.assertEqual(check_result(run_gate("G3K", r, record=False), ASSEMBLED)["result"], "FAIL")
        self._fr01(r, "Fixtures: docs/stage3/fixtures/F1_expected_v01.csv")
        self.assertEqual(check_result(run_gate("G3K", r, record=False), ASSEMBLED)["result"], "PASS")

    def test_c8_review_subject_and_missing_version(self):
        r = self.c.copy()
        F.wt(r, "docs/stage3/NOTE_v01.md", "Uses docs/stage3/DESIGN_v02.md\n")
        self.edit(r, SG.GROK_DESIGN, lambda d: d["review_subjects"].append("docs/stage3/NOTE_v01.md"))
        self.assertEqual(check_result(run_gate("G3K", r, record=False), ASSEMBLED)["result"], "FAIL")
        r2 = self.c.copy()
        self.edit(r2, "artifacts/stage3_locked_design.json", lambda d: d.update(design_version="final"))
        self.assertEqual(check_result(run_gate("G3K", r2, record=False), ASSEMBLED)["result"], "FAIL")

    # ------------------------------------------------------------------ change 15a: versioned reports for m_validation
    def test_c15a_reports_produced_and_bound(self):
        r = self.c.copy()
        res = VR.produce(r, "evidence-v2/methodology.json", "evidence-v3/methodology.json")
        self.assertEqual(res["result"], "PASS", res)
        self.assertEqual([t["id"] for t in res["tests"]], VR.expected_ids(F.rj(r, "artifacts/stage3_locked_design.json")))
        rep = F.rj(r, res["tests"][0]["report"])
        self.assertEqual((rep["id"], rep["result"], rep["tool"]), ("fixtures:R-A", "PASS", "gates.versioned_reports"))
        # the owning role points the Stage 4 receipt at the new methodology receipt: the R execution contract passes
        self.edit(r, "artifacts/stage4_validation_status.json",
                  lambda d: d["evidence_receipts"].update(methodology=res["receipt"]))
        checks = M.m_execution(M.m_read(os.path.join(r, "artifacts/stage3_locked_design.json")),
                               M.m_read(os.path.join(r, "artifacts/stage4_validation_status.json")), r)
        self.assertEqual([c["check"] for c in checks if c["result"] != "PASS"], [])
        with self.assertRaises(VR.Refused):
            VR.produce(r, "evidence-v2/methodology.json", "evidence-v3/methodology.json")   # write-once

    def test_c15a_twenty_reports(self):
        r = self.c.copy()
        ids = [f"mr{i}" for i in range(1, 9)]
        self.edit(r, "artifacts/stage3_locked_design.json", lambda d: d["methodology"].update(metamorphic=[
            dict(d["methodology"]["metamorphic"][0], id=i) for i in ids]))
        rec = F.rj(r, "evidence-v2/methodology.json")
        row = rec["metamorphic"][0]
        rec["metamorphic"] = [dict(row, id=i, path_id=p) for i in ids for p in ("R-A", "R-B")]
        F.wj(r, "evidence-x/methodology.json", rec)
        res = VR.produce(r, "evidence-x/methodology.json", "evidence-y/methodology.json")
        self.assertEqual(len(res["tests"]), 20)
        self.assertEqual(res["result"], "PASS", res)
        self.assertEqual(len(os.listdir(os.path.join(r, VR.REPORT_DIR))), 20 + len(F.rj(r, "evidence-v2/methodology.json")["test_versions"]["tests"]))

    def test_c15a_failing_evidence_is_written_as_fail(self):
        r = self.c.copy()
        rec = F.rj(r, "evidence-v2/methodology.json")
        rec["metamorphic"][1]["result"] = "FAIL"
        rec["replay"]["outputs"][0]["replayed"]["sha256"] = "0" * 64
        F.wj(r, "evidence-x/methodology.json", rec)
        os.remove(os.path.join(r, "artifacts/gates/G4b.json"))
        res = VR.produce(r, "evidence-x/methodology.json", "evidence-y/methodology.json")
        got = {t["id"]: t["result"] for t in res["tests"]}
        self.assertEqual(res["result"], "FAIL")
        self.assertEqual((got["replay"], got["reconciliation"], got["metamorphic:row_order:R-B"], got["fixtures:R-A"]),
                         ("FAIL", "FAIL", "FAIL", "PASS"))
        self.assertIn("Methodology versioned result replay", [c["check"] for c in res["m_validation"] if c["result"] == "FAIL"])

    def test_c15a_missing_component_refused(self):
        r = self.c.copy()
        os.remove(os.path.join(r, "config/analysis.json"))
        with self.assertRaises(VR.Refused):
            VR.produce(r, "evidence-v2/methodology.json", "evidence-y/methodology.json")

    # ------------------------------------------------------------------ change 15b: packet-kind completeness before send
    def _build_packet(self, r, pid="CASE-4-B1", drop=(), change=None, extra_inputs=(), code=None):
        m = F.rj(r, "artifacts/stage3_locked_design.json")["methodology"]
        vals = {"OUTPUT_RULES": m["operational"]["output_rules"], "CHECKPOINT_OUTPUT_RULES": m["operational"]["checkpoint_output_rules"],
                "CHECKPOINTS": m["checkpoints"], "RECEIPT_DEPENDENCIES": m["receipt_dependencies"]}
        if change:
            change(vals)
        secs = ""
        for k, v in vals.items():
            if k not in drop:
                secs += f"{k}:\n```json\n{json.dumps(v, indent=1)}\n```\n"
        if "ACCEPTED_CODE" not in drop:
            secs += "ACCEPTED_CODE:\n" + (code if code is not None else f"  - code/analysis.R sha256={F.sha(os.path.join(r, 'code/analysis.R'))}\n")
        body = F.packet_text(r, pid, role="Analyst R-B", stage="4", inputs=["inputs/source.csv", *extra_inputs],
                             expected="outputs/rb/summary.csv", extra="KIND: build\n" + secs)
        return body

    def _g0_with(self, r, body, pid="CASE-4-B1", status="answered"):
        rows = [("CASE-4-01", F.packet_text(r, "CASE-4-01"), "answered", F.reply_text("CASE-4-01")),
                (pid, body, status, F.reply_text(pid, produced=("outputs/rb/summary.csv",)))]
        F.add_packets(r, rows)
        return run_gate("G0", r, record=False)

    def test_c15b_complete_build_packet_passes(self):
        r = self.c.copy()
        rec = self._g0_with(r, self._build_packet(r))
        self.assertEqual(rec["result"], "PASS", failed(rec))
        self.assertEqual(check_result(rec, "Packet CASE-4-B1 build packet carries the locked contract sections")["result"], "PASS")
        self.assertTrue(all(o for _, o, _ in PK.check_file(r, "packets/grok/CASE-4-B1.md")))

    def test_c15b_acc002_incomplete_packet_fails_before_send(self):
        r = self.c.copy()
        body = self._build_packet(r, drop=("OUTPUT_RULES", "CHECKPOINTS", "RECEIPT_DEPENDENCIES"))
        F.wt(r, "packets/grok/CASE-4-B1.md", body)
        rows = PK.check_file(r, "packets/grok/CASE-4-B1.md")
        bad = [n for n, o, d in rows if not o]
        self.assertEqual(bad, ["Packet CASE-4-B1 build packet carries the locked contract sections"])
        self.assertIn("OUTPUT_RULES", [d for n, o, d in rows if not o][0])
        rec = self._g0_with(r, body, status="captured")
        self.assertIn("Packet CASE-4-B1 build packet carries the locked contract sections", failed(rec))
        code, msg = promote(r, "CASE-4-B1")
        self.assertEqual(code, 1, msg)

    def test_c15b_summary_instead_of_locked_section_fails(self):
        r = self.c.copy()
        body = self._build_packet(r, change=lambda v: v.update(OUTPUT_RULES=[{"field": "id", "kind": "computed", "rule": "summary"}]))
        self.assertIn("Packet CASE-4-B1 build packet carries the locked contract sections", failed(self._g0_with(r, body)))

    def test_c15b_accepted_code_stale_or_missing_component_fails(self):
        r = self.c.copy()
        stale = self._build_packet(r, code="  - code/analysis.R sha256=" + "a" * 64 + "\n")
        self.assertIn("Packet CASE-4-B1 build packet carries the locked contract sections", failed(self._g0_with(r, stale)))
        other = self._build_packet(r, code=f"  - config/analysis.json sha256={F.sha(os.path.join(r, 'config/analysis.json'))}\n")
        self.assertIn("Packet CASE-4-B1 build packet carries the locked contract sections", failed(self._g0_with(r, other)))

    def test_c15b_peer_output_in_build_packet_fails(self):
        r = self.c.copy()
        body = self._build_packet(r, extra_inputs=("outputs/ra/summary.csv",))
        self.assertIn("Packet CASE-4-B1 build packet shows no peer or comparison output", failed(self._g0_with(r, body)))

    def test_c15b_review_packet_needs_must_fix_or_advisory(self):
        r = self.c.copy()
        body = F.packet_text(r, "CASE-4-01").replace("report findings as must fix or advisory", "say what you think")
        F.add_packets(r, [("CASE-4-01", body, "answered", F.reply_text("CASE-4-01"))])
        self.assertIn("Packet CASE-4-01 review packet complete", failed(run_gate("G0", r, record=False)))

    def test_c15b_unknown_kind_fails(self):
        r = self.c.copy()
        body = F.packet_text(r, "CASE-4-01", extra="KIND: summary\n")
        F.add_packets(r, [("CASE-4-01", body, "answered", F.reply_text("CASE-4-01"))])
        self.assertIn("Packet CASE-4-01 packet kind known", failed(run_gate("G0", r, record=False)))

    # ------------------------------------------------------------------ change 15c: stale FAIL receipts superseded
    def _stale(self, r):
        old = F.rj(r, "evidence-v2/lineage.json")
        old["status"] = "FAIL"
        F.wj(r, "evidence-v1/lineage.json", old)

    def test_c15c_stale_fail_receipt_fails_g4d_then_superseded_passes(self):
        r = self.c.copy()
        self._stale(r)
        rec = run_gate("G4d", r, record=False)
        c = check_result(rec, STALE)
        self.assertEqual((c["result"], rec["result"]), ("FAIL", "FAIL"))
        self.assertIn("evidence-v1/lineage.json", c["detail"])
        S4R.supersede(r, "evidence-v1/lineage.json", "evidence-v2/lineage.json", "v2 rerun after the lineage fix passed")
        rec = run_gate("G4d", r, record=False)
        self.assertEqual(rec["result"], "PASS", failed(rec))

    def test_c15c_stale_old_stage4_receipt_version_fails(self):
        r = self.c.copy()
        s4 = F.rj(r, "artifacts/stage4_validation_status.json")
        F.wj(r, "artifacts/stage4_validation_status_v01.json", dict(s4, status="FAIL"))
        self.assertEqual(check_result(run_gate("G4d", r, record=False), STALE)["result"], "FAIL")

    def test_c15c_supersede_refusals(self):
        r = self.c.copy()
        self._stale(r)
        for old, new, why in (("evidence-v2/lineage.json", "evidence-v1/lineage.json", "real reason"),   # old not FAIL
                              ("evidence-v1/lineage.json", "evidence-v2/source.json", "real reason"),    # other receipt
                              ("evidence-v1/lineage.json", "evidence-v2/lineage.json", "TBD")):          # placeholder reason
            with self.assertRaises(ValueError):
                S4R.supersede(r, old, new, why)
        F.wj(r, "evidence-v9/lineage.json", F.rj(r, "evidence-v2/lineage.json"))
        with self.assertRaises(ValueError):                                                           # new not cited
            S4R.supersede(r, "evidence-v1/lineage.json", "evidence-v9/lineage.json", "real reason")

    def test_c15c_ledger_entry_with_changed_old_file_fails(self):
        r = self.c.copy()
        self._stale(r)
        S4R.supersede(r, "evidence-v1/lineage.json", "evidence-v2/lineage.json", "v2 rerun after the lineage fix passed")
        old = F.rj(r, "evidence-v1/lineage.json")
        old["note"] = "edited after supersession"
        F.wj(r, "evidence-v1/lineage.json", old)
        self.assertEqual(check_result(run_gate("G4d", r, record=False), STALE)["result"], "FAIL")


if __name__ == "__main__":
    unittest.main()
