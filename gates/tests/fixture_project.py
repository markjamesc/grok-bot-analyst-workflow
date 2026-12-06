"""Builds a complete synthetic project for the Grok gates on top of an R-referee-valid project.

The R part (stage receipts, operations ledgers, Stage 4 evidence) is built by the R repo's own test helpers
(make_r_project.R), so the ported R checks inside G1/G2/G3/G4d see exactly what the R gate sees in its own tests.
"""
from __future__ import annotations

import hashlib
import json
import os


def _rb(p):
    with open(p, "rb") as fh:
        return fh.read()
import shutil
import sqlite3
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(os.path.dirname(HERE))


def rscript():
    """Path of Rscript found on PATH. Fails clearly if Rscript is not on PATH (there is no fallback location)."""
    path = shutil.which("Rscript")
    if not path:
        raise RuntimeError("Rscript was not found on PATH. Put an R installation's bin directory on PATH "
                           "before running the gates tests.")
    return path


def r_repo():
    """The R workflow repo named by GATES_R_REPO. Fails clearly if it is unset or not an R workflow repo."""
    path = os.environ.get("GATES_R_REPO")
    if not path:
        raise RuntimeError("GATES_R_REPO is not set. Set it to a local checkout of the R workflow repo, "
                           "e.g. GATES_R_REPO=<path to R repo> python3 -m unittest discover -s gates/tests -t .")
    if not os.path.isdir(os.path.join(path, "procedure-gate")):
        raise RuntimeError(f"GATES_R_REPO={path!r} does not look like the R workflow repo "
                           "(no procedure-gate/ directory).")
    return path


def r_available():
    """True when Rscript and the R repo are usable; raises a clear RuntimeError otherwise (never skips silently)."""
    rscript()
    r_repo()
    return True


def sha(path):
    return hashlib.sha256(_rb(path)).hexdigest()


def wj(root, rel, obj):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2)
    return {"path": rel, "sha256": sha(p)}


def wt(root, rel, text):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    return {"path": rel, "sha256": sha(p)}


def ref(root, rel):
    return {"path": rel, "sha256": sha(os.path.join(root, rel))}


def rj(root, rel):
    with open(os.path.join(root, rel), encoding="utf-8") as fh:
        return json.load(fh)


SCHEMA_PATH = "docs/stage2/catalog.md"
SCHEMA_TEXT = ("active customer status: customers.active records the customer's status at the snapshot date.\n"
               "order amount: orders.amount records the charged amount when the order was placed.\n")
SCHEMA_REF = {"path": SCHEMA_PATH, "sha256": hashlib.sha256(SCHEMA_TEXT.encode()).hexdigest()}
TERMS = [{"term": name, "meaning": meaning,
          "source": {"kind": "field", "doc": SCHEMA_REF, "locator": field, "records": meaning,
                     "relation": "defines", "produced_by": producer, "set_when": when},
          "other_readings": []}
         for name, field, meaning, producer, when in [
             ("active customer status", "customers.active", "the customer's status at the snapshot date",
              "the billing system", "at the snapshot date"),
             ("order amount", "orders.amount", "the charged amount when the order was placed",
              "order capture", "when the order was placed")]]


def input_grounds(inputs, term, establishes, check, absence=False, coverage_immaterial=None):
    """Ground each named input for a judgment rule (completeness + coverage)."""
    check = check if isinstance(check, dict) else {"kind": "source_gate", "id": "keys"}
    rows = []
    for name in inputs:
        row = {"input": name, "establishes": establishes, "term": term, "completeness": dict(check)}
        if absence:
            row["absence"] = True
            row["coverage"] = dict(check)
        elif coverage_immaterial:
            row["coverage_immaterial"] = coverage_immaterial
        else:
            row["coverage"] = dict(check)
        rows.append(row)
    return rows


EXTRAS = {
    "stage1_decision.json": {"actions_per_result": [{"result": "above threshold", "action": "expand"},
                                                    {"result": "below threshold", "action": "hold"}],
                             "limits": ["No causal claim", "Snapshot window only"],
                             "agreed_question": "Which active customers have a total order amount above 10 in the window?",
                             "sources": [{"brief_quote": "Active customers only."},
                                         {"statement": "ST1", "use": "fact"},
                                         {"statement": "ST2", "use": "preference"}]},
    "stage2_framing.json": {"population": "Active customers", "metric": "Order amount per customer", "threshold": 10,
                            "window": {"start": "2026-01-01", "end": "2026-03-31"},
                            "question_sentence": "Count each customer whose status is recorded as active at the snapshot date and whose charged order amounts at placement total above 10 in the locked window.",
                            "slots": {"unit": {"term": "active customer status"},
                                      "population": {"term": "active customer status"},
                                      "exposure": {"n/a": "The question lists eligible customers; it does not compare exposure groups."},
                                      "outcome": {"term": "order amount"},
                                      "window": {"n/a": "The window is the locked framing window from 2026-01-01 to 2026-03-31."},
                                      "measure": {"term": "order amount"},
                                      "judgment": {"n/a": "The requested result is a descriptive listing, not a causal claim."}},
                            "terms": TERMS, "review_subjects": ["docs/stage2/FRAMING_RECORD.md", SCHEMA_PATH],
                            "sources": [{"brief_quote": "in the window 2026-01-01 to 2026-03-31"},
                                        {"statement": "ST1", "use": "fact"},
                                        {"statement": "ST3", "use": "clarification"}]},
}

# Synthetic live-Stakeholder conversation (gates/stakeholder.py). Written with the capture tool itself.
BRIEF = ("Synthetic brief. Decide whether to expand to customers whose total order amount is above 10\n"
         "in the window 2026-01-01 to 2026-03-31. Active customers only.\n")
PERSONA = "Persona written from inputs/public/brief.md: head of customer growth; owns the expand decision.\n"
CHAT1 = [("S1-M01", "stakeholder", "2026-11-09T09:00:00-06:00",
          "Hi, I run customer growth. I need to decide whether to expand to customers whose total order amount is above 10."),
         ("S1-M02", "lead", "2026-11-09T09:02:00-06:00", "Should we count only active customers?"),
         ("S1-M03", "stakeholder", "2026-11-09T09:03:00-06:00",
          "Yes, active customers only. For reporting I would prefer a monthly view, but the brief doesn't say."),
         ("S1-M04", "owner", "2026-11-09T09:05:00-06:00", "Confirm Stage 1 as written, lock it.")]
STATEMENTS1 = [("ST1", "S1-M01", "brief_fact", "expand to customers whose total order amount is above 10",
                "expand to customers whose total order amount is above 10"),
               ("ST2", "S1-M03", "preference", "For reporting I would prefer a monthly view", None)]
CHAT2 = [("S2-M01", "stakeholder", "2026-11-09T10:00:00-06:00", "The framing reads clearly: one question, active customers."),
         ("S2-M02", "owner", "2026-11-09T10:05:00-06:00", "Approved, lock the framing.")]
STATEMENTS2 = [("ST3", "S2-M01", "clarification", "one question, active customers", None)]


def add_conversation(root, stage, chat, statements, lock_capture, lock_quote, run_kind="live", label=None):
    from gates import stakeholder as SH
    if stage == "1":
        SH.init(root, "1", "inputs/public/brief.md", "inputs/stakeholder/persona.md", run_kind)
    else:
        SH.init(root, "2", "inputs/public/brief.md", None, run_kind)
    for cid, who, ts, body in chat:
        SH.capture(root, stage, cid, who, ts, body.encode("utf-8"), label)
    for sid, cid, kind, quote, bq in statements:
        SH.statement(root, stage, sid, cid, kind, quote, bq)
    if lock_capture:
        SH.lock(root, stage, lock_capture, lock_quote)


def add_live_stakeholder(root):
    """Stages 1 and 2 as captured group chats: brief, persona, captures, statements and the owner locks."""
    wt(root, "inputs/public/brief.md", BRIEF)
    wt(root, "inputs/stakeholder/persona.md", PERSONA)
    render_receipt_views(root, "1", "2")     # structured-receipt step: views rendered before the owner locks
    add_conversation(root, "1", CHAT1, STATEMENTS1, "S1-M04", "Confirm Stage 1 as written, lock it.")
    add_conversation(root, "2", CHAT2, STATEMENTS2, "S2-M02", "Approved, lock the framing.")


def render_receipt_views(root, *stages):
    """Render the readable views of the stage receipts (gates/receipt.py); a receipt that does not parse is skipped so a
    planted defect still reaches the gate."""
    from gates import receipt as RC
    for st in stages:
        try:
            RC.render_views(root, st)
        except (FileNotFoundError, PermissionError, ValueError, UnicodeDecodeError):
            pass


def owner_capture(root, stage, text, timestamp):
    """An owner capture for a Stage 3/5 approval (gates/approval.py layout), written directly so tests can make several."""
    d = os.path.join(root, f"captures/stage{stage}_owner")
    os.makedirs(d, exist_ok=True)
    n = len([x for x in os.listdir(d) if x.endswith(".txt")]) + 1
    cid = f"A{stage}-{n:02d}"
    body = (f"CAPTURE_ID: {cid}\nSTAGE: {stage}\nSPEAKER: owner\nTIMESTAMP: {timestamp}\n---\n{text}\n").encode("utf-8")
    with open(os.path.join(d, f"{cid}.txt"), "wb") as fh:
        fh.write(body)
    return ref(root, f"captures/stage{stage}_owner/{cid}.txt")


def _now_ts():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _step_done(root, step):
    st = rj(root, "artifacts/procedure/run_state.json")
    return st["completed_steps"][step]["completed_at_utc"]

# Repair round 1 (2026-11-22): c3 totals exactly the threshold of 10 (TH1: expand only above 10), so an implementation that
# uses >= 10 instead of > 10 writes "expand" for c3 and fails G4a against the worked answer and G4b against its peers.
CSV_SUMMARY = "customer_id,total,n_orders,decision\nc1,15.5,2,expand\nc2,7,1,hold\nc3,10,1,hold\n"
CSV_ORDERS = "id,customer_id,amount\n1,c1,10\n2,c1,5.5\n3,c2,7\n4,c3,10\n"


def build_r_project(root, last=4):
    wt(root, SCHEMA_PATH, SCHEMA_TEXT)
    extras = os.path.join(os.path.dirname(root), os.path.basename(root) + "-extras.json")
    with open(extras, "w") as fh:
        json.dump(EXTRAS, fh)
    rs = rscript()
    env = dict(os.environ, PATH=os.path.dirname(rs) + os.pathsep + os.environ.get("PATH", ""))
    p = subprocess.run([rs, os.path.join(HERE, "make_r_project.R"), r_repo(), root, extras, str(last)],
                       capture_output=True, text=True, env=env)
    if p.returncode != 0:
        raise RuntimeError(p.stdout + p.stderr)


def review(root, rel, role, subjects, findings=None):
    return wj(root, rel, {"role": role, "subjects": [ref(root, s) for s in subjects],
                          "findings": findings if findings is not None else [{"id": "A1", "class": "advisory", "status": "open"}]})


def add_cost(root, stage, roles=("second_designer", "risk_reviewer")):
    os.makedirs(os.path.join(root, "artifacts"), exist_ok=True)
    with open(os.path.join(root, "artifacts/review_costs.jsonl"), "a", encoding="utf-8") as stream:
        for role in roles:
            stream.write(json.dumps({"stage": stage, "role": role, "round": 1, "elapsed_minutes": 2}) + "\n")


NOTE_REL = "artifacts/stage2/second_designer_note.json"
DEFAULT_NOTE = {"determinate_reason": "The catalog identifies the attribute and its reference time for each declared term."}


def add_stage2(root, pin_base):
    wt(pin_base, "docs/workflow.md", "pinned workflow text\n")
    wj(root, "artifacts/workflow_pin.json", {"base": pin_base, "commit": "a331d6c", "files": [ref(pin_base, "docs/workflow.md")]})
    wt(root, SCHEMA_PATH, SCHEMA_TEXT)
    framing = rj(root, "artifacts/stage2_framing.json")
    template = EXTRAS["stage2_framing.json"]
    changed = False
    for key in ("question_sentence", "slots"):
        if not framing.get(key):
            framing[key] = template[key]
            changed = True
    for row in framing.get("terms") or []:
        src = row.setdefault("source", {})
        for field, value in (("relation", "defines"),
                             ("produced_by", "the recorded source"),
                             ("set_when", "at the time the source records")):
            if not src.get(field):
                src[field] = value
                changed = True
    if changed:
        wj(root, "artifacts/stage2_framing.json", framing)
    subjects = framing["review_subjects"]
    critique = "artifacts/stage2/reviews/second_designer_critique.json"
    if not os.path.isfile(os.path.join(root, NOTE_REL)):
        wj(root, NOTE_REL, DEFAULT_NOTE)
    review(root, critique, "second_designer", list(subjects) + [NOTE_REL])
    record = rj(root, critique)
    record["term_checks"] = [{"term": row["term"], "verdict": "no_competing_reading",
                              "reason": "The catalog identifies the attribute and its reference time."}
                             for row in framing["terms"]]
    wj(root, critique, record)
    review(root, "artifacts/stage2/reviews/risk_reviewer_framing_check.json", "risk_reviewer", subjects)
    add_cost(root, "2")
    add_live_stakeholder(root)


def add_feasibility(root, feas="yes", extra_q=None):
    q = {"question_id": "question-1", "feasibility": feas, "reason": "All needed tables exist with keys",
         "structure": [{"table": "orders", "column": "id", "type": "integer", "primary_key": True},
                       {"table": "orders", "column": "customer_id", "type": "text"},
                       {"table": "orders", "column": "amount", "type": "real"},
                       {"table": "customers", "column": "id", "type": "text", "primary_key": True}],
         "quality": [{"table": "orders", "column": "amount", "null_rate": 0.0}]}
    framing = "artifacts/stage2_framing.json"
    terms = rj(root, framing)["terms"] if os.path.isfile(os.path.join(root, framing)) else TERMS
    q["terms"] = [{"term": row["term"], "confirmed": "yes"} for row in terms]
    if extra_q:
        q.update(extra_q)
    for term in q["terms"]:
        if term.get("confirmed") in ("partly", "no"):
            term.setdefault("meaning_holds", True)
    add_cost(root, "2F", ("risk_reviewer",))
    wj(root, "artifacts/stage2f_feasibility.json", {"stage": "2F", "questions": [q]})
    review(root, "artifacts/stage2f/reviews/risk_reviewer_feasibility.json", "risk_reviewer", ["artifacts/stage2f_feasibility.json"])


SQL = {
    "completeness": ("extraction_completeness", "SELECT 'orders short' AS problem WHERE (SELECT COUNT(*) FROM orders) <> 4"),
    "keys": ("keys", "SELECT id, COUNT(*) AS n FROM orders GROUP BY id HAVING COUNT(*) > 1"),
    "joins": ("joins", "SELECT o.id FROM orders o LEFT JOIN customers c ON o.customer_id = c.id WHERE c.id IS NULL"),
    "counts": ("counts", "SELECT 'customers' AS t WHERE (SELECT COUNT(*) FROM customers) <> 3"),
}


def make_snapshot(path, dup_order=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        os.remove(path)
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE orders(id INTEGER, customer_id TEXT, amount REAL)")
    con.execute("CREATE TABLE customers(id TEXT)")
    rows = [(1, "c1", 10), (2, "c1", 5.5), (3, "c2", 7), (4, "c3", 10)] + ([(3, "c2", 7)] if dup_order else [])
    con.executemany("INSERT INTO orders VALUES (?,?,?)", rows)
    con.executemany("INSERT INTO customers VALUES (?)", [("c1",), ("c2",), ("c3",)])
    con.commit()
    con.close()


SNAPSHOT_ID = "snap-A"


def add_stage3(root, sql_overrides=None, design_extra=None):
    """design_extra: fields merged into the Grok design before the reviews are written (rc2 M5: a design with owner
    holds declared before the lock, so no locked file is edited afterwards)."""
    make_snapshot(os.path.join(root, "data/snapshot.sqlite"))
    gates = []
    for name, (kind, q) in SQL.items():
        q = (sql_overrides or {}).get(name, q)
        gates.append({"id": name, "check": kind, "sql": wt(root, f"sql/g3s/{name}.sql", q + "\n")})
    wj(root, "artifacts/stage3/source_gates/manifest.json",
       {"database": {"engine": "sqlite", "snapshot": dict(ref(root, "data/snapshot.sqlite"), id=SNAPSHOT_ID)}, "gates": gates})
    wt(root, "data/orders.csv", CSV_ORDERS)
    wt(root, "fixtures/F1_input.csv", CSV_ORDERS)
    wt(root, "fixtures/F1_expected.csv", CSV_SUMMARY)
    design = {"fixtures": [{"id": "F1", "input": ref(root, "fixtures/F1_input.csv"), "worked_answer": ref(root, "fixtures/F1_expected.csv"),
                            "keys": ["customer_id"]}],
              "reconciliation": {"outputs": [{"name": "summary", "keys": ["customer_id"]}]},
              "early_checks": {"keys": [{"id": "orders_pk", "table": ref(root, "data/orders.csv"), "columns": ["id"]}],
                               "counts": [{"id": "orders_n", "table": ref(root, "data/orders.csv"), "expected_rows": 4}]},
              "decision_thresholds": [{"id": "TH1", "value": 10, "statement": "expand when a customer's total is above 10"}],
              "decision_flip_fixtures": [
                  {"kind": "threshold_boundary", "fixture": "F1", "flips": "c3 totals exactly 10, which is not above TH1, so c3 holds; >= 10 would expand c3"},
                  {"kind": "pooling", "fixture": "F1", "flips": "pooling both customers puts the total above 10 for everyone"},
                  {"kind": "missing_values", "not_applicable": "amount has no missing values in the frozen schema (G2F quality)"},
                  {"kind": "duplicate_join", "fixture": "F1", "flips": "a duplicated customer row would double c2's total to 14"}],
              "design_choices": [
                  {"id": "DC1", "choice": "count active customers only", "basis": {"kind": "framing", "quote": "Active customers"},
                   "interpretation_sensitive": False},
                  {"id": "DC2", "choice": "sum order amount per customer and expand only strictly above the threshold",
                   "basis": {"kind": "framing", "quote": "Order amount per customer"}, "interpretation_sensitive": True, "fixture": "F1",
                   "fixture_row": {"customer_id": "c3"}, "action_column": "decision",
                   "interpretations": [{"reading": "strictly above TH1 (c3 totals exactly 10)", "action": "hold", "chosen": True,
                                        "rule": {"column": "total", "op": ">", "value": 10, "then": "expand", "else": "hold"}},
                                       {"reading": "at or above TH1", "action": "expand",
                                        "rule": {"column": "total", "op": ">=", "value": 10, "then": "expand", "else": "hold"}}]}],
              "review_subjects": ["artifacts/stage3_grok_design.json", "artifacts/stage3_locked_design.json"]}
    design["judgment_rules"] = [{"id": "J1", "kind": "comparison", "claim_types": ["descriptive"],
                                 "rule": "Compare each customer total with the threshold.",
                                 "inputs": ["orders.amount", "orders.customer_id"], "fixtures": ["F1"],
                                 "input_grounds": input_grounds(
                                     ["orders.amount", "orders.customer_id"], "order amount",
                                     "The charged amount attributed to a customer, counted once per order.",
                                     {"kind": "source_gate", "id": "keys"}),
                                 "conditions": [{"id": "unique_orders", "condition": "Each order is counted once.",
                                                 "check": {"kind": "source_gate", "id": "keys"},
                                                 "if_fails": {"conclusion": "Withhold the customer total."}}]}]
    design.setdefault("decision_rule", {"id": "D1", "branches": {"above threshold": "expand", "below threshold": "hold"}, "fallback": "hold"})
    add_cost(root, "3")
    design.update(design_extra or {})
    wj(root, "artifacts/stage3_grok_design.json", design)
    add_check_contract(root, gates)
    subj = design["review_subjects"]
    review(root, "artifacts/stage3/reviews/second_designer_compare.json", "second_designer", subj)
    review(root, "artifacts/stage3/reviews/risk_reviewer_red_team.json", "risk_reviewer", subj)
    review(root, "artifacts/stage3/reviews/risk_reviewer_source_gates.json", "risk_reviewer",
           ["artifacts/stage3/source_gates/manifest.json"] + [g["sql"]["path"] for g in gates])


def owner_2f_decision(root, decision="proceed", words="Proceed with the partly confirmed term and state the limit.",
                      ts="2026-11-09T11:00:00-06:00", cid="D2F-01", quote=None):
    """rc2 B1: an escalated Stage 2F owner decision captured in the owner's own words (gates.approval capture --stage 2F);
    returns the owner_decision record that cites the capture. Synthetic words only."""
    from gates import approval as AP
    cap = AP.capture(root, "2F", cid, ts, words.encode("utf-8"))
    return {"decision": decision, "approval_text": quote or words, "approval_timestamp": ts, "capture": cap}


SQL_COLUMNS = {"completeness": ["problem"], "keys": ["id", "n"], "joins": ["id"], "counts": ["t"]}
STOP_SQL = "SELECT id, amount FROM orders WHERE amount < 0"


CUSTOMERS_OK = "id\nc1\nc2\nc3\n"
# rc3 M6: synthetic fixture tables for running each SQL producer in memory: (tables, expected) per run; one run where the
# query returns rows and one where it returns none.
FIXTURE_TABLES = {
    "fixtures/sql/orders_ok.csv": CSV_ORDERS,
    "fixtures/sql/orders_dup.csv": CSV_ORDERS + "3,c2,7\n",
    "fixtures/sql/orders_orphan.csv": CSV_ORDERS + "5,c9,1\n",
    "fixtures/sql/orders_negative.csv": "id,customer_id,amount\n1,c1,10\n2,c1,5.5\n3,c2,7\n4,c3,-1\n",
    "fixtures/sql/customers_ok.csv": CUSTOMERS_OK,
    "fixtures/sql/customers_short.csv": "id\nc1\nc2\n",
}
# rc8 (review recheck v07, SQL): every fixture column is text unless the run declares it numeric ("table.column")
SQL_NUMERIC = {"STOP_negative_amount": ["orders.amount"]}
# rc13 (review recheck v12, SQL): explicit types, no inference: every column of every fixture table is declared, and every
# output column is declared text (compared exactly) or numeric (compared by value)
SQL_TYPES = {"numeric_columns": ["orders.amount"], "text_columns": ["orders.id", "orders.customer_id", "customers.id"]}
SQL_OUTPUT_TYPES = {"completeness": ([], ["problem"]), "keys": (["n"], ["id"]), "joins": ([], ["id"]), "counts": ([], ["t"]),
                    "STOP_negative_amount": (["amount"], ["id"])}


def output_types(pid):
    """rc13: {numeric_output_columns, text_output_columns} of a synthetic SQL check."""
    n, t = SQL_OUTPUT_TYPES.get(pid, ([], SQL_COLUMNS.get(pid, ["violations"])))
    return {"numeric_output_columns": list(n), "text_output_columns": list(t)}
SQL_RUNS = {   # producer id -> [(orders, customers, expected csv)]
    "completeness": [("orders_ok", "customers_ok", "problem\n"), ("orders_dup", "customers_ok", "problem\norders short\n")],
    "keys": [("orders_ok", "customers_ok", "id,n\n"), ("orders_dup", "customers_ok", "id,n\n3,2\n")],
    "joins": [("orders_ok", "customers_ok", "id\n"), ("orders_orphan", "customers_ok", "id\n5\n")],
    "counts": [("orders_ok", "customers_ok", "t\n"), ("orders_ok", "customers_short", "t\ncustomers\n")],
    "STOP_negative_amount": [("orders_ok", "customers_ok", "id,amount\n"), ("orders_negative", "customers_ok", "id,amount\n4,-1\n")],
}


def fixture_runs(root, pid):
    """rc3 M6: fixture_runs for one SQL producer (writes the synthetic fixture tables and expected results)."""
    for rel, body in FIXTURE_TABLES.items():
        if not os.path.exists(os.path.join(root, rel)):
            wt(root, rel, body)
    out = []
    for i, (o, c, exp) in enumerate(SQL_RUNS[pid]):
        e = wt(root, f"fixtures/sql/expected_{pid}_{i + 1}.csv", exp)
        out.append({"tables": {"orders": ref(root, f"fixtures/sql/{o}.csv"), "customers": ref(root, f"fixtures/sql/{c}.csv")},
                    "expected": e, **{k: list(v) for k, v in SQL_TYPES.items()}})
    return out


def add_check_contract(root, gates, extra=None, negatives=None):
    """Synthetic check contract (FIX_PLAN_v01 item 4): every rule names its producer, columns, consumer, stage, scope.
    rc2 M6: the declared columns are the ones each producer really returns; the stop has a machine condition; every
    negative is a fixture that holds the case or a verifiable not_applicable."""
    checks = [{"id": f"C_{g['id']}", "rule": f"{g['check']} check on the frozen snapshot", "producer": {"path": g["sql"]["path"]},
               "columns": SQL_COLUMNS.get(g["id"], ["violations"]), "consumer": "G3S", "stage": "3", "scope": "snapshot",
               "failing_example": "one violating row makes the gate FAIL", "kind": "check", **output_types(g["id"]),
               **({"fixture_runs": fixture_runs(root, g["id"])} if g["id"] in SQL_RUNS else {})} for g in gates]
    stop = wt(root, "sql/stops/negative_amount.sql", STOP_SQL + "\n")
    checks.append({"id": "STOP_negative_amount", "rule": "stop when any amount is negative", "producer": {"path": stop["path"]},
                   "columns": ["id", "amount"], "consumer": "Stage 4 implementation", "stage": "4", "scope": "snapshot",
                   "failing_example": "an order with amount -1 stops the run", "kind": "stop",
                   "when": {"column": "amount", "op": "<", "value": 0}, "hits_fixtures": [], **output_types("STOP_negative_amount"),
                   "fixture_runs": fixture_runs(root, "STOP_negative_amount")})
    checks += list(extra or [])
    na = {"reason": "the synthetic schema has no name or free-text column", "absent_columns": ["customer_name"]}
    negatives = negatives if negatives is not None else [
        {"category": "null_empty_spaces_names", "not_applicable": na},
        {"category": "case_edge_space_near_miss", "not_applicable": na},
        {"category": "lost_or_duplicated_rows", "fixture": "F1"},
        {"category": "class_counts", "fixture": "F1"},
        {"category": "stop_rule_scope", "fixture": "F1"}]
    return wj(root, "artifacts/stage3/check_contract.json", {"checks": checks, "negatives": negatives})


def before_gate(root, gate_id):
    """The workflow step a good-path run takes right before a gate (FIX_PLAN_v01 item 1): the Stage 3 lock step runs
    after G3S and G3K have PASSed, because the lock precheck and the receipt check now run the full readiness checks.
    FIX_PLAN_v01 item 5 (lock split): that step is the Gate Runner's technical lock; no owner approval is written."""
    if gate_id == "G3":
        lock_design(root)
    if gate_id in ("G5P", "G5", "G6"):
        lock_stage4(root)


def _technical_lock(root, stage):
    """Lock the stage technically (gates.techlock); a current receipt is superseded first. Returns the receipt or None
    when the tool refuses (a test of a broken project then sees the gate FAIL on the lock too)."""
    from gates import techlock as TL
    from gates import handoff as H
    if os.path.exists(os.path.join(root, TL.RECEIPT[stage])):
        if all(ok for _, ok, _ in TL.validate(root, stage)):
            return rj(root, TL.RECEIPT[stage])
        TL.supersede(root, stage, "re-lock after a change (test fixture)")
    ensure_g0(root)      # rc2 review B2: the lock needs each gate's close, and a close needs a current G0 PASS
    led = H.ledger_path(root)
    try:
        return TL.lock(root, stage, expect=H.ledger_prefix(led))
    except TL.Refused:
        return None


STAGE3_PACKET = "CASE-3-01"


def bound_packet(root, pid, stage="3", inputs=("artifacts/stage2_framing.json",),
                 expected="work/risk_reviewer/CASE-3-01_review.json", sid=None, nonce=None, role="Risk Reviewer"):
    """(packet text, reply text) bound by SEND_ID and END_REPLY (FIX_PLAN_v01 item 3), synthetic."""
    from gates import reply_binding as RB
    sid = sid or f"{pid}-S000001"
    nonce = nonce or "0123456789abcdef0123456789abcdef"
    body = packet_text(root, pid, role=role, stage=stage, inputs=list(inputs), expected=expected, extra=f"SEND_ID: {sid}\n")
    body = body.replace(f"REPLY ENDS WITH: ANSWERED {pid} + list of produced files\n", RB.contract_line(pid, sid, nonce) + "\n")
    return body, reply_text(pid, (expected,)) + f"END_REPLY {sid} {nonce}\n"


ROLE_NAMES = {"risk_reviewer": "Risk Reviewer", "second_designer": "Second Designer", "lead_designer": "Lead Designer",
              "sql_analyst": "SQL Analyst"}


def recheck_record(root, batch, reviewer, ruling, checked, pid=None, verdict="PASS", packet=True):
    """rc2 M7: a recheck RESULT record for a repair batch, produced by an answered, bound packet of that reviewer
    (packet=False writes the record alone, e.g. to test that an unauthenticated record is refused)."""
    import hashlib
    rel = f"artifacts/stage3/repairs/rechecks/{batch}_{reviewer}.json"
    wj(root, rel, {"batch": batch, "reviewer": reviewer, "ruling": ruling, "verdict": verdict,
                   "checked": [ref(root, p) for p in checked]})
    if packet:
        pid = pid or f"RC-{batch}-{reviewer}".replace("_", "-")
        nonce = hashlib.sha256(pid.encode()).hexdigest()[:32]
        body, rep = bound_packet(root, pid, expected=rel, nonce=nonce, role=ROLE_NAMES[reviewer])
        rep = rep.replace(f"- {rel}\n", f"- {rel} sha256:{ref(root, rel)['sha256']}\n", 1)   # rc3 M7: bound by hash
        idx = rj(root, "artifacts/packets/index.json") if os.path.exists(os.path.join(root, "artifacts/packets/index.json")) \
            else {"packets": [], "forbidden_path_prefixes": ["keys/"]}
        pr = wt(root, f"packets/grok/{pid}.md", body)
        idx["packets"].append({"id": pid, "path": pr["path"], "status": "answered", "sha256": pr["sha256"],
                               "reply": wt(root, f"replies/grok/{pid}_reply.md", rep)})
        wj(root, "artifacts/packets/index.json", idx)
    return ref(root, rel)


def ensure_g0(root):
    """The Gate Runner's G0 run before a close: a project with no packets gets one answered, bound Stage 3 review packet."""
    from gates.run import run_gate
    if not os.path.exists(os.path.join(root, "artifacts/packets/index.json")):
        wj(root, "work/risk_reviewer/CASE-3-01_review.json", {"role": "risk_reviewer", "findings": []})
        body, rep = bound_packet(root, STAGE3_PACKET)
        add_packets(root, [(STAGE3_PACKET, body, "answered", rep)])
    return run_gate("G0", root)


def lock_design(root):
    """The Stage 3 lock step: receipt views, the lock precheck, then the technical lock."""
    from gates import assembly as AS
    from gates import lockprecheck as LP
    render_receipt_views(root, "3")
    try:
        AS.package(root, "3")        # rc2 M7: the generated stage package manifest (views through receipt.render)
    except (FileNotFoundError, PermissionError, ValueError, UnicodeDecodeError):
        pass
    LP.record(root, LP.run(root))
    return _technical_lock(root, "3")


def lock_stage4(root):
    return _technical_lock(root, "4")


def approve_design(root, text="Approved: design hash as listed", timestamp=None):
    """Owner design approval in the hardened form (gates/approval.py): the owner's captured words, a seconds-precision
    time after the framing step, and the structured-receipt precheck recorded."""
    from gates import lockprecheck as LP
    from gates import receipt as RC
    render_receipt_views(root, "3")
    LP.record(root, LP.run(root))   # change 9: the lock precheck runs before any Stage 3 card or approval
    ts = timestamp or _now_ts()
    wj(root, "artifacts/stage3_owner_approval.json", {"design_sha256": sha(os.path.join(root, "artifacts/stage3_locked_design.json")),
                                                     "grok_design_sha256": sha(os.path.join(root, "artifacts/stage3_grok_design.json")),
                                                     "approval_text": text, "approval_timestamp": ts,
                                                     "capture": owner_capture(root, "3", text, ts),
                                                     "receipt_precheck": RC.precheck_record(root, "3"),
                                                     "lockprecheck": LP.history_ref(root)})
    _technical_lock(root, "3")   # item 5: the Stage 3 lock is technical; an approval present is validated as well


def add_stage4_outputs(root, overrides=None):
    # The Stage 4 builders ran on the same frozen snapshot that G3S checked (known fix 2).
    o = {"outputs": {}, "fixtures": {}, "snapshot": dict(ref(root, "data/snapshot.sqlite"), id=SNAPSHOT_ID)}
    for impl in ("ra", "rb", "sql"):
        body = (overrides or {}).get(impl, CSV_SUMMARY)
        o["outputs"][impl] = {"summary": wt(root, f"outputs/{impl}/summary.csv", body)}
        fbody = (overrides or {}).get(f"{impl}_F1", CSV_SUMMARY)
        o["fixtures"][impl] = {"F1": wt(root, f"outputs/{impl}/fixtures/F1.csv", fbody)}
    wj(root, "artifacts/stage4/outputs.json", o)


def add_g4c_review(root, findings=None, decision_fit=None):
    o = rj(root, "artifacts/stage4/outputs.json")
    files = ["artifacts/gates/G4b.json"] + [r["path"] for impl in ("ra", "rb", "sql") for r in o["outputs"][impl].values()]
    rv = review(root, "artifacts/stage4/reviews/risk_reviewer_g4c.json", "risk_reviewer", files, findings)
    d = rj(root, "artifacts/stage4/reviews/risk_reviewer_g4c.json")
    d["decision_fit"] = dict({"rule_ids": ["TH1"], "same_rule": True, "holds_exposed": [], "triggered_rows": 0}, **(decision_fit or {}))
    return wj(root, "artifacts/stage4/reviews/risk_reviewer_g4c.json", d)


def add_assembly(root):
    split = {"name": "W", "items_key": "case_expected", "expected_ids": ["c1", "c2", "c3"], "item_required_fields": ["fixture_id", "tables"],
             "header": {"part": 1, "key": "header", "required_fields": ["covered_tables"]},
             "coverage": {"header_field": "covered_tables", "item_field": "tables"},
             "parts": [{"part": 1, "reply": "transcripts/W1_reply.md", "end_marker": "ANSWERED W-1", "item_ids": ["c1", "c2"]},
                       {"part": 2, "reply": "transcripts/W2_reply.md", "end_marker": "ANSWERED W-2", "item_ids": ["c3"]}],
             "output": "docs/W_whole.json", "log": "evidence/W_transform_log.json", "part_dir": "artifacts/parts/W"}
    wj(root, "operator/W_split.json", split)
    p1 = {"part": 1, "header": {"covered_tables": ["t1"]}, "case_expected": {
        "c1": {"fixture_id": "F1", "tables": {"t1": [1]}}, "c2": {"fixture_id": "F1", "tables": {"t1": [2]}}}}
    p2 = {"part": 2, "case_expected": {"c3": {"fixture_id": "F2", "tables": {"t1": [3]}}}}
    wt(root, "transcripts/W1_reply.md", "Here is part 1.\n```json\n" + json.dumps(p1, indent=1) + "\n```\nANSWERED W-1\n")
    wt(root, "transcripts/W2_reply.md", "Part 2:\n```\n" + json.dumps(p2, indent=1) + "\n```\nANSWERED W-2\n")
    wj(root, "artifacts/assembly/index.json", {"assemblies": [{"split": "operator/W_split.json"}]})
    return "operator/W_split.json"


# ------------------------------------------------------------------------------------------------ Stage 5, packets, G6
DELIVERABLES = {"stage5-evidence.md": "Customer c1 spent 15.5 over 2 orders.\n",
                "stage5-decision.md": "Decision: expand for c1, whose total is above the threshold of 10. Threshold TH1 (locked design): 10.\n",
                "monitoring-plan.md": "Monitor c1 and c2 each month.\n"}


def build_r_certified_project(root):
    """An R-certified project: the R Procedure Gate CLI ran start..finish and finalize (make_r_certified_project.R)."""
    wt(root, SCHEMA_PATH, SCHEMA_TEXT)
    extras = os.path.join(os.path.dirname(root), os.path.basename(root) + "-extras.json")
    with open(extras, "w") as fh:
        json.dump(dict(EXTRAS, deliverables={k: v.rstrip("\n") for k, v in DELIVERABLES.items()}), fh)
    rs = rscript()
    env = dict(os.environ, PATH=os.path.dirname(rs) + os.pathsep + os.environ.get("PATH", ""))
    p = subprocess.run([rs, os.path.join(HERE, "make_r_certified_project.R"), r_repo(), root, extras],
                       capture_output=True, text=True, env=env)
    if p.returncode != 0:
        raise RuntimeError(p.stdout + p.stderr)


def r_finalize(root):
    """Run the R Procedure Gate `finalize` again (after G5, as the documented finish order requires). Returns the exit code."""
    rs = rscript()
    env = dict(os.environ, PATH=os.path.dirname(rs) + os.pathsep + os.environ.get("PATH", ""))
    p = subprocess.run([rs, os.path.join(r_repo(), "procedure-gate", "procedure_gate.R"), "finalize", root],
                       capture_output=True, text=True, env=env)
    return p.returncode


def claims_ledger(root, claims=None):
    dl = [ref(root, d) for d in DELIVERABLES]
    s4 = "outputs/ra/summary.csv"
    claims = claims if claims is not None else [
        {"id": "C1", "type": "descriptive", "deliverable": "stage5-evidence.md", "quote": "Customer c1 spent 15.5 over 2 orders.",
         "rule": "J1", "evidence": [ref(root, s4)]},
        {"id": "C2", "type": "recommendation",
         "trace": {"findings": ["C1"], "objective": {"quote": "total order amount above 10"},
                   "action": "expand", "alternative": "hold", "alternative_why": "Holding would exclude a qualifying customer.",
                   "decision_rule_ref": "D1", "applied_branch": "above threshold",
                   "condition": {"statement": "The customer total is 15.5.", "status": "met", "evidence": [ref(root, s4)]},
                   "if_condition_fails": "hold", "limits": ["Snapshot window only"]}, "deliverable": "stage5-decision.md",
         "quote": "Decision: expand for c1, whose total is above the threshold of 10.",
         "evidence": [ref(root, s4), ref(root, "artifacts/stage2_framing.json")]},
        {"id": "C3", "type": "descriptive", "deliverable": "monitoring-plan.md", "quote": "Monitor c1 and c2 each month.",
         "evidence": [ref(root, "artifacts/gates/G4b.json")]}]
    return wj(root, "artifacts/stage5_claims.json", {"deliverables": dl, "claims": claims})


def add_stage5(root, claims=None):
    lock_stage4(root)            # item 5: Stage 5 starts after the Stage 4 technical lock
    add_cost(root, "5")
    claims_ledger(root, claims)
    subj = ["artifacts/stage5_claims.json"] + list(DELIVERABLES)
    # Role-prefixed finding ids (case02 change A9): the two Stage 5 reviews never share a finding id.
    review(root, "artifacts/stage5/reviews/second_designer_inference.json", "second_designer", subj,
           [{"id": "SD5-01", "class": "advisory", "status": "open"}])
    review(root, "artifacts/stage5/reviews/risk_reviewer_numbers.json", "risk_reviewer", subj,
           [{"id": "RR5-01", "class": "advisory", "status": "open"}])


def approve_finish(root, text="Approved: finish package as listed", timestamp=None):
    """Owner finish approval in the hardened form. The R project here completed every step at build time, so the
    approval is stamped at the R finish completion (allowed: not after it) and is later than the execution step."""
    from gates import receipt as RC
    ts = timestamp or _step_done(root, "finish")
    render_receipt_views(root, "5")
    return wj(root, "artifacts/stage5_owner_approval.json", {
        "claims_sha256": sha(os.path.join(root, "artifacts/stage5_claims.json")),
        "deliverables": [ref(root, d) for d in DELIVERABLES], "approval_text": text, "approval_timestamp": ts,
        "capture": owner_capture(root, "5", text, ts), "receipt_precheck": RC.precheck_record(root, "5")})


def packet_text(root, pid, role="Risk Reviewer", stage="4", inputs=None, extra="", expected="artifacts/stage4/reviews/risk_reviewer_g4c.json",
                not_allowed="answer key; peer paths before freeze"):
    inputs = inputs if inputs is not None else ["outputs/ra/summary.csv", "artifacts/gates/G4b.json"]
    lines = []
    for x in inputs:
        if isinstance(x, tuple):
            lines.append(x[1])
            continue
        full = os.path.join(root, x)
        lines.append(f"  - {x} sha256={sha(full)} bytes={os.path.getsize(full)}")
    return (f"PACKET_ID: {pid}\nROLE: {role}\nSTAGE: {stage}\n{extra}"
            f"TASK: Review the reconciled evidence and report findings as must fix or advisory.\n"
            f"INPUTS:\n" + "\n".join(lines) + "\n"
            f"ALLOWED TO SEE: the listed inputs\nNOT ALLOWED TO SEE: {not_allowed}\nRULES: review coverage needs whole current files\n"
            f"EXPECTED OUTPUT:\n  - {expected}\n"
            f"REPLY ENDS WITH: ANSWERED {pid} + list of produced files\n")


def reply_text(pid, produced=("artifacts/stage4/reviews/risk_reviewer_g4c.json",), last=None):
    body = "Findings recorded in the review file.\n\nPRODUCED FILES:\n" + "".join(f"- {p}\n" for p in produced) + "\n"
    return body + (last if last is not None else f"ANSWERED {pid}") + "\n"


def bind_texts(pid, body, rep):
    """rc2 m11: every packet governed by this release is bound. A synthetic packet without SEND_ID gets this send's id and
    nonce (as the runner's renderer adds them) and its reply gets the END_REPLY line, unless it already has one."""
    import hashlib
    from gates import reply_binding as RB
    if "SEND_ID:" in body:
        return body, rep
    sid, nonce = f"{pid}-S000001", hashlib.sha256(pid.encode()).hexdigest()[:32]
    out = []
    for line in body.splitlines(keepends=True):
        if line.startswith("REPLY ENDS WITH:"):
            out.append(RB.contract_line(pid, sid, nonce) + "\n")
            continue
        out.append(line)
        if line.startswith("PACKET_ID:"):
            out.append(f"SEND_ID: {sid}\n")
    if rep is not None and "END_REPLY" not in rep:
        rep = rep.rstrip("\n") + "\n" + f"END_REPLY {sid} {nonce}\n"
    return "".join(out), rep


def pre_fix_pin(root, pids, after=()):
    """rc3 NEW-2: ledger lines naming each pre-fix packet id (as the historical send log did), then the Gate Runner's
    END_REPLY fix pin. Ids in `after` are named only after the pin (they cannot be pre-fix history)."""
    from gates import handoff as H
    led = H.ledger_path(root)
    for pid in pids:
        H.append_ledger(led, {"event": "packet sent (historical log)", "packet": pid})
    out = H.pin_fix(root, "deadbee", H.ledger_prefix(led), ledger=led)
    for pid in after:
        H.append_ledger(led, {"event": "packet sent", "packet": pid})
    return out


def add_packets(root, packets=None):
    """One answered Stage 4 packet (G4c review) by default. packets: list of (id, packet text, status, reply text|None
    [, {"pre_fix_history": True}]). rc2 m11: packets are bound (bind_texts) unless the row is marked pre-fix history."""
    packets = packets if packets is not None else [("CASE-4-01", packet_text(root, "CASE-4-01"), "answered", reply_text("CASE-4-01"))]
    rows = []
    for item in packets:
        pid, body, status, rep = item[:4]
        opt = item[4] if len(item) > 4 else {}
        if not opt.get("pre_fix_history"):
            body, rep = bind_texts(pid, body, rep)
        pr = wt(root, f"packets/grok/{pid}.md", body)
        row = {"id": pid, "path": pr["path"], "status": status, "sha256": pr["sha256"]}
        if opt.get("pre_fix_history"):
            row["pre_fix_history"] = True
        if rep is not None:
            row["reply"] = wt(root, f"replies/grok/{pid}_reply.md", rep)
        rows.append(row)
    return wj(root, "artifacts/packets/index.json", {"packets": rows, "forbidden_strings": ["do-not-ship-marker"],
                                                     "forbidden_path_prefixes": ["keys/"]})


def traced_sha(root, prod, tables, helpers=None, helper_roots=None, reads=None):
    """rc11 (review recheck v10, M6): the producer_sha256 a traced run records: run the producer under file tracing on
    {table name: fixture ref or path} and hash its static files plus the project files it read."""
    from gates import check_contract as CC
    paths = {k: (v["path"] if isinstance(v, dict) else v) for k, v in tables.items()}
    tr = CC.traced_closure(root, prod, paths, helpers, helper_roots, reads)
    return tr["sha"]


def traced(root, prod, tables, helpers=None, helper_roots=None, reads=None):
    """rc11: the full traced_closure result for {table name: fixture ref or path}."""
    from gates import check_contract as CC
    paths = {k: (v["path"] if isinstance(v, dict) else v) for k, v in tables.items()}
    return CC.traced_closure(root, prod, paths, helpers, helper_roots, reads)


# rc13 (review recheck v12, SQL/M6): explicit types, no inference. The rc4-rc12 tests left some columns undeclared and
# relied on the defaults of those builds (an undeclared fixture column was text; an undeclared output column was compared
# by value). These helpers write those declarations out explicitly in the test's contract before calling the gate, so
# each older test keeps checking what it was written for; the gate itself refuses any missing declaration.
def declare_rest_text(tables, num=(), text=()):
    """(numeric_columns, text_columns) with every fixture column not already declared added to text_columns."""
    from gates import sql_preflight as SP
    cover = set()
    for d in num or ():
        hit = SP._resolve(tables, *d.split(".")) if isinstance(d, str) and d.count(".") == 1 else None
        if hit:
            cover.add(hit)
    for d in text or ():
        cover |= set(SP._text_targets(tables, d)) if isinstance(d, str) else set()
    rest = [f"{t}.{c}" for t, (h, _r) in tables.items() for c in h if (t, c) not in cover]
    return list(num or ()), list(text or ()) + rest


def run_typed(sql, tables, num_decl=(), text_columns=()):
    """sql_preflight.run_on_fixture with the rc4-rc12 implicit text declarations written out (declare_rest_text)."""
    from gates import sql_preflight as SP
    n, t = declare_rest_text(tables, num_decl, text_columns)
    return SP.run_on_fixture(sql, tables, n, t)


def typed(root, x):
    """A copy of check x with the rc4-rc12 implicit declarations written out: in every fixture run, each input column not
    declared is declared text; each output column not in text_output_columns is declared in numeric_output_columns."""
    import copy
    from gates import check_contract as CC
    x = copy.deepcopy(x)
    if not isinstance(x, dict):
        return x
    header = None
    for key in ("fixture_runs", "fixture_outputs"):
        for run in x.get(key) or []:
            if not isinstance(run, dict) or not isinstance(run.get("tables"), dict):
                continue
            loaded = {}
            for name, ref in run["tables"].items():
                tb, prob = CC._fixture_table(root, ref)
                if tb is not None and not prob:
                    loaded[name] = tb
            chk_n = x.get("numeric_columns") if isinstance(x.get("numeric_columns"), list) else []
            chk_t = x.get("text_columns") if isinstance(x.get("text_columns"), list) else []
            run_n = run.get("numeric_columns") if isinstance(run.get("numeric_columns"), list) else []
            run_t = run.get("text_columns") if isinstance(run.get("text_columns"), list) else []
            if isinstance(run.get("numeric_columns", []), list) and isinstance(run.get("text_columns", []), list):
                _n, t = declare_rest_text(loaded, chk_n + run_n, chk_t + run_t)
                extra = t[len(chk_t + run_t):]
                if extra:
                    run["text_columns"] = run_t + extra
            for k in ("expected", "output"):
                tb, prob = CC._fixture_table(root, run.get(k)) if isinstance(run.get(k), dict) else (None, "x")
                if tb is not None and not prob and header is None:
                    header = tb[0]
    tout = x.get("text_output_columns", [])
    if header is not None and isinstance(tout, list) and "numeric_output_columns" not in x:
        x["numeric_output_columns"] = [c for c in header if c not in tout]
    return x
