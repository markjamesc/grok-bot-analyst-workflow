"""FIX_PLAN_v01 item 7: packet preflight in the runner (plant P7), SQL preflight (plant P6), bullet-form MISSING INPUT,
and the check contract's fixture-only negatives. Synthetic projects only; no case data."""
from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout

from gates import derivability as DV
from gates import handoff as H
from gates import readiness as RD
from gates import sql_preflight as SP
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, build_through_g4d, tmpdir
from gates.tests.test_fix_v01_item2_handoff import base_project

SCHEMA = {"orders": ["id", "customer_id", "amount"], "customers": ["id", "name"]}
SECRET_NAME = "zz_hidden_name_v01.csv"


def body(root, pid, role="Risk Reviewer", stage="3", inputs=("docs/design_note.md",), expected=None, extra="", attach_required=True):
    """attach_required: the (stage, role) required attachments that exist are added to INPUTS (rc2 review M9 added the
    Stage 3 Risk Reviewer to the built-in map); tests of the required-attachment refusal pass False."""
    inputs = list(inputs)
    if attach_required:
        slug = role.strip().lower().replace(" ", "-")
        inputs += [p for p in H.REQUIRED_ATTACH.get((stage, slug), ()) if p not in inputs and os.path.isfile(os.path.join(root, p))]
    return F.packet_text(root, pid, role=role, stage=stage, inputs=inputs, extra=extra,
                         expected=expected or f"work/risk_reviewer/{pid}/review.json")


class PacketPreflight(unittest.TestCase):
    def setUp(self):
        self.root = base_project()
        self.ledger = os.path.join(self.root, "control/run_ledger.jsonl")
        _ = F.rj(self.root, H.INDEX)
        idx = F.rj(self.root, H.INDEX)
        idx["trap_prefixes"] = ["work/trap/"]
        F.wj(self.root, H.INDEX, idx)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def prep(self, pid, data):
        return H.prepare(self.root, pid, data, H.ledger_prefix(self.ledger))

    def refused(self, pid, data):
        with self.assertRaises(H.Stop) as cm:
            self.prep(pid, data)
        self.assertFalse(os.path.exists(os.path.join(self.root, f"packets/stage3/{pid}.md")), "nothing written")
        return str(cm.exception)

    def test_good_packet_passes(self):
        out = self.prep("PF-1", body(self.root, "PF-1"))
        self.assertTrue(os.path.exists(os.path.join(self.root, "packets/stage3/PF-1.md")))
        self.assertTrue(out["done"])

    def test_p7_output_in_protected_or_trap_folder_refused_no_name_exposed(self):
        for i, d in enumerate(("work/sql_analyst", "work/trap", "private/out", "control/x")):
            os.makedirs(os.path.join(self.root, d), exist_ok=True)
            F.wt(self.root, f"{d}/{SECRET_NAME}", "x\n")
            msg = self.refused(f"PF-P7{i}", body(self.root, f"PF-P7{i}", expected=f"{d}/review_{i}.json"))
            self.assertIn("protected or a trap", msg)
            self.assertNotIn(SECRET_NAME, msg, "no file name inside the folder is exposed")

    def test_protected_folder_named_in_inputs_refused(self):
        F.wt(self.root, "control/notes.md", "x\n")
        msg = self.refused("PF-2", body(self.root, "PF-2", inputs=("docs/design_note.md", "control/notes.md")))
        self.assertIn("protected or trap folder is named in", msg)

    def test_non_root_relative_output_refused(self):
        for i, p in enumerate(("/tmp/out.json", "../out.json")):
            msg = self.refused(f"PF-3{i}", body(self.root, f"PF-3{i}", expected=p))
            self.assertIn("root-relative", msg)

    def test_existing_output_refused(self):
        F.wt(self.root, "work/risk_reviewer/PF-4/review.json", "{}\n")
        self.assertIn("already exist", self.refused("PF-4", body(self.root, "PF-4")))

    def test_missing_definition_or_contract_refused(self):
        F.wt(self.root, "artifacts/stage2_framing.json", "{}\n")
        msg = self.refused("PF-5", body(self.root, "PF-5", role="SQL Analyst", inputs=("docs/design_note.md", "artifacts/stage2_framing.json"),
                                        expected="work/sql/PF-5_out.sql", attach_required=False))
        self.assertIn("artifacts/stage3/check_contract.json", msg)
        F.wj(self.root, "artifacts/stage3/check_contract.json", {"checks": []})
        self.prep("PF-6", body(self.root, "PF-6", role="SQL Analyst", expected="work/sql/PF-6_out.sql",
                               inputs=("docs/design_note.md", "artifacts/stage2_framing.json", "artifacts/stage3/check_contract.json")))

    def test_missing_input_refused(self):
        msg = self.refused("PF-7", body(self.root, "PF-7", inputs=("docs/design_note.md", ("x", "  - docs/missing_note.md"))))
        self.assertIn("docs/missing_note.md", msg)


class StaleVersionInPacket(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("fix7-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_typed_stale_version_refused_current_passes(self):
        r = self.c.copy()
        F.wt(r, "docs/rules/rules_v01.md", "old\n")
        F.wt(r, "docs/rules/rules_v02.md", "current\n")
        d = F.rj(r, "artifacts/stage3_grok_design.json")
        d["rules"] = F.ref(r, "docs/rules/rules_v02.md")
        F.wj(r, "artifacts/stage3_grok_design.json", d)
        led = H.ledger_path(r)
        b = body(r, "PF-8", inputs=("docs/rules/rules_v01.md",))
        with self.assertRaises(H.Stop) as cm:
            H.prepare(r, "PF-8", b, H.ledger_prefix(led))
        self.assertIn("rules_v01.md (current docs/rules/rules_v02.md)", str(cm.exception))
        H.prepare(r, "PF-9", body(r, "PF-9", inputs=("docs/rules/rules_v02.md",)), H.ledger_prefix(led))

    def test_contract_negatives_required(self):
        r = self.c.copy()
        name = "Check contract: fixture-only negatives cover every required category"
        get = lambda: [c for c in RD.design_readiness_checks(r, "first_candidate")["checks"] if c["check"] == name][0]
        self.assertEqual(get()["result"], "PASS")
        c = F.rj(r, "artifacts/stage3/check_contract.json")
        c["negatives"] = [n for n in c["negatives"] if n["category"] != "class_counts"]
        c["negatives"][0] = {"category": c["negatives"][0]["category"], "fixture": "F9"}    # undeclared fixture
        F.wj(r, "artifacts/stage3/check_contract.json", c)
        self.assertEqual(get()["result"], "FAIL")
        self.assertIn("class_counts", get()["detail"])


class SqlPreflight(unittest.TestCase):
    def test_clean_query_passes(self):
        self.assertEqual(SP.check("SELECT customer_id, SUM(amount) AS t FROM orders GROUP BY customer_id", SCHEMA), [])

    def test_p6_guard_refused_function_caught(self):
        # rc15 (review recheck v14), owner decision: replace() is a read-only text function and is allowed; a write named after it is
        # still refused by the pinned SELECT-only guard
        self.assertEqual(SP.check("SELECT REPLACE(name, ' ', '') AS n FROM customers", SCHEMA), [])
        p = SP.check("REPLACE INTO customers (id) VALUES ('x')", SCHEMA)
        self.assertTrue(p and "pinned SELECT-only rule" in p[0], p)

    def test_compound_select_order_by_caught(self):
        p = SP.check("SELECT id FROM orders UNION SELECT id FROM customers ORDER BY amount", SCHEMA)
        self.assertTrue(p and "engine refused" in p[0], p)

    def test_unknown_function_and_column_caught(self):
        self.assertTrue(SP.check("SELECT no_such_fn(id) FROM orders", SCHEMA))
        self.assertTrue(SP.check("SELECT missing_col FROM orders", SCHEMA))

    def test_write_refused_and_no_schema_fails(self):
        self.assertTrue(SP.check("DELETE FROM orders", SCHEMA))
        self.assertTrue(SP.check("SELECT 1", {}))

    def test_cli_with_feasibility_schema(self):
        root = tempfile.mkdtemp(prefix="fix7s-")
        try:
            F.add_feasibility(root)
            F.wt(root, "sql/ok.sql", "SELECT id FROM orders\n")
            F.wt(root, "sql/bad.sql", "REPLACE INTO orders (id) SELECT id FROM orders\n")  # rc15 (review recheck v14): a write
            with redirect_stdout(io.StringIO()) as buf:
                self.assertEqual(SP.main([root, "sql/ok.sql"]), 0)
                self.assertEqual(SP.main([root, "sql/ok.sql", "sql/bad.sql"]), 1)
            self.assertIn("pinned SELECT-only rule", buf.getvalue())
        finally:
            shutil.rmtree(root, ignore_errors=True)


class MissingInputBullets(unittest.TestCase):
    def test_bullet_forms_counted(self):
        txt = "- MISSING INPUT: definition A\n* MISSING INPUT: B\n\u2022 MISSING INPUT: C\nMISSING INPUT: D\nnot MISSING INPUT: E\n"
        self.assertEqual(DV.missing_lines(txt), ["definition A", "B", "C", "D"])


if __name__ == "__main__":
    unittest.main()
