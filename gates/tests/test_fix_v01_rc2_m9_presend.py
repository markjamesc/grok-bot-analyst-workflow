"""rc2 review M9: predispatch protection is complete.

- protected folders are checked on the canonical path too (an internal symlink alias is refused);
- the SQL preflight runs on every SQL attachment, and send_record revalidates the packet and SQL preflight on the current
  dispatch inputs;
- the Stage 3 Risk Reviewer has required attachments (definitions and validation components).
Synthetic projects only (no case data, no snapshot). Tests marked rc1-fail fail on rc1 (deedf82) and pass on rc2."""
from __future__ import annotations

import os
import shutil
import unittest

from gates import handoff as H
from gates.tests import fixture_project as F
from gates.tests.test_fix_v01_item2_handoff import REQUIRED_S3_RISK, base_project

FEAS = "artifacts/stage2f_feasibility.json"


def feasibility(root, tables):
    F.wj(root, FEAS, {"stage": "2F", "questions": [{"question_id": "q1", "feasibility": "yes", "reason": "synthetic",
                                                   "structure": [{"table": t, "column": c} for t, cs in tables.items() for c in cs]}]})


class Presend(unittest.TestCase):
    def setUp(self):
        self.root = base_project()
        self.ledger = os.path.join(self.root, "control/run_ledger.jsonl")
        H._CRASH_AT = None

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def exp(self):
        return H.ledger_prefix(self.ledger)

    def body(self, pid, inputs=None, expected=None, role="Risk Reviewer"):
        return F.packet_text(self.root, pid, role=role, stage="3",
                             inputs=inputs if inputs is not None else ["docs/design_note.md"] + REQUIRED_S3_RISK,
                             expected=expected or f"work/risk_reviewer/{pid}_review.json")

    def row(self, pid):
        return [p for p in F.rj(self.root, H.INDEX)["packets"] if p["id"] == pid][0]

    # ------------------------------------------------------------ canonical paths
    def test_output_through_a_symlink_alias_of_a_protected_folder_is_refused(self):     # rc1-fail
        os.makedirs(os.path.join(self.root, "work/sql_analyst"), exist_ok=True)
        os.symlink("sql_analyst", os.path.join(self.root, "work/alias"))
        with self.assertRaises(H.Stop) as cm:
            H.prepare(self.root, "PS-1", self.body("PS-1", expected="work/alias/PS-1_review.json"), self.exp(), ledger=self.ledger)
        self.assertIn("protected", str(cm.exception))
        self.assertFalse(os.path.exists(os.path.join(self.root, "packets/stage3/PS-1.md")))

    def test_input_through_a_symlink_alias_of_control_is_refused(self):                 # rc1-fail
        F.wt(self.root, "control/notes.md", "parent notes\n")
        os.symlink("control", os.path.join(self.root, "ctl"))
        with self.assertRaises(H.Stop):
            H.prepare(self.root, "PS-2", self.body("PS-2", inputs=["docs/design_note.md", "ctl/notes.md"] + REQUIRED_S3_RISK),
                      self.exp(), ledger=self.ledger)

    def test_plain_folder_is_not_mistaken_for_a_protected_one(self):
        H.prepare(self.root, "PS-3", self.body("PS-3"), self.exp(), ledger=self.ledger)
        self.assertEqual(self.row("PS-3")["status"], "draft")

    # ------------------------------------------------------------ SQL preflight in the runner
    def test_sql_attachment_refused_by_the_sql_preflight_at_prepare(self):              # rc1-fail
        feasibility(self.root, {"orders": ["id", "amount"]})
        F.wt(self.root, "sql/q_v01.sql", "SELECT id FROM orders; DELETE FROM orders\n")
        with self.assertRaises(H.Stop) as cm:
            H.prepare(self.root, "PS-4", self.body("PS-4", inputs=["docs/design_note.md", "sql/q_v01.sql"] + REQUIRED_S3_RISK),
                      self.exp(), ledger=self.ledger)
        self.assertIn("SQL preflight", str(cm.exception))

    def test_send_record_revalidates_the_sql_preflight(self):                           # rc1-fail
        feasibility(self.root, {"orders": ["id", "amount"]})
        F.wt(self.root, "sql/q_v01.sql", "SELECT id, amount FROM orders WHERE amount < 0\n")
        H.prepare(self.root, "PS-5", self.body("PS-5", inputs=["docs/design_note.md", "sql/q_v01.sql"] + REQUIRED_S3_RISK),
                  self.exp(), ledger=self.ledger)
        feasibility(self.root, {"customers": ["id"]})      # the frozen schema no longer has the table the query reads
        with self.assertRaises(H.Stop) as cm:
            H.send_record(self.root, "PS-5", "delivered", self.exp(), ai="provider-a", ledger=self.ledger)
        self.assertIn("preflight FAIL before send", str(cm.exception))
        self.assertEqual(self.row("PS-5")["status"], "draft")

    # ------------------------------------------------------------ Stage 3 Risk Reviewer attachments
    def test_stage3_risk_reviewer_without_framing_and_contract_is_refused(self):        # rc1-fail
        with self.assertRaises(H.Stop) as cm:
            H.prepare(self.root, "PS-6", self.body("PS-6", inputs=["docs/design_note.md"]), self.exp(), ledger=self.ledger)
        self.assertIn("artifacts/stage3/check_contract.json", str(cm.exception))
        self.assertIn("risk-reviewer", {r for _s, r in H.REQUIRED_ATTACH if _s == "3"})


if __name__ == "__main__":
    unittest.main()
