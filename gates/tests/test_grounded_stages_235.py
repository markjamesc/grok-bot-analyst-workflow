"""Grounded term, rule and recommendation checks on synthetic, independently sealed projects."""
import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gates import stage_gates as SG
from gates.common import gate_record_current
from gates.run import run_gate
from gates.tests import fixture_project as F
from gates.tests import slim_bases as B



def refresh_stage2_lock(root):
    """Re-bind the Stage 2 owner lock to the current framing after a test edit."""
    from gates import stakeholder as SH
    F.render_receipt_views(root, "2")
    path = os.path.join(root, SH.lock_rel("2"))
    if os.path.exists(path):
        os.remove(path)
    SH.lock(root, "2", "S2-M02", "Approved, lock the framing.")


CRITIQUE = "artifacts/stage2/reviews/second_designer_critique.json"
FRAMING = "artifacts/stage2_framing.json"
EVIDENCE = "outputs/ra/summary.csv"
RATE_CHECK = "Rate rules cover exact, bounded and no-rate results"
TRACE_CHECK = "Claim C2 condition backed by sealed evidence"
FINDING_CHECK = "Claim C2 findings resolve to rules and Stage 4 evidence"


def framing_case(tmp, case, flawed):
    extras = copy.deepcopy(F.EXTRAS)
    framing = extras["stage2_framing.json"]
    chat, statements = list(F.CHAT2), list(F.STATEMENTS2)
    if case == "1":
        term, meaning = "came back", "placed another order after the offer"
        reading = "placed an order that reached delivery"
        examples = {"inside": ["June order returned", "June order delivered"], "outside": ["Basket abandoned"]}
        schema = "orders.placed_at records when the customer placed an order. orders.delivered_at records delivery."
        choice = "Count only a repeat order that reached delivery."
        if not flawed:
            meaning, reading = reading, meaning
            examples = {"inside": ["June order delivered and kept", "June order delivered then returned"],
                        "outside": ["June order returned before delivery"]}
        chat.insert(-1, ("S2-choice", "stakeholder", "2026-11-09T10:03:00-06:00", choice))
        statements.append(("ST4", "S2-choice", "clarification", choice, None))
        framing["sources"].append({"statement": "ST4", "use": "clarification"})
        locator, settled = ("orders.placed_at" if flawed else "orders.delivered_at"), {
            "kind": "asked", "by": "stakeholder", "statement": "ST4"}
        verdict, separating = "ask_stakeholder", "An order placed in June was returned before delivery."
        classes = ("counts", "does not count")
        differs = "whether the June order reached delivery"
        producer, when = "the order system", "when the order was placed or delivered"
    else:
        term, meaning = "reported late", "customer says delivery missed the promised date"
        reading = "any mention of delivery timing"
        examples = {"inside": ["Promised Tuesday, arrived Friday", "It arrived three days after the promise"],
                    "outside": ["Will it arrive by Friday?"]}
        if flawed:
            examples["inside"].pop()
            meaning = "customer names both the promised and actual delivery weekdays"
        locator = "ticket.message"
        schema = "ticket.message records the customer's words. Count a reported missed promise. Exclude future questions."
        verdict, separating = "settled", examples["outside"][0]
        classes = ("counts as a report", "does not count")
        differs = "a completed past arrival versus a future question"
        producer, when = "the customer, in a message", "when the customer wrote about a completed delivery"
    body = f"{term}: {meaning}.\n{schema}\n"
    doc = {"path": F.SCHEMA_PATH, "sha256": hashlib.sha256(body.encode()).hexdigest()}
    if case == "2":
        settled = {"kind": "source", "doc": doc, "locator": "Exclude future questions"}
    examples = dict(examples, differs_by=differs)
    row = {"term": term, "meaning": meaning, "source": {"kind": "field", "doc": doc, "locator": locator,
           "records": schema, "relation": "defines", "produced_by": producer, "set_when": when},
           "other_readings": [reading], "examples": examples, "settled_by": settled}
    if case == "1" and flawed:
        row["other_readings"] = []
        row.pop("settled_by")
        row["examples"] = {"inside": examples["inside"], "outside": examples["outside"], "differs_by": differs}
    framing["terms"] = [row]
    framing["metric"] = meaning
    framing["analytical_question"] = f"How many customers {term} in the window?"
    framing["question_sentence"] = f"Count each eligible customer for whom {meaning}."
    framing["slots"] = {"unit": {"term": term}, "population": {"term": term},
                        "exposure": {"n/a": "The question counts eligible customers, not exposure groups."},
                        "outcome": {"term": term},
                        "window": {"n/a": "The window is the locked framing window."},
                        "measure": {"term": term},
                        "judgment": {"n/a": "The result is a descriptive count, not a causal claim."}}
    note = {"reading": reading, "separating_example": separating}
    with patch.multiple(F, EXTRAS=extras, SCHEMA_TEXT=body, CHAT2=chat, STATEMENTS2=statements):
        root = B.build_stage12(tmp, spelled_brief=False)
    F.wj(root, F.NOTE_REL, note)
    critique = F.rj(root, CRITIQUE)
    critique["term_checks"] = [{"term": term, "other_reading": reading, "separating_example": separating,
                                "lead_class": classes[0], "other_class": classes[1], "verdict": verdict}]
    F.wj(root, CRITIQUE, critique)
    # Refresh the critique subject hash after rewriting the note.
    critique = F.rj(root, CRITIQUE)
    subjects = []
    for item in critique.get("subjects", []):
        path = item.get("path")
        subjects.append(F.ref(root, path) if path == F.NOTE_REL else item)
    if not any(s.get("path") == F.NOTE_REL for s in subjects):
        subjects.append(F.ref(root, F.NOTE_REL))
    critique["subjects"] = subjects
    F.wj(root, CRITIQUE, critique)
    return root


def rate_case(tmp, flawed):
    extras = copy.deepcopy(F.EXTRAS)
    extras["stage1_decision.json"]["actions_per_result"].extend([
        {"result": "inconclusive", "action": "hold"}, {"result": "insufficient", "action": "hold"}])
    root = os.path.join(tmp, "rate")
    with patch.object(F, "EXTRAS", extras):
        F.build_r_project(root, last=4)
    F.add_stage2(root, os.path.join(tmp, "pin"))
    F.add_feasibility(root)
    F.add_stage3(root)
    F.add_stage4_outputs(root)
    design = F.rj(root, SG.GROK_DESIGN)
    outputs = F.rj(root, SG.OUTPUTS)
    branches = {}
    for name, counts, bounds, result in [
            ("exact", "2,3,0", "0.4,0.4", "below threshold"),
            ("bounded", "2,2,1", "0.4,0.4" if flawed else "0.4,0.6", "below threshold" if flawed else "inconclusive"),
            ("no_rate", "0,0,0", ",", "insufficient")]:
        source = F.wt(root, f"fixtures/{name}_input.csv", f"id,amount,returned,away,unknown\ncohort,0,{counts}\n")
        body = f"id,low,high,result\ncohort,{bounds},{result}\n"
        answer = F.wt(root, f"fixtures/{name}_expected.csv", body)
        design["fixtures"].append({"id": name, "keys": ["id"], "input": source, "worked_answer": answer})
        branches[name] = {"fixture": name, "result": result}
        for impl in SG.IMPLS:
            outputs["fixtures"][impl][name] = F.wt(root, f"outputs/{impl}/fixtures/{name}.csv", body)
    design["decision_thresholds"].append({"id": "TH2", "value": 0.5, "statement": "A range spanning half is inconclusive."})
    grounds = F.input_grounds(["returned"], "order amount",
                              "A qualifying return recorded under the locked meaning.",
                              {"kind": "fixture", "id": "exact"})
    grounds.extend(F.input_grounds(["away", "unknown"], "order amount",
                                   "Confirmed absence or an unresolved outcome after coverage of every source that could hold a qualifying return.",
                                   {"kind": "fixture", "id": "bounded"}, absence=True))
    design["judgment_rules"].append({
        "id": "return_rate", "kind": "rate", "claim_types": ["descriptive"], "inputs": ["returned", "away", "unknown"],
        "rule": "Divide confirmed returns and possible returns by all eligible customers. Withhold an empty rate.",
        "input_grounds": grounds,
        "conditions": [{"id": "eligible", "condition": "The denominator is known and nonempty.",
                        "check": {"kind": "fixture", "id": "no_rate"}, "if_fails": {"conclusion": "Report an insufficient denominator."}}],
        "fixtures": list(branches), "bound_columns": ["low", "high"], "branches": branches})
    design["decision_rule"] = {"id": "D1",
                               "branches": {"exact": "hold", "bounded": "hold", "no_rate": "hold"},
                               "fallback": "hold"}
    F.add_stage3(root, design_extra=design)
    F.wj(root, SG.OUTPUTS, outputs)
    for gate in ("G1", "G2", "G2F", "G3S", "G3K"):
        rec = run_gate(gate, root)
        assert rec["result"] == "PASS", (gate, B.failed(rec))
    F.before_gate(root, "G3")
    return root


def finish_case(tmp, case, flawed):
    extras = copy.deepcopy(F.EXTRAS)
    target = {"allowed_claim_types": ["descriptive", "associational", "recommendation"]}
    decision = extras["stage1_decision.json"]
    decision["actions_per_result"].extend([{"result": "affordable informative trial", "action": "run trial"},
                                           {"result": "unaffordable trial", "action": "keep current policy"}])
    decision["limits"].append("Trial cost cap 100 and maximum interval width 5.")
    decision["agreed_question"] += " Can a trial resolve the effect within budget?"
    cost = 120 if case == "5B" else 80
    comparison = {"id": "J1", "kind": "comparison", "rule": "Compare observed return rates across offer groups.",
                  "claim_types": ["descriptive", "associational"], "inputs": ["offered_rate", "comparison_rate"],
                  "input_grounds": F.input_grounds(
                      ["offered_rate", "comparison_rate"], "order amount",
                      "The observed return rate in each offer group under the locked meaning.",
                      {"kind": "fixture", "id": "F1"}),
                  "conditions": [{"id": "outcomes", "condition": "Both groups have follow-up.",
                                  "check": {"kind": "fixture", "id": "F1"},
                                  "if_fails": {"conclusion": "Restrict to observed outcomes."}}], "fixtures": ["F1"]}
    rules = [comparison]
    if case == "4":
        target.update(allowed_claim_types=target["allowed_claim_types"] + ["causal"], treatment="Offer",
                      comparator="No offer", identification_argument="Only independent assignment identifies the effect.")
        rules.append(dict(comparison, id="J2", kind="causal", claim_types=["causal"],
                          rule="Estimate the effect only under independent assignment.",
                          assumptions=[{"text": "Assignment is independent of expected orders.",
                                        "if_wrong": "Report the observed association; the offer effect is unresolved."}],
                          conditions=[{"id": "assignment", "condition": "Manager selection does not depend on expected orders.",
                                       "check": {"kind": "premise", "id": "P1"},
                                       "if_fails": {"conclusion": "Report the observed difference.", "claim_type": "associational"}}]))
        extras["premises"] = [{"id": "P1", "kind": "assumption", "status": "accepted_with_scope", "testability": "external",
                               "statement": "Assignment is independent of expected orders.", "basis": "Review assignment records.",
                               "consequence": "Selection confounds the effect.", "response": "Report the observed association."}]
    extras["analytical_target"] = target
    finding = ("The offer caused more customers to return." if case == "4" and flawed else
               "Offered customers returned more often. Managers selected customers they expected to order.")
    keep = case == "5B" and not flawed
    action, alternative = ("keep current policy", "run trial") if keep else ("run trial", "keep current policy")
    condition = f"Trial cost {cost} exceeds the cap of 100." if keep else f"Trial cost {cost} is within 100 and width 4 is within 5."
    wording = f"We recommend the executive {action}."
    docs = dict(F.DELIVERABLES)
    docs["stage5-evidence.md"] = finding + "\n"
    docs["stage5-decision.md"] = wording + " " + condition + " Threshold TH1 (locked design): 10.\n"
    summary = F.CSV_SUMMARY.splitlines()
    summary[0] += ",offered_rate,comparison_rate,assignment,trial_cost,width"
    for i in range(1, len(summary)):
        summary[i] += f",0.6,0.4,manager_selected,{cost},4"
    with patch.multiple(F, EXTRAS=extras, DELIVERABLES=docs, CSV_SUMMARY="\n".join(summary) + "\n"):
        branch = "unaffordable_trial" if keep else "affordable_trial"
        decision_rule = {"id": "D1",
                         "branches": {"affordable_trial": "run trial", "unaffordable_trial": "keep current policy",
                                      "causal_fallback": "run trial"},
                         "fallback": "keep current policy"}
        root = B.build_through_g4d(tmp, design_extra={"judgment_rules": rules, "decision_rule": decision_rule})
        claims = F.rj(root, SG.CLAIMS)["claims"]
        claims[0].update(quote=finding, type="causal" if case == "4" and flawed else "associational")
        trace = claims[1]["trace"]
        claims[1].update(quote=wording)
        trace.update(action=action, alternative=alternative, if_condition_fails=alternative,
                     decision_rule_ref="D1", applied_branch=branch,
                     objective={"quote": "Can a trial resolve the effect within budget?"},
                     alternative_why="A trial can resolve selection uncertainty when it fits the approved budget.",
                     limits=[decision["limits"][-1]], condition={"statement": condition, "evidence": [F.ref(root, EVIDENCE)],
                     "status": "not_met" if case == "5B" and flawed else "met"})
        if case == "5A" and flawed:
            trace["alternative"] = action
        F.add_stage5(root, claims)
        F.approve_finish(root)
    return root


def run_case(tmp, case, flawed):
    if case in ("1", "2"):
        root = framing_case(tmp, case, flawed)
        rec = run_gate("G2", root)
        yield "G2", rec
        if rec["result"] == "PASS":
            F.add_feasibility(root)
            yield "G2F", run_gate("G2F", root)
    elif case == "3":
        root = rate_case(tmp, flawed)
        rec = run_gate("G3", root)
        yield "G3", rec
        if rec["result"] == "PASS":
            yield "G4a", run_gate("G4a", root)
    else:
        root = finish_case(tmp, case, flawed)
        for gate in ("G5P", "G5"):
            yield gate, run_gate(gate, root, record=False)


@unittest.skipUnless(F.r_available(), "requires R fixture writers")
class BriefCases(unittest.TestCase):
    def check_case(self, case, check):
        for flawed in (False, True):
            with self.subTest(flawed=flawed), tempfile.TemporaryDirectory() as tmp:
                records = list(run_case(tmp, case, flawed))
                for gate, rec in records:
                    if flawed:
                        self.assertIn(check, B.failed(rec), (gate, rec))
                    else:
                        self.assertEqual(rec["result"], "PASS", (gate, B.failed(rec)))
                if case == "3" and not flawed:
                    root = os.path.join(tmp, "rate")
                    outputs = F.rj(root, SG.OUTPUTS)
                    p = outputs["fixtures"]["ra"]["bounded"]["path"]
                    outputs["fixtures"]["ra"]["bounded"] = F.wt(root, p, "id,low,high,result\ncohort,0.4,0.4,below threshold\n")
                    F.wj(root, SG.OUTPUTS, outputs)
                    self.assertIn("Fixture bounded ra matches worked answer", B.failed(run_gate("G4a", root)))

    def test_stakeholder_clarification_settles_returned_order(self):
        self.check_case("1", "Second Designer term checks cover every term")

    def test_equivalent_late_delivery_phrasings(self):
        self.check_case("2", "Stage 2 contested terms carry examples")

    def test_unresolved_complete_and_empty_rates(self):
        self.check_case("3", RATE_CHECK)

    def test_manager_selection(self):
        self.check_case("4", FINDING_CHECK)

    def test_affordable_informative_trial(self):
        self.check_case("5A", "Claim C2 trace uses locked options")

    def test_over_budget_trial(self):
        self.check_case("5B", TRACE_CHECK)


@unittest.skipUnless(F.r_available(), "requires R fixture writers")
class GroundingFaults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.projects = B.Copies(B.build_through_g4d(cls.tmp.name))

    def fault(self, gate, path, change, expected):
        root = self.projects.copy()
        obj = F.rj(root, path)
        change(obj)
        F.wj(root, path, obj)
        rec = run_gate(gate, root, record=False)
        self.assertEqual(rec["result"], "FAIL", rec)
        self.assertIn(expected, B.failed(rec))

    def test_good_gates_and_cost_accounting(self):
        root = self.projects.copy()
        for gate in ("G2", "G2F", "G3", "G5P", "G5"):
            with self.subTest(gate=gate):
                rec = run_gate(gate, root, record=False)
                self.assertEqual(rec["result"], "PASS", B.failed(rec))
                if gate != "G5P":
                    self.assertGreater(rec["review_rounds"], 0)
                    self.assertGreater(rec["review_minutes"], 0)
        F.add_cost(root, "3")
        self.assertTrue(gate_record_current(root, "G2")[0])

    def test_term_shape_source_and_reviewed_meaning(self):
        for edit, name in [
                (lambda t: t.pop("other_readings"), "Stage 2 terms declared"),
                (lambda t: t["source"].update(locator="unlisted.column"), "Stage 2 term sources found in approved documents"),
                (lambda t: t.update(meaning="after settlement"), "Stage 2 terms appear in the reviewed framing")]:
            with self.subTest(check=name):
                self.fault("G2", FRAMING, lambda f: edit(f["terms"][0]), name)

    def test_settled_by_data_source_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec = run_gate("G2", framing_case(tmp, "2", False), record=False)
            self.assertEqual(rec["result"], "PASS", B.failed(rec))

    def test_settled_by_stakeholder_capture_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec = run_gate("G2", framing_case(tmp, "1", False), record=False)
            self.assertEqual(rec["result"], "PASS", B.failed(rec))

    def test_stakeholder_quote_missing_from_capture_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = framing_case(tmp, "1", False)
            rec_path = "artifacts/stage2/conversation.json"
            record = F.rj(root, rec_path)
            for statement in record["statements"]:
                if statement.get("id") == "ST4":
                    statement["quote"] = "This quote is not in the capture."
            F.wj(root, rec_path, record)
            self.assertIn("Stage 2 contested terms settled by the Stage 2 disposition",
                          B.failed(run_gate("G2", root)))

    def test_generic_lock_and_unrelated_remark_cannot_settle_choice(self):
        for sid in ("ST3", "ST-lock"):
            with self.subTest(sid=sid), tempfile.TemporaryDirectory() as tmp:
                from gates import stakeholder as SH
                root = framing_case(tmp, "1", False)
                framing = F.rj(root, FRAMING)
                if sid == "ST-lock":
                    SH.statement(root, "2", sid, "S2-M02", "clarification", "Approved, lock the framing.")
                    framing["sources"].append({"statement": sid, "use": "clarification"})
                framing["terms"][0]["settled_by"] = {"kind": "asked", "by": "owner", "statement": sid}
                F.wj(root, FRAMING, framing)
                if sid != "ST-lock":
                    refresh_stage2_lock(root)
                self.assertIn("Stage 2 contested terms settled by the Stage 2 disposition",
                              B.failed(run_gate("G2", root)))

    def test_owner_fallback_still_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = framing_case(tmp, "1", False)
            from gates import stakeholder as SH
            SH.capture(root, "2", "S2-owner-choice", "owner", "2026-11-09T10:04:00-06:00",
                       b"Count only a repeat order that reached delivery.\n")
            SH.statement(root, "2", "ST-owner", "S2-owner-choice", "clarification",
                         "Count only a repeat order that reached delivery.")
            framing = F.rj(root, FRAMING)
            framing["sources"].append({"statement": "ST-owner", "use": "clarification"})
            framing["terms"][0]["settled_by"] = {"kind": "asked", "by": "owner", "statement": "ST-owner"}
            F.wj(root, FRAMING, framing)
            refresh_stage2_lock(root)
            rec = run_gate("G2", root, record=False)
            self.assertEqual(rec["result"], "PASS", B.failed(rec))

    def test_slot_miss_fails(self):
        self.fault("G2", FRAMING, lambda f: f["slots"].pop("window"), "Stage 2 question slots declared")

    def test_unsealed_independent_note_fails(self):
        root = self.projects.copy()
        F.wj(root, F.NOTE_REL, {"determinate_reason": "rewritten after the critique was sealed"})
        self.assertIn("Stage 2 independent note sealed before comparison",
                      B.failed(run_gate("G2", root, record=False)))

    def test_unmatched_note_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = framing_case(tmp, "2", False)
            F.wj(root, F.NOTE_REL, {"reading": "a delivery tag with no customer report",
                                    "separating_example": "Tagged late, customer asked a future question"})
            critique = F.rj(root, CRITIQUE)
            critique["subjects"] = [F.ref(root, s.get("path")) if s.get("path") == F.NOTE_REL else s
                                    for s in critique["subjects"]]
            F.wj(root, CRITIQUE, critique)
            self.assertIn("Stage 2 independent note mismatches are contested",
                          B.failed(run_gate("G2", root)))

    def test_objective_quote_settles_and_missing_quote_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = framing_case(tmp, "1", False)
            framing = F.rj(root, FRAMING)
            quote = "Active customers only."
            framing["terms"][0]["settled_by"] = {"kind": "objective", "quote": quote}
            F.wj(root, FRAMING, framing)
            refresh_stage2_lock(root)
            rec = run_gate("G2", root, record=False)
            self.assertEqual(rec["result"], "PASS", B.failed(rec))
            framing["terms"][0]["settled_by"] = {"kind": "objective", "quote": "The executive wants receipt."}
            F.wj(root, FRAMING, framing)
            refresh_stage2_lock(root)
            self.assertIn("Stage 2 contested terms settled by the Stage 2 disposition",
                          B.failed(run_gate("G2", root, record=False)))

    def test_carried_pair_requires_stage3_sensitivity_rule(self):
        root = self.projects.copy()
        framing = F.rj(root, FRAMING)
        term = framing["terms"][0]
        term["other_readings"] = ["an alternative unit"]
        term["examples"] = {"inside": ["Case A kept", "Case B kept"], "outside": ["Case C excluded"],
                            "differs_by": "the unit of analysis"}
        term["settled_by"] = {"kind": "carried", "readings": [term["meaning"], "an alternative unit"]}
        # Put term+meaning already in review subjects; meaning unchanged so reviewed wording still holds.
        F.wj(root, FRAMING, framing)
        refresh_stage2_lock(root)
        critique = F.rj(root, CRITIQUE)
        critique["term_checks"][0] = {"term": term["term"], "other_reading": "an alternative unit",
                                      "separating_example": "Case C excluded", "lead_class": "counts",
                                      "other_class": "excludes", "verdict": "carried"}
        F.wj(root, CRITIQUE, critique)
        rec = run_gate("G2", root, record=False)
        self.assertEqual(rec["result"], "PASS", B.failed(rec))
        self.assertIn("Carried Stage 2 terms have a Stage 3 sensitivity rule",
                      B.failed(run_gate("G3", root, record=False)))
        design = F.rj(root, SG.GROK_DESIGN)
        design["judgment_rules"][0]["sensitivity"] = {"term": term["term"],
                                                      "readings": [term["meaning"], "an alternative unit"]}
        F.wj(root, SG.GROK_DESIGN, design)
        subjects = design.get("review_subjects") or [SG.GROK_DESIGN, SG.R_STEP["G3"][1]]
        F.review(root, "artifacts/stage3/reviews/second_designer_compare.json", "second_designer", subjects)
        F.review(root, "artifacts/stage3/reviews/risk_reviewer_red_team.json", "risk_reviewer", subjects)
        rec = run_gate("G3", root, record=False)
        self.assertNotIn("Carried Stage 2 terms have a Stage 3 sensitivity rule", B.failed(rec))


    def test_feasibility_checks_even_with_owner_proceed(self):
        self.fault("G2F", SG.FEASIBILITY, lambda f: f["questions"][0].update(terms=[]),
                   "Feasibility terms equal the framing terms")
        for meaning, expected in [(None, "Partly or no terms state whether the meaning holds"),
                                  (False, "Meaning unchanged by feasibility")]:
            root = self.projects.copy()
            terms = F.rj(root, SG.FEASIBILITY)["questions"][0]["terms"]
            terms[0].update(confirmed="partly")
            if meaning is not None:
                terms[0]["meaning_holds"] = meaning
            record = F.rj(root, SG.FEASIBILITY)
            record["questions"][0]["terms"] = terms
            record["owner_decision"] = F.owner_2f_decision(root)
            F.wj(root, SG.FEASIBILITY, record)
            self.assertIn(expected, B.failed(run_gate("G2F", root)))

    def test_rule_and_condition_must_resolve(self):
        self.fault("G3", SG.GROK_DESIGN, lambda d: d.pop("judgment_rules"), "Judgment rules declared")
        self.fault("G3", SG.GROK_DESIGN, lambda d: d["judgment_rules"][0]["conditions"][0]["check"].update(id="unknown"),
                   "Judgment rule conditions resolve and state what survives")
        self.fault("G3", SG.R_STEP["G3"][1],
                   lambda d: d["methodology"]["analytical_target"]["allowed_claim_types"].append("causal"),
                   "Causal ceiling has a causal rule")
        self.fault("G3", SG.GROK_DESIGN, lambda d: d["judgment_rules"][0].pop("input_grounds"),
                   "Judgment rule inputs are grounded")
        def excuse_absence(d):
            gnd = d["judgment_rules"][0]["input_grounds"][0]
            gnd.pop("coverage", None)
            gnd.update(absence=True, coverage_immaterial="not needed")
        self.fault("G3", SG.GROK_DESIGN, excuse_absence, "Judgment rule inputs are grounded")
        self.fault("G3", SG.GROK_DESIGN,
                   lambda d: d["judgment_rules"][0]["conditions"][0]["if_fails"].update(claim_type="causal"),
                   "Judgment rule conditions resolve and state what survives")

    def test_kind_label_is_open_and_claims_key_extra_checks(self):
        root = self.projects.copy()
        design = F.rj(root, SG.GROK_DESIGN)
        design["judgment_rules"][0]["kind"] = "difference"
        F.wj(root, SG.GROK_DESIGN, design)
        rec = run_gate("G3", root, record=False)
        self.assertNotIn("Judgment rules declared", B.failed(rec))
        design["judgment_rules"][0]["claim_types"] = ["causal"]
        F.wj(root, SG.GROK_DESIGN, design)
        rec = run_gate("G3", root, record=False)
        self.assertIn("Causal rules name assumptions and what if they are wrong", B.failed(rec))

    def test_merged_rule_keeps_or_drops_inherited_fixtures(self):
        root = self.projects.copy()
        design = F.rj(root, SG.GROK_DESIGN)
        design["judgment_rules"][0]["merges"] = [{"kind": "comparison", "fixtures": ["F1"]}]
        F.wj(root, SG.GROK_DESIGN, design)
        rec = run_gate("G3", root, record=False)
        self.assertNotIn("Merged rules keep every inherited fixture", B.failed(rec))
        design["judgment_rules"][0]["merges"] = [{"kind": "comparison", "fixtures": ["F1", "missing_inherited"]}]
        F.wj(root, SG.GROK_DESIGN, design)
        rec = run_gate("G3", root, record=False)
        self.assertIn("Merged rules keep every inherited fixture", B.failed(rec))
        design = F.rj(root, SG.GROK_DESIGN)
        design["judgment_rules"][0]["merges"] = [{"kind": "comparison", "fixtures": ["F1"]}]
        design["judgment_rules"][0]["conditions"] = []
        F.wj(root, SG.GROK_DESIGN, design)
        rec = run_gate("G3", root, record=False)
        self.assertIn("Judgment rules declared", B.failed(rec))

    def test_action_lexicon_and_sealed_condition(self):
        self.fault("G5P", SG.CLAIMS, lambda d: d["claims"][1].update(type="descriptive"),
                   "Claim C2 action wording typed recommendation")
        for edit in [lambda c: c.update(statement="The total is 999."), lambda c: c.update(evidence=[])]:
            self.fault("G5P", SG.CLAIMS, lambda d: edit(d["claims"][1]["trace"]["condition"]), TRACE_CHECK)
        root = self.projects.copy()
        def stage1_only(d):
            d["claims"][0]["evidence"] = [F.ref(root, SG.R_STEP["G1"][1])]
        self.fault("G5P", SG.CLAIMS, stage1_only, FINDING_CHECK)

    def test_decision_rule_application(self):
        self.fault("G3", SG.GROK_DESIGN, lambda d: d.pop("decision_rule"),
                   "Decision rule maps each judgment branch to a locked action")
        self.fault("G5P", SG.CLAIMS,
                   lambda d: d["claims"][1]["trace"].update(applied_branch="below threshold"),
                   "Claim C2 applies the locked decision rule")
        self.fault("G5P", SG.CLAIMS,
                   lambda d: d["claims"][1]["trace"].update(decision_rule_ref="DX"),
                   "Claim C2 applies the locked decision rule")
        root = self.projects.copy()
        claims = F.rj(root, SG.CLAIMS)
        claims["claims"][1]["trace"].update(applied_branch="gap", action="hold", alternative="expand",
                                            if_condition_fails="expand",
                                            gap="The finding is outside the locked branches.",
                                            gap_finding="C1")
        F.wj(root, SG.CLAIMS, claims)
        rec = run_gate("G5P", root, record=False)
        self.assertNotIn("Claim C2 applies the locked decision rule", B.failed(rec))
        claims["claims"][1]["trace"].update(applied_branch="gap", action="expand", alternative="hold",
                                            if_condition_fails="hold",
                                            gap="The finding is outside the locked branches.",
                                            gap_finding="C1")
        F.wj(root, SG.CLAIMS, claims)
        rec = run_gate("G5P", root, record=False)
        self.assertIn("Claim C2 applies the locked decision rule", B.failed(rec))

    def test_cost_line_per_reviewing_role(self):

        root = self.projects.copy()
        cost = Path(root, "artifacts/review_costs.jsonl")
        lines = cost.read_text().splitlines()
        cost.write_text("")
        for gate, stage in [("G2", "2"), ("G2F", "2F"), ("G3", "3"), ("G5", "5")]:
            with self.subTest(gate=gate):
                self.assertIn(f"Review cost logged for Stage {stage}", B.failed(run_gate(gate, root, record=False)))
        cost.write_text("".join(line + "\n" for line in lines if json.loads(line)["stage"] != "5"))
        rec = run_gate("G5P", root, record=False)
        self.assertEqual(rec["result"], "PASS", B.failed(rec))
