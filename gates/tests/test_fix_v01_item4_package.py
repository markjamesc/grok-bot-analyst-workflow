"""FIX_PLAN_v01 item 4: package manifest, reference lint over the dependency closure, decision-output labels, G3S rerun on
changed SQL, check contract (producers, scopes, overbroad stops) and the severity threshold with one repair matrix.

Synthetic projects only (fixture_project); no case data. Every new check has a planted negative and a positive control."""
from __future__ import annotations

import os
import shutil
import unittest

from gates import package as PKG
from gates import readiness as RD
from gates import severity as SV
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, build_through_g4d, tmpdir

LINT = "Reference lint: no stale or dangling operative reference in the dependency closure"
LABELS = "Decision outputs carry no display or provenance labels"
RERUN = "Changed operative SQL has a G3S rerun"
PRODUCER = "Check contract: every producer exists"
SCOPE = "Check contract: every scope stated"
OVERBROAD = "Check contract: no stop rule reaches a fixture expected to complete"
CONTRACT = "artifacts/stage3/check_contract.json"
DESIGN = "artifacts/stage3_grok_design.json"


def _edit(r, rel, fn):
    d = F.rj(r, rel)
    fn(d)
    F.wj(r, rel, d)


class Package(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("fix4-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def check(self, r, name):
        rec = RD.design_readiness_checks(r, "prelock")
        hit = [c for c in rec["checks"] if c["check"] == name]
        self.assertEqual(len(hit), 1, name)
        return hit[0]

    def plant_rules(self, r, note_line):
        F.wt(r, "docs/rules/rules_v01.md", "rule text, first version\n")
        F.wt(r, "docs/rules/rules_v02.md", "rule text, current version\n")
        F.wt(r, "docs/notes/method_note_v01.md", "Method note.\n" + note_line + "\n")
        _edit(r, DESIGN, lambda d: d.update(rules=F.ref(r, "docs/rules/rules_v02.md"),
                                             method_note="see docs/notes/method_note_v01.md"))

    # -------------------------------------------------------------- positive control
    def test_good_project_all_item4_checks_pass(self):
        r = self.c.copy()
        for n in (LINT, LABELS, RERUN, PRODUCER, SCOPE, OVERBROAD,
                  "Check contract: every check states rule, producer, columns, consumer, stage, scope and a failing example"):
            self.assertEqual(self.check(r, n)["result"], "PASS", n)

    def test_manifest_lists_closure_with_kinds_and_dependencies(self):
        r = self.c.copy()
        m = PKG.build_manifest(r)
        paths = {f["path"]: f for f in m["files"]}
        self.assertIn(DESIGN, paths)
        self.assertIn("artifacts/stage3/source_gates/manifest.json", paths)
        sql = [p for p in paths if p.startswith("sql/g3s/")]
        self.assertTrue(sql)
        self.assertEqual(paths[sql[0]]["kind"], "sql")
        self.assertIn(sql[0], paths["artifacts/stage3/source_gates/manifest.json"]["depends_on"])
        self.assertTrue(all(f["sha256"] for f in m["files"]))
        self.assertEqual(PKG.main(["build", r]), 0)
        self.assertTrue(os.path.isfile(os.path.join(r, PKG.MANIFEST["3"])))

    # -------------------------------------------------------------- reference lint
    def test_indirect_stale_reference_caught(self):
        r = self.c.copy()
        self.plant_rules(r, "Apply the rule in docs/rules/rules_v01.md to each order.")
        c = self.check(r, LINT)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("docs/notes/method_note_v01.md:2 names docs/rules/rules_v01.md", c["detail"])
        self.assertIn("current docs/rules/rules_v02.md", c["detail"])
        self.assertEqual(PKG.main(["lint", r]), 1)

    def test_historical_label_triggers_nothing(self):
        r = self.c.copy()
        self.plant_rules(r, "History: docs/rules/rules_v01.md was superseded by docs/rules/rules_v02.md.")
        self.assertEqual(self.check(r, LINT)["result"], "PASS")

    def test_leading_sql_header_allowed_but_body_reference_caught(self):
        r = self.c.copy()
        self.plant_rules(r, "Current rule: docs/rules/rules_v02.md")
        sql = [p for p in (f["path"] for f in PKG.build_manifest(r)["files"]) if p.startswith("sql/g3s/")][0]
        body = open(os.path.join(r, sql)).read()
        F.wt(r, sql, "-- originally written against docs/rules/rules_v01.md\n" + body)
        self.assertEqual(PKG.lint(r), [])
        F.wt(r, sql, body + "-- applies docs/rules/rules_v01.md\n")
        self.assertTrue([x for x in PKG.lint(r) if x["file"] == sql])

    def test_dangling_versioned_reference_caught(self):
        r = self.c.copy()
        F.wt(r, "docs/notes/method_note_v01.md", "Use docs/rules/rules_v09.md.\n")
        _edit(r, DESIGN, lambda d: d.update(method_note="see docs/notes/method_note_v01.md"))
        c = self.check(r, LINT)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("versioned file does not exist", c["detail"])

    # -------------------------------------------------------------- decision-output labels
    def test_label_in_decision_output_caught_without_values(self):
        r = self.c.copy()
        p = os.path.join(r, "fixtures/F1_expected.csv")
        rows = open(p).read().splitlines()
        F.wt(r, "fixtures/F1_expected.csv", "\n".join([rows[0] + ",source"] + [x + ",docs/rules/rules_v01.md" for x in rows[1:]]) + "\n")
        _edit(r, DESIGN, lambda d: d["fixtures"][0].update(worked_answer=F.ref(r, "fixtures/F1_expected.csv")))
        c = self.check(r, LABELS)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("column 'source'", c["detail"])
        self.assertNotIn("rules_v01", c["detail"], "the finding reports the column and row count, not the values")

    # -------------------------------------------------------------- G3S rerun on changed SQL
    def test_changed_sql_forces_g3s_rerun(self):
        r = self.c.copy()
        self.assertEqual(self.check(r, RERUN)["result"], "PASS")
        sql = [p for p in (f["path"] for f in PKG.build_manifest(r)["files"]) if p.startswith("sql/g3s/")][0]
        F.wt(r, sql, open(os.path.join(r, sql)).read() + "-- touched\n")
        c = self.check(r, RERUN)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn(sql, c["detail"])
        deps = PKG.dependents(r, [sql])
        self.assertIn("artifacts/stage3/source_gates/manifest.json", deps)
        self.assertIn("artifacts/stage3/reviews/risk_reviewer_source_gates.json", deps)

    # -------------------------------------------------------------- check contract
    def test_missing_contract_fails(self):
        r = self.c.copy()
        os.remove(os.path.join(r, CONTRACT))
        rec = RD.design_readiness_checks(r, "prelock")
        self.assertEqual(rec["result"], "FAIL")
        self.assertTrue([c for c in rec["checks"] if "Check contract" in c["check"] and c["result"] == "FAIL"])

    def test_missing_producer_fails(self):
        r = self.c.copy()
        _edit(r, CONTRACT, lambda c: c["checks"].append({
            "id": "E7_class_counts", "rule": "class counts reconcile", "producer": {"path": "sql/stage4/class_counts_v09.sql"},
            "columns": ["class", "n"], "consumer": "independent class-count verification", "stage": "4", "scope": "snapshot",
            "failing_example": "a class with a different count", "kind": "check"}))
        c = self.check(r, PRODUCER)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("E7_class_counts", c["detail"])

    def test_unstated_scope_fails(self):
        r = self.c.copy()
        _edit(r, CONTRACT, lambda c: c["checks"][0].update(scope="all"))
        self.assertEqual(self.check(r, SCOPE)["result"], "FAIL")

    def test_overbroad_stop_fails_and_bounded_stop_passes(self):
        r = self.c.copy()
        _edit(r, DESIGN, lambda d: d["fixtures"][0].update(expected_outcome="complete"))
        stop = {"id": "STOP_overbroad", "rule": "stop on any duplicated customer", "producer": {"path": "fixtures/F1_input.csv"},
                "columns": ["customer_id"], "consumer": "Stage 4 implementation", "stage": "4", "scope": "both",
                "failing_example": "two rows for one customer stop the run", "kind": "stop", "hits_fixtures": ["F1"],
                "when": {"column": "customer_id", "op": "==", "value": "c1"}}
        _edit(r, CONTRACT, lambda c: c["checks"].append(stop))
        c = self.check(r, OVERBROAD)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("STOP_overbroad", c["detail"])
        # rc2 review M6 (stricter): declaring no hits no longer hides the reach; the reach is computed on the fixture inputs
        _edit(r, CONTRACT, lambda c: c["checks"][-1].update(hits_fixtures=[]))
        c = self.check(r, OVERBROAD)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("computed reach ['F1']", c["detail"])
        # rc3 review M6 (stricter): declaring the stop's scope as the snapshot no longer skips the reach; the fixtures model
        # the snapshot, so the same condition is still overbroad
        _edit(r, CONTRACT, lambda c: c["checks"][-1].update(scope="snapshot"))
        c = self.check(r, OVERBROAD)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("computed reach ['F1']", c["detail"])
        # a stop whose condition reaches no completing fixture passes (whatever its scope)
        _edit(r, CONTRACT, lambda c: c["checks"][-1].update(when={"column": "customer_id", "op": "==", "value": "c9"}))
        self.assertEqual(self.check(r, OVERBROAD)["result"], "PASS")


class Severity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("fix4s-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def matrix(self, r, findings, recheck=None):
        ruling = F.wt(r, "artifacts/stage3/repairs/ruling_b1.md", "Parent ruling for batch b1\n")
        return F.wj(r, "artifacts/stage3/repairs/b1.json", {"batch": "b1", "ruling": ruling, "findings": findings,
                                                            "recheck": recheck or []})["path"]

    def res(self, r, rel):
        return {c["check"]: c["result"] for c in SV.matrix_checks(r, rel)}

    def test_round_only_for_substantive(self):
        self.assertFalse(SV.round_needed([{"kind": "stale_reference"}, {"kind": "label_lag"}]))
        self.assertTrue(SV.round_needed([{"kind": "wording"}, {"kind": "stop_scope"}]))
        self.assertEqual(SV.classify("missing_producer"), "substantive")

    def test_good_matrix_passes_with_dependents_rechecked(self):
        r = self.c.copy()
        sql = [p for p in (f["path"] for f in PKG.build_manifest(r)["files"]) if p.startswith("sql/g3s/")][0]
        need = [sql] + PKG.dependents(r, [sql])
        ruling = F.wt(r, "artifacts/stage3/repairs/ruling_b1.md", "Parent ruling for batch b1\n")
        # rc2 review M7 (stricter): the recheck is an authenticated recheck RESULT record, not a list of file hashes
        rc = F.recheck_record(r, "b1", "risk_reviewer", ruling, need)
        rel = self.matrix(r, [{"id": "S1", "kind": "stop_scope", "class": "substantive", "changed_files": [sql],
                               "evidence": "stop rule limited to the snapshot", "reviewer": "risk_reviewer"},
                              {"id": "W1", "kind": "wording", "changed_files": []}],
                          [rc])
        out = self.res(r, rel)
        self.assertTrue(all(v == "PASS" for v in out.values()), out)
        self.assertEqual(SV.main(["check", r, rel]), 0)

    def test_downgraded_class_fails(self):
        r = self.c.copy()
        rel = self.matrix(r, [{"id": "S1", "kind": "missing_producer", "class": "script_fix", "changed_files": []}])
        self.assertEqual(self.res(r, rel)["No finding re-classed against its kind"], "FAIL")

    def test_substantive_without_reviewer_fails(self):
        r = self.c.copy()
        rel = self.matrix(r, [{"id": "S1", "kind": "near_miss_branches", "changed_files": [], "evidence": "added"}])
        self.assertEqual(self.res(r, rel)["Substantive findings have evidence and an independent reviewer"], "FAIL")

    def test_recheck_missing_dependent_fails(self):
        r = self.c.copy()
        sql = [p for p in (f["path"] for f in PKG.build_manifest(r)["files"]) if p.startswith("sql/g3s/")][0]
        rel = self.matrix(r, [{"id": "S1", "kind": "stop_scope", "changed_files": [sql], "evidence": "x", "reviewer": "risk_reviewer"}],
                          [F.ref(r, sql)])
        self.assertEqual(self.res(r, rel)["Recheck covers every changed file and dependent"], "FAIL")

    def test_round_for_script_fix_refused_and_unknown_kind_fails(self):
        r = self.c.copy()
        rel = self.matrix(r, [{"id": "W1", "kind": "wording", "opens_round": True}, {"id": "X", "kind": "made_up"}])
        out = self.res(r, rel)
        self.assertEqual(out["No review round for script fixes or dispositions"], "FAIL")
        self.assertEqual(out["Every finding has a known kind"], "FAIL")
        self.assertEqual(SV.main(["check", r, rel]), 1)


if __name__ == "__main__":
    unittest.main()
