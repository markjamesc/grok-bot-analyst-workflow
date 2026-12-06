"""Grok workflow gates G1, G2, G2F, G3S, G3K, G3, G4a, G4b, G4c, G4d, G5, G6 (docs/gates.md). G0 is in gates/packet.py.

Never weaker than the R referee: G1, G2 and G3 include every check the R procedure gate runs when it completes the
matching stage (validate_stage_receipt + methodology operations ledger + evidence closure, ported in gates/procedure.py
and gates/methodology.py). G4d includes the complete ported R Workflow Gate (gates/workflow_gate.py) and the R
Stage 4 completion checks. G5 includes the R `complete finish` checks (incl. the R claim ledger, m_finish). G6 requires
the R Procedure Gate `finalize` certificate and re-checks that every hash it recorded is still current. Input files are listed in gates/README.md.
"""
from __future__ import annotations

import csv
import datetime
import io
import json
import os
import re
from decimal import Decimal, InvalidOperation

from gates import check_contract as CC
from gates import package as PKG
from gates import techlock as TL
from gates import feasibility_ruling as FR
from gates import decision_fit as DF
from gates import methodology as M
from gates import procedure as P
from gates import guards, reconcile, repair, sql_select_only
from gates import stakeholder as SH
from gates import approval as AP
from gates import workflow_gate as WG
from gates.common import (FAIL, GATE_DIR, PASS, PLACEHOLDER_RE, Gate, ToolError, approval_ok, gate_record_current, gate_record_read, ref_current, ref_of,
                          review_checks, review_cost_checks, safe_rel, sha256_file, text, write_once, TIMESTAMP_RE)
from gates.rsem import RError

R_STEP = {"G1": ("start", "artifacts/stage1_decision.json"), "G2": ("framing", "artifacts/stage2_framing.json"),
          "G3": ("design", "artifacts/stage3_locked_design.json"), "G4d": ("execution", "artifacts/stage4_validation_status.json"),
          "G5": ("finish", "artifacts/stage5_interpretation_status.json")}
GROK_DESIGN = "artifacts/stage3_grok_design.json"
FEASIBILITY = "artifacts/stage2f_feasibility.json"
OUTPUTS = "artifacts/stage4/outputs.json"
IMPLS = ("ra", "rb", "sql")


def r_stage_checks(g, step_id):
    """The checks the R procedure gate applies at `complete <step>` (except run-state bookkeeping)."""
    rel = R_STEP[g.gate_id][1]
    g.use(rel)
    receipt = P.read_artifact_safe(os.path.join(os.path.realpath(g.root), rel))
    g.add("R: Required receipt exists and parses", M.is_list(receipt), rel)
    try:
        g.extend(P.validate_stage_receipt(step_id, receipt, g.root), "R: ")
        g.extend(M.m_operations(g.root, None, step_id, receipt=rel), "R: ")
        _use_operations(g, step_id)     # rc2 review B3: the operations evidence the R checks read is an input
        closure = P.step_closure(g.root, step_id, receipt)
        g.add("R: Stage evidence closure", closure is not None, "All receipt and packet references must remain valid before completion")
    except (RError, P.Stop) as e:
        g.add("R: stage checks ran", False, f"the R gate stops on this input: {e}")
    return receipt


def _use_operations(g, step_id):
    from gates.common import load_json_strict
    rel = f"artifacts/operations/{step_id}.json"
    full = safe_rel(g.root, rel)
    if full is None or not os.path.isfile(full):
        return
    g.use(rel)
    o, err = load_json_strict(full)
    for s in (o.get("sends") if isinstance(o, dict) and isinstance(o.get("sends"), list) else []):
        if not isinstance(s, dict):
            continue
        refs = [s.get("packet"), s.get("reply"), s.get("capture")] + (s.get("attachments") if isinstance(s.get("attachments"), list) else [])
        for r in refs:
            if isinstance(r, dict) and text(r.get("path")) and safe_rel(g.root, r["path"]) and os.path.isfile(os.path.join(g.root, r["path"])):
                g.use(r["path"])


def _plain(rel, g):
    return _plain_at(g.root, rel)


def _plain_at(root, rel):
    full = safe_rel(root, rel)
    if full is None:
        return None
    from gates.common import load_json_strict
    obj, err = load_json_strict(full)
    return obj if err is None else None


# ------------------------------------------------------------------------------------------------ G1 decision
def g1(root):
    g = Gate("G1", root)
    r_stage_checks(g, "start")
    d = g.load(R_STEP["G1"][1], "Stage 1 decision document")
    d = d or {}
    g.add("Decision stated", text(d.get("decision_statement")), "decision_statement")
    g.add("Decision owner named", text(d.get("decision_owner")), "decision_owner")
    apr = d.get("actions_per_result")
    g.add("Actions per result", isinstance(apr, list) and len(apr) >= 2 and all(
        isinstance(a, dict) and text(a.get("result")) and text(a.get("action")) for a in apr)
        and len({a["result"] for a in apr}) == len(apr), "actions_per_result: >=2 distinct {result, action}")
    lim = d.get("limits")
    g.add("Limits stated", isinstance(lim, list) and len(lim) > 0 and all(text(x) for x in lim), "limits: non-empty list of text")
    pin = g.load("artifacts/workflow_pin.json", "Workflow pin")
    files = (pin or {}).get("files")
    base = (pin or {}).get("base")
    ok = isinstance(files, list) and len(files) > 0 and text(base) and os.path.isdir(base)
    stale = []
    if ok:
        for f in files:
            p = os.path.join(base, f.get("path", "")) if isinstance(f, dict) and text(f.get("path")) else None
            if p is None or not os.path.isfile(p) or sha256_file(p) != str(f.get("sha256", "")).lower():
                stale.append(f.get("path") if isinstance(f, dict) else f)
    g.add("Workflow pinned by the parent", ok and not stale and text((pin or {}).get("commit")),
          "workflow_pin.json: base, commit, files[{path, sha256}] all current" + (f"; stale: {stale}" if stale else ""))
    stage1_conversation_checks(g, d)
    return g.result()


def stage1_conversation_checks(g, d):
    """Stage 1 runs as a captured group chat with the Stakeholder (gates/stakeholder.py; docs/rules.md 31-36)."""
    g.add("Agreed question written up", text(d.get("agreed_question")), "agreed_question: the question the chat settled, in plain words")
    conv = SH.conversation_checks(g, "1")
    ts = SH.source_checks(g, "Decision document", d.get("sources"), [conv] if conv else [], conv.brief_text if conv else "")
    SH.lock_checks(g, "1", conv, ts)


# ------------------------------------------------------------------------------------------------ G2 question lock
def g2(root):
    g = Gate("G2", root)
    r_stage_checks(g, "framing")
    f = g.load(R_STEP["G2"][1], "Stage 2 framing") or {}
    q = f.get("analytical_question")
    g.add("One question", text(q) and text(f.get("question_id")) and not isinstance(f.get("questions"), list),
          "exactly one analytical_question (text) with one question_id; no question list")
    for k in ("population", "metric", "threshold"):
        v = f.get(k)
        g.add(f"Question {k}", text(v) or (isinstance(v, (dict, list)) and len(v) > 0) or (isinstance(v, (int, float)) and not isinstance(v, bool)), k)
    w = f.get("window")
    g.add("Question window", (isinstance(w, dict) and text(w.get("start")) and text(w.get("end"))) or
          (text(f.get("window_start")) and text(f.get("window_end"))), "window {start, end} or window_start/window_end")
    g.add("Capacity stance", f.get("capacity_stance") in ("unordered_ok", "hard_attention_budget"), "capacity_stance")
    subj = f.get("review_subjects")
    subj = [s for s in subj if text(s)] if isinstance(subj, list) else []
    g.add("Review subjects declared", bool(subj), "review_subjects: framing files the reviewers must receive")
    review_checks(g, "artifacts/stage2/reviews/second_designer_critique.json", "second_designer", subj, "Second Designer critique")
    review_checks(g, "artifacts/stage2/reviews/risk_reviewer_framing_check.json", "risk_reviewer", subj, "Risk Reviewer framing check")
    review_cost_checks(g, "2")
    stage2_conversation_checks(g, f)
    return g.result()


def stage2_conversation_checks(g, f):
    """Stage 2 also runs as a captured group chat (owner scope 2026-11-16): the framing cites the brief and the Stage 1
    or Stage 2 captures, its threshold traces to the brief or an owner-authorised change, and the owner locks it."""
    c1 = SH.conversation_checks(g, "1")
    c2 = SH.conversation_checks(g, "2")
    convs = [c for c in (c1, c2) if c]
    brief = c1.brief_text if c1 else (c2.brief_text if c2 else "")
    if c1 and c2:
        g.add("Stage 2 chat: same brief as Stage 1", c1.rec.get("brief") == c2.rec.get("brief"), "brief {path, sha256} equal in both records")
    ts = SH.source_checks(g, "Framing", f.get("sources"), convs, brief)
    # Slimming review change 1 (probe P5): the brief and owner-authorised quotes are read with spelled numbers, and clock
    # times are skipped, so a brief that says "ten" traces a threshold of 10. The threshold side is read as written.
    # The check itself is kept whole: it caught the wait-trigger numbers placed inside the threshold (practice run
    # 2026-11-23, F5: untraced 15, 25, 5 ...), and that replay must still FAIL.
    allowed = SH.numbers(brief, words=True)
    for c in convs:
        for s in c.statements.values():
            if s.get("kind") in ("rule_change", "twist") and SH._in(s.get("quote"), c.bodies.get(s.get("capture"))) \
                    and SH._authorized(c, s):
                allowed |= SH.numbers(s.get("quote"), words=True)
    th = f.get("threshold")
    th_nums = SH.numbers(json.dumps(th) if not isinstance(th, str) else th)
    extra = sorted(th_nums - allowed)
    g.add("Framing threshold traced to the brief or an owner capture", bool(th_nums) and not extra,
          "every threshold number is in the brief or in an owner-authorised rule_change/twist statement"
          + (f"; untraced: {extra}" if extra else ""))
    SH.lock_checks(g, "2", c2, ts)
    stage2_term_checks(g, f, convs)


def _obj(value):
    return value if isinstance(value, dict) else {}


def _rows(value):
    return [_obj(row) for row in value] if isinstance(value, list) else []


def _written(value):
    return text(value) and not PLACEHOLDER_RE.search(value)


def _strings(values, empty=False):
    return isinstance(values, list) and (empty or bool(values)) and all(_written(v) for v in values)


def _index(rows, key="id"):
    return {r[key]: r for r in _rows(rows) if _written(r.get(key))}



SLOT_IDS = ("unit", "population", "exposure", "outcome", "window", "measure", "judgment")
NOTE_REL = "artifacts/stage2/second_designer_note.json"
SETTLE_KINDS = ("source", "usage", "objective", "carried", "asked", "unsupported")


def stage2_question_map_checks(g, f):
    """The locked question is restated in records and given explicit analytic slots."""
    g.add("Stage 2 question sentence declared", _written(f.get("question_sentence")),
          "framing.question_sentence restates the question in terms of the records")
    slots = f.get("slots") if isinstance(f.get("slots"), dict) else {}
    terms = _index(_rows(f.get("terms")), "term")
    missing, bad = [], []
    for sid in SLOT_IDS:
        row = _obj(slots.get(sid)) if sid in slots else None
        if row is None:
            missing.append(sid)
            continue
        if _written(row.get("n/a")) and not text(row.get("term")):
            continue
        if _written(row.get("term")) and row.get("term") in terms:
            continue
        bad.append(sid)
    g.add("Stage 2 question slots declared", not missing and not bad,
          "framing.slots needs unit, population, exposure, outcome, window, measure and judgment, each a term id or n/a with a reason"
          + (f"; missing: {missing}" if missing else "") + (f"; unresolved: {bad}" if bad else ""))


def stage2_note_checks(g, f, critique):
    """A short independent challenge is sealed before the Second Designer sees the drafted terms."""
    note = _plain(NOTE_REL, g) or {}
    present = _written(note.get("determinate_reason")) or (
        _written(note.get("reading")) and _written(note.get("separating_example")))
    g.add("Stage 2 independent note declared", present,
          f"{NOTE_REL}: record a consequential alternative reading and separating example, or determinate_reason")
    current = ref_of(g.root, NOTE_REL)
    subjects = critique.get("subjects")
    got = {s.get("path"): (s.get("sha256") or "").lower()
           for s in subjects if isinstance(s, dict)} if isinstance(subjects, list) else {}
    sealed = bool(current["sha256"]) and got.get(NOTE_REL) == current["sha256"]
    g.add("Stage 2 independent note sealed before comparison", sealed,
          "the Second Designer critique must list the independent note at its current hash before comparison")
    if current["sha256"]:
        g.use(NOTE_REL)
    reading = note.get("reading")
    if not _written(reading):
        g.add("Stage 2 independent note mismatches are contested", True, "no alternative reading in the note")
        return
    found = any(SH.norm(reading).casefold() in [SH.norm(v).casefold() for v in row.get("other_readings") or []
                                                if _written(v)]
                for row in _rows(f.get("terms")))
    g.add("Stage 2 independent note mismatches are contested", found,
          f"the note's reading {reading!r} must appear in terms[].other_readings and be settled")


def _stage1_text(g):
    return _read_text(g.root, R_STEP["G1"][1]) or ""


def _asked_settled(choice, cited, lock, convs):
    sid = choice.get("statement")
    who = choice.get("by")
    if not (text(sid) and sid in cited and who in ("stakeholder", "owner")):
        return False
    for conv in convs:
        statement = conv.statements.get(sid, {})
        capture = conv.captures.get(statement.get("capture"), {})
        if statement.get("capture") == lock.get("capture"):
            continue
        if not SH._in(statement.get("quote"), conv.bodies.get(statement.get("capture"))):
            continue
        if who == "stakeholder":
            if capture.get("speaker") == "stakeholder" and statement.get("kind") == "clarification":
                return True
        elif SH._authorized(conv, statement):
            return True
    return False


def _disposition_ok(row, src, approved, cited, lock, convs, g):
    choice = _obj(row.get("settled_by"))
    kind = choice.get("kind")
    if kind == "source":
        return src.get("relation") == "defines" and approved(choice if _obj(choice.get("doc")) else src)
    if kind == "usage":
        return approved(choice)
    if kind == "objective":
        quote = choice.get("quote")
        return _written(quote) and SH.norm(quote).casefold() in SH.norm(_stage1_text(g)).casefold()
    if kind == "carried":
        readings = choice.get("readings")
        return _strings(readings) and len({SH.norm(v).casefold() for v in readings}) >= 2
    if kind == "asked":
        return _asked_settled(choice, cited, lock, convs)
    if kind == "unsupported":
        return _written(choice.get("reason"))
    return False


def carried_term_rule_checks(g, d, fr=None):
    """A Stage 2 carried pair is designed in Stage 3; agreement later does not settle the meaning."""
    fr = fr if fr is not None else (_plain(R_STEP["G2"][1], g) or {})
    missing = []
    carried = 0
    for row in _rows(fr.get("terms")):
        choice = _obj(row.get("settled_by"))
        if choice.get("kind") != "carried":
            continue
        carried += 1
        want = {SH.norm(v).casefold() for v in (choice.get("readings") or []) if _written(v)}
        found = False
        for rule in _rows(d.get("judgment_rules")):
            sens = _obj(rule.get("sensitivity"))
            if sens.get("term") != row.get("term"):
                continue
            have = {SH.norm(v).casefold() for v in (sens.get("readings") or []) if _written(v)}
            if want and want <= have:
                found = True
                break
        if not found:
            missing.append(row.get("term"))
    g.add("Carried Stage 2 terms have a Stage 3 sensitivity rule", not missing,
          f"terms {missing}: add judgment_rules[].sensitivity covering both readings" if missing
          else "each carried pair has a Stage 3 rule")
    if carried:
        g.add("At most two Stage 2 pairs are carried", carried <= 2,
              "carry at most two pairs; batch remaining choices as asked")


def stage2_term_checks(g, f, convs):
    terms = _rows(f.get("terms"))
    by_name = _index(terms, "term")
    subjects = {p: _read_text(g.root, p) or "" for p in f.get("review_subjects", [])
                if text(p)} if isinstance(f.get("review_subjects"), list) else {}
    for path in subjects:
        g.use(path)
    lock = _plain(SH.lock_rel("2"), g) or {}
    cited = [r.get("statement") for r in _rows(f.get("sources")) if _written(r.get("use"))]
    critique = _plain("artifacts/stage2/reviews/second_designer_critique.json", g) or {}
    stage2_question_map_checks(g, f)
    stage2_note_checks(g, f, critique)

    def approved(src):
        doc = _obj(src.get("doc"))
        path, locator = doc.get("path"), src.get("locator")
        if not (text(path) and path in subjects and ref_current(g.root, doc) and _written(locator)):
            return False
        physical = os.path.relpath(os.path.realpath(safe_rel(g.root, path)), os.path.realpath(g.root))
        if any(SH.FORBIDDEN_INPUT_RE.search(p) or p.lower().startswith("data/") for p in (path, physical)):
            return False
        g.use(path)
        return SH.norm(locator).casefold() in SH.norm(subjects[path]).casefold()

    declared = bool(terms) and len(by_name) == len(terms)
    sources, reviewed, examples, settled, provenance, proxies = [], [], [], [], [], []
    carried = 0
    for row in terms:
        name, meaning = row.get("term"), row.get("meaning")
        src, readings = _obj(row.get("source")), row.get("other_readings")
        declared &= bool(_written(meaning) and src.get("kind") in ("field", "code", "event", "passage")
                         and _written(src.get("records")) and _written(src.get("locator"))
                         and ref_current(g.root, src.get("doc")) and _strings(readings, empty=True)
                         and src.get("relation") in ("defines", "proxies"))
        if src.get("kind") in ("field", "code", "event") and not (
                _written(src.get("produced_by")) and _written(src.get("set_when"))):
            provenance.append(name)
        if not approved(src):
            sources.append(name)
        if not (text(name) and text(meaning) and any(name in body and meaning in body for body in subjects.values())):
            reviewed.append(name)
        if not readings:
            if src.get("relation") == "proxies":
                proxies.append(name)
            continue
        ex = _obj(row.get("examples"))
        inside = ex.get("inside")
        if not (_strings(inside) and len({SH.norm(v).casefold() for v in inside}) >= 2
                and _strings(ex.get("outside")) and _written(ex.get("differs_by"))):
            examples.append(name)
        if src.get("relation") == "proxies" and _obj(row.get("settled_by")).get("kind") == "source":
            proxies.append(name)
        if _obj(row.get("settled_by")).get("kind") == "carried":
            carried += 1
        if not _disposition_ok(row, src, approved, cited, lock, convs, g):
            settled.append(name)
    g.add("Stage 2 terms declared", declared, "framing.terms needs unique names, meaning, source, relation and other_readings")
    g.add("Stage 2 term sources found in approved documents", not sources,
          f"terms {sources}: cite a field, code, event path or passage found in an approved outcome-blind document sent to both reviewers")
    g.add("Stage 2 term sources state producer and time", not provenance,
          f"terms {provenance}: source.produced_by and source.set_when say who recorded the value and when it applies")
    g.add("Stage 2 terms appear in the reviewed framing", not reviewed, f"review_subjects must contain term and meaning for {reviewed}")
    g.add("Stage 2 contested terms carry examples", not examples,
          f"terms {examples}: supply two distinct inside examples, one outside, and differs_by")
    g.add("Stage 2 proxies are not settled by source", not proxies,
          f"terms {proxies}: a proxy cannot use settled_by source; record it for lock and G2F or change the scope")
    g.add("Stage 2 contested terms settled by the Stage 2 disposition", not settled,
          f"terms {settled}: repair settled_by (source, usage, objective, carried, asked or unsupported) and its evidence")
    g.add("At most two Stage 2 pairs are carried", carried <= 2,
          "carry at most two pairs; batch remaining choices as asked")
    checks = _rows(critique.get("term_checks"))
    valid = bool(checks) and len(checks) == len(by_name) and _index(checks, "term").keys() == by_name.keys()
    for row in checks:
        term = by_name.get(row.get("term"), {}) if text(row.get("term")) else {}
        verdict = row.get("verdict")
        if verdict == "no_competing_reading":
            continue
        readings = term.get("other_readings")
        lead_c, other_c = row.get("lead_class"), row.get("other_class")
        differ = _written(lead_c) and _written(other_c) and SH.norm(lead_c).casefold() != SH.norm(other_c).casefold()
        valid &= bool(verdict in ("settled", "ask_stakeholder", "ask_owner", "carried", "objective", "unsupported")
                      and _written(row.get("separating_example"))
                      and _written(row.get("other_reading")) and _strings(readings)
                      and SH.norm(row["other_reading"]).casefold() in [SH.norm(v).casefold() for v in readings]
                      and _written(lead_c) and _written(other_c))
        if differ:
            valid &= bool(_obj(term.get("settled_by")).get("kind") in SETTLE_KINDS)
    g.add("Second Designer term checks cover every term", valid,
          "critique.term_checks needs every framing term, its competing reading, separating example, both classifications and verdict")


def feasibility_term_binding_checks(g, fr, qs):
    terms = _rows(_obj(qs[0]).get("terms")) if qs else []
    names = _index(terms, "term")
    g.add("Feasibility terms equal the framing terms", bool(names) and len(names) == len(terms)
          and names.keys() == _index(fr.get("terms"), "term").keys(), "questions[0].terms must match framing.terms")
    missing = [r.get("term") for r in terms if r.get("confirmed") in ("partly", "no")
               and not isinstance(r.get("meaning_holds"), bool)]
    changed = [r.get("term") for r in terms if r.get("meaning_holds") is False]
    g.add("Partly or no terms state whether the meaning holds", not missing, f"set boolean meaning_holds for {missing}")
    g.add("Meaning unchanged by feasibility", not changed,
          f"meaning_holds false for {changed}: return to Stage 2: revise the framing, repeat both reviews and the owner lock, then rerun G2F")


# ------------------------------------------------------------------------------------------------ G2F feasibility
F_TOP = {"stage", "questions", "owner_decision", "sources"}
F_Q = {"question_id", "feasibility", "reason", "structure", "quality", "terms"}
F_TERM = {"term", "confirmed", "reason", "limit", "measured", "meaning_holds"}   # rc2 B1: limit / measured are checked against the ruling
FEAS_RANK = {"yes": 2, "partly": 1, "no": 0}
F_STRUCT = {"table", "column", "type", "nullable", "primary_key", "foreign_key", "grain", "description", "available"}
F_QUAL = {"table", "column", "issue", "null_rate", "duplicate_rate", "coverage", "freshness", "note", "severity"}
F_SOURCE = {"name", "kind", "description"}
F_FORBIDDEN_KEYS = {"value", "values", "sample", "samples", "example", "examples", "rows", "data", "top_values",
                    "distinct_values", "min", "max", "mean", "median", "sum", "avg", "answer", "answers", "answer_key",
                    "expected", "result", "results", "estimate", "new_questions"}


def _walk(x, path="$"):
    if isinstance(x, dict):
        for k, v in x.items():
            yield path, k, v
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from _walk(v, f"{path}[{i}]")


def g2f(root):
    g = Gate("G2F", root)
    fz = g.load(FEASIBILITY, "Feasibility record")
    fr = _plain(R_STEP["G2"][1], g)
    g.use(R_STEP["G2"][1])
    locked = [fr.get("question_id")] if isinstance(fr, dict) and text(fr.get("question_id")) else []
    g.add("Locked question available", bool(locked), "Stage 2 question_id (G2 must have run)")
    ok2, det2, _ = gate_record_current(root, "G2")
    g.add("G2 PASS and current", ok2, det2)
    fz = fz or {}
    g.add("Feasibility top-level keys", set(fz) <= F_TOP and "questions" in fz, f"allowed {sorted(F_TOP)}")
    qs = fz.get("questions")
    qs = qs if isinstance(qs, list) else []
    ids = [q.get("question_id") for q in qs if isinstance(q, dict)]
    g.add("No new or missing questions", len(ids) == len(qs) and len(set(ids)) == len(ids) and set(ids) == set(locked) and bool(qs),
          f"question ids must equal the locked question ids {locked}; got {ids}")
    for i, q in enumerate(qs):
        q = q if isinstance(q, dict) else {}
        lab = f"Question {q.get('question_id', i)}"
        g.add(f"{lab} keys", set(q) <= F_Q, f"allowed {sorted(F_Q)}")
        g.add(f"{lab} feasibility", q.get("feasibility") in ("yes", "partly", "no"), "yes | partly | no")
        g.add(f"{lab} reason", text(q.get("reason")), "reason required")
        for part, allowed in (("structure", F_STRUCT), ("quality", F_QUAL)):
            items = q.get(part, [])
            g.add(f"{lab} {part} entries", isinstance(items, list) and all(
                isinstance(it, dict) and set(it) <= allowed and all(not isinstance(v, (dict, list)) for v in it.values()) for it in items),
                f"list of flat objects with keys in {sorted(allowed)}")
    src = fz.get("sources", [])
    g.add("Sources entries", isinstance(src, list) and all(isinstance(s, dict) and set(s) <= F_SOURCE for s in src), f"keys in {sorted(F_SOURCE)}")
    bad = [f"{p}.{k}" for p, k, _ in _walk({k: v for k, v in fz.items() if k != "owner_decision"}) if str(k).lower() in F_FORBIDDEN_KEYS]
    leaks = [p for p, k, v in _walk(fz) if isinstance(v, str) and ("answer_key" in v.lower() or "answer key" in v.lower())]
    g.add("Structure and quality only (no values, no answer key)", not bad and not leaks,
          f"forbidden keys {bad}; answer-key mentions {leaks}" if bad or leaks else "ok")
    # Slimming review 1C / change 7 (case01 RR-2F-01): a question-level "yes" can hide a term confirmed only "partly".
    # Term confirmations are read; the weakest of the question and its terms decides whether the owner must rule.
    weak_terms = []
    for i, q in enumerate(qs):
        q = q if isinstance(q, dict) else {}
        lab = f"Question {q.get('question_id', i)}"
        terms = q.get("terms", [])
        ok_t = isinstance(terms, list) and all(isinstance(t, dict) and set(t) <= F_TERM and text(t.get("term"))
                                               and t.get("confirmed") in FEAS_RANK for t in terms)
        g.add(f"{lab} term confirmations well-formed", ok_t, f"terms: [{{term, confirmed yes|partly|no, reason?}}] (keys {sorted(F_TERM)})")
        qrank = FEAS_RANK.get(q.get("feasibility"), 0)
        below = [t.get("term") for t in (terms if ok_t else []) if FEAS_RANK[t["confirmed"]] < qrank]
        weak_terms += [t.get("term") for t in (terms if ok_t else []) if t["confirmed"] in ("partly", "no")]
        od = fz.get("owner_decision")
        ruled = FR.owner_decision_checks(root, od)[0]    # rc2 B1: the owner's captured words, never bare approval text
        g.add(f"{lab} no term weaker than the question unless the owner ruled", not below or ruled,
              "question feasibility equals its weakest term, or an owner_decision records the ruling"
              + (f"; weaker terms: {below}" if below else ""))
    feasibility_term_binding_checks(g, fr or {}, qs)
    review_cost_checks(g, "2F", ("risk_reviewer",))
    needs_owner = any(isinstance(q, dict) and q.get("feasibility") in ("partly", "no") for q in qs) or bool(weak_terms)
    # FIX_PLAN_v01 item 5/7: a conditional 2F ruling captured at the Stage 2 lock lets limits within the owner's stated
    # conditions proceed without pause; anything outside them escalates to the owner. rc2 (review B1): the limit itself is
    # checked against the stated conditions, an explicit owner stop is honoured in every branch, and the escalated decision
    # must be the owner's captured words.
    present, valid, conds, rdet = FR.load(g)
    od = fz.get("owner_decision")
    if present:
        # rc5 (review recheck v04): an invalid ruling (wording outside the phrase list, a measure that does not match the
        # owner's words) never lets a limit proceed; everything escalates. Once the owner's escalated decision is captured
        # in his own words, the invalid ruling no longer blocks G2F (the decision, not the ruling, governs).
        decided = (not valid and isinstance(od, dict) and od.get("decision") in ("proceed", "stop")
                   and FR.owner_decision_checks(root, od)[0])
        g.add("Owner's conditional 2F ruling captured at the Stage 2 lock", valid or decided or not needs_owner,
              rdet if valid else (rdet + ("; not used: every partly/no limit escalated and the owner's captured decision governs"
                                          if decided else "; not used: no partly/no answer" if not needs_owner else
                                          "; the ruling is not used: escalate every partly/no limit to the owner")))
    if od is not None:
        okd, detd = FR.owner_decision_checks(root, od)
        g.add("Owner decision captured in the owner's words", okd, detd)
        cap = od.get("capture") if isinstance(od, dict) else None
        if isinstance(cap, dict) and text(cap.get("path")) and safe_rel(root, cap["path"]) is not None:
            g.use(cap["path"])
    if isinstance(od, dict) and od.get("decision") == "stop":
        g.add("Owner decided to proceed", False, "owner chose stop (honoured whatever the conditional ruling says)")
    if needs_owner:
        esc = FR.outside(qs, conds) if valid else None
        if valid and not esc:
            g.add("Limits within the owner's stated 2F conditions proceed", True,
                  f"every partly/no limit is within the ruling ({rdet}); no pause")
        else:
            okd = FR.owner_decision_checks(root, od)[0] if od is not None else False
            g.add("Owner decision on partly/no", okd and isinstance(od, dict) and od.get("decision") in ("proceed", "stop"),
                  "owner_decision {decision: proceed|stop, approval_text, approval_timestamp, capture} captured in the owner's "
                  "words required when any answer is partly or no"
                  + (f"; outside the owner's stated conditions, escalate to the owner: {esc}" if esc else ""))
    review_checks(g, "artifacts/stage2f/reviews/risk_reviewer_feasibility.json", "risk_reviewer", [FEASIBILITY], "Risk Reviewer feasibility")
    return g.result()


# ------------------------------------------------------------------------------------------------ G3S SQL source gates
G3S_MANIFEST = "artifacts/stage3/source_gates/manifest.json"
G3S_KINDS = ("extraction_completeness", "keys", "joins", "counts")


def g3s(root, executor=None):
    """Runs the SQL Analyst's source gates. Each gate query returns violating rows; PASS means zero rows.
    The database connector runs each query and reports the frozen snapshot it actually opened:
    executor(sql_text, manifest_database) -> (columns, rows, total, opened {id, sha256}) for non-sqlite engines (ToolError
    if absent); the built-in sqlite connector hashes the file it opens. Repair round 1 (2026-11-22): every query's opened
    identity must equal the requested snapshot's id and sha256, or that gate FAILs, even when it returns zero rows."""
    g = Gate("G3S", root)
    m = g.load(G3S_MANIFEST, "Source-gate manifest") or {}
    db = m.get("database")
    db_ok = isinstance(db, dict) and db.get("engine") in ("sqlite", "external") and (
        db.get("engine") == "external" or ref_current(root, db.get("snapshot")))
    g.add("Frozen snapshot pinned", db_ok, "database {engine: sqlite, snapshot: {path, sha256}} current, or engine external with an executor")
    if isinstance(db, dict) and isinstance(db.get("snapshot"), dict) and text(db["snapshot"].get("path")):
        g.use(db["snapshot"]["path"])
    snap = snapshot_identity(db.get("snapshot") if isinstance(db, dict) else None)
    g.add("Frozen snapshot identified", snap is not None,
          "database.snapshot needs an id and the sha256 of the exact frozen snapshot queried (known fix 2); the G3S result "
          "is bound to that snapshot and does not carry over to another one")
    g.extra["snapshot"] = snap
    gates = m.get("gates")
    gates = gates if isinstance(gates, list) else []
    ids = [x.get("id") for x in gates if isinstance(x, dict)]
    g.add("Source gates declared", bool(gates) and len(ids) == len(gates) and all(text(i) for i in ids) and len(set(ids)) == len(ids),
          "gates: non-empty list with unique ids")
    kinds = {x.get("check") for x in gates if isinstance(x, dict)}
    g.add("Coverage: completeness, keys, joins, counts", set(G3S_KINDS) <= kinds and kinds <= set(G3S_KINDS),
          f"each of {list(G3S_KINDS)} at least once; got {sorted(k for k in kinds if k)}")
    results = []
    for x in gates:
        x = x if isinstance(x, dict) else {}
        gid = x.get("id")
        sref = x.get("sql")
        cur = ref_current(root, sref)
        if isinstance(sref, dict) and text(sref.get("path")):
            g.use(sref["path"])
        g.add(f"{gid}: SQL file current", cur, "sql {path, sha256} must match")
        if not cur:
            results.append({"id": gid, "status": "NOT_RUN"})
            continue
        with open(safe_rel(root, sref["path"]), encoding="utf-8") as fh:
            sql = fh.read()
        probs = sql_select_only.lint(sql)
        g.add(f"{gid}: SELECT-only", not probs, "; ".join(probs) if probs else "single SELECT/WITH statement")
        if probs or not db_ok:
            results.append({"id": gid, "status": "NOT_RUN", "lint": probs})
            continue
        try:
            if db["engine"] == "sqlite":
                out = sql_select_only.run_sqlite_identified(safe_rel(root, db["snapshot"]["path"]), sql, db["snapshot"].get("id"))
            elif executor is not None:
                out = executor(sql, db)
            else:
                raise ToolError("engine external needs an executor")
            cols, rows, total = out[:3]
            opened = out[3] if len(out) > 3 else None
        except ToolError:
            raise
        except Exception as e:  # noqa: BLE001 - a failing query is a FAIL of that gate, recorded
            g.add(f"{gid}: query ran read-only", False, f"{type(e).__name__}: {e}")
            results.append({"id": gid, "status": "ERROR", "error": str(e)})
            continue
        g.add(f"{gid}: query ran read-only", True, "read-only connection, SELECT-only authorizer")
        got = snapshot_identity(opened)
        same = snap is not None and got is not None and got["id"] == snap["id"] and got["sha256"] == snap["sha256"]
        g.add(f"{gid}: connector opened the requested snapshot", same,
              f"requested {snap and (snap['id'], snap['sha256'][:12])}; connector reported "
              f"{got and (got['id'], got['sha256'][:12]) if got else opened!r}"
              + ("" if same else " -- a clean result on another snapshot says nothing about the requested one"))
        g.add(f"{gid}: zero violating rows", total == 0, f"{total} violating rows")
        results.append({"id": gid, "check": x.get("check"), "status": "PASS" if total == 0 and same else "FAIL", "violations": total,
                        "columns": cols, "first_rows": rows[:20], "sql_sha256": sref["sha256"],
                        "opened_snapshot": got or opened})
    rec = {"manifest": ref_of(root, G3S_MANIFEST), "results": results}
    data = (json.dumps(rec, indent=2, ensure_ascii=False, default=str) + "\n").encode()
    from gates.common import sha256_bytes, now_utc
    rel = f"artifacts/stage3/source_gates/results/run-{now_utc().replace(':', '')}-{sha256_bytes(data)[:12]}.json"
    if not os.path.exists(os.path.join(root, rel)):
        write_once(os.path.join(root, rel), data)
    g.extra["results_record"] = ref_of(root, rel)
    return g.result()


def snapshot_identity(snap):
    """{id, sha256, path?} of a frozen snapshot reference, or None when the id or hash is missing."""
    if not isinstance(snap, dict) or not text(snap.get("id")) or not isinstance(snap.get("sha256"), str) \
            or not re.fullmatch(r"[0-9a-f]{64}", snap["sha256"].lower()):
        return None
    out = {"id": snap["id"], "sha256": snap["sha256"].lower()}
    if text(snap.get("path")):
        out["path"] = snap["path"]
    return out


def snapshot_binding_checks(g, root, o):
    """Known fix 2 (owner correction 2026-11-20): the Stage 4 outputs name the frozen snapshot they ran on
    (`snapshot` {id, sha256, path?} in artifacts/stage4/outputs.json) and it must be the exact snapshot the current G3S
    PASS checked. Switching from snapshot A to snapshot B needs a fresh G3S run on B; an old PASS on A never covers B."""
    ok3s, det3s, ref3s = gate_record_current(root, "G3S")
    if ref3s:
        g.inputs.append(ref3s)
    rec = _plain_at(root, f"{GATE_DIR}/G3S.json") if ok3s else None
    checked = snapshot_identity((rec or {}).get("snapshot"))
    ran = snapshot_identity(o.get("snapshot") if isinstance(o, dict) else None)
    file_ok = ran is not None and ("path" not in ran or ref_current(root, ran))
    if ran and "path" in ran:
        g.use(ran["path"])
    same = checked is not None and ran is not None and checked["id"] == ran["id"] and checked["sha256"] == ran["sha256"]
    g.add("Stage 4 snapshot is the one G3S checked", ok3s and same and file_ok,
          ("G3S: " + det3s + "; " if not ok3s else "")
          + f"G3S checked {checked and (checked['id'], checked['sha256'][:12])}; Stage 4 ran on "
          f"{ran and (ran['id'], ran['sha256'][:12])}" + ("" if file_ok else " (snapshot {id, sha256, path?} missing or not current)")
          + ("" if same else " -- run G3S on this snapshot before Stage 4"))


# ------------------------------------------------------------------------------------------------ G3K early key/count checks
def g3k(root):
    g = Gate("G3K", root)
    d = g.load(GROK_DESIGN, "Grok design") or {}
    ec = d.get("early_checks")
    ec = ec if isinstance(ec, dict) else {}
    keys, counts = ec.get("keys"), ec.get("counts")
    g.add("Early checks declared", isinstance(keys, list) and keys and isinstance(counts, list) and counts,
          "early_checks.keys and early_checks.counts must be non-empty")
    for k in keys if isinstance(keys, list) else []:
        k = k if isinstance(k, dict) else {}
        t, cols = k.get("table"), k.get("columns")
        lab = f"Key {k.get('id')}"
        if isinstance(t, dict) and text(t.get("path")):
            g.use(t["path"])
        if not (ref_current(root, t) and isinstance(cols, list) and cols and all(text(c) for c in cols)):
            g.add(f"{lab} unique", False, "table {path, sha256} current and columns non-empty required")
            continue
        try:
            df = M.m_csv(t, root)
        except (RError, OSError, UnicodeDecodeError) as e:
            g.add(f"{lab} unique", False, f"unreadable: {e}")
            continue
        missing = [c for c in cols if c not in df.cols]
        if missing:
            g.add(f"{lab} unique", False, f"columns missing: {missing}")
            continue
        vals = list(zip(*[reconcile._col(df, c) for c in cols])) if df.nrow else []
        blank = sum(1 for row in vals if any(v is None or str(v).strip() == "" for v in row))
        dup = len(vals) - len(set(vals))
        g.add(f"{lab} unique", blank == 0 and dup == 0, f"{df.nrow} rows; {dup} duplicate keys; {blank} blank keys")
    for c in counts if isinstance(counts, list) else []:
        c = c if isinstance(c, dict) else {}
        t, exp = c.get("table"), c.get("expected_rows")
        lab = f"Count {c.get('id')}"
        if isinstance(t, dict) and text(t.get("path")):
            g.use(t["path"])
        if not (ref_current(root, t) and isinstance(exp, int) and not isinstance(exp, bool) and exp >= 0):
            g.add(f"{lab} reconciles", False, "table current and integer expected_rows required")
            continue
        try:
            n = M.m_csv(t, root).nrow
        except (RError, OSError, UnicodeDecodeError) as e:
            g.add(f"{lab} reconciles", False, f"unreadable: {e}")
            continue
        g.add(f"{lab} reconciles", n == exp, f"{n} rows; expected {exp}")
    # Change 8: G3K also checks the assembled design package names the locked version (FR-01), before the lock card.
    s3k = _plain(R_STEP["G3"][1], g)
    design_version_checks(g, s3k)
    assembled_version_checks(g, root, s3k, d)
    repair.cap_checks(g, gates_scope={"G3K", "G3S"})
    return g.result()


# ------------------------------------------------------------------------------------------------ G3 design lock
def g3(root):
    g = Gate("G3", root)
    g3_core_checks(g)
    g3_lock_checks(g)
    return g.result()


def g3_core_checks(g):
    """Every non-lock G3 check (FIX_PLAN_v01 item 1). Shared by G3, gates.readiness (and through it gates.receipt check
    --stage 3 and gates.lockprecheck), so the three entry points run the same checks under the same names."""
    root = g.root
    s3 = r_stage_checks(g, "design")
    d = g.load(GROK_DESIGN, "Grok design") or {}
    g.add("ML mode explicit", M.is_list(s3) and M.dollar(s3, "ml_mode") in ("None", "A", "B"), "ml_mode None | A | B")
    fx = d.get("fixtures")
    ok = isinstance(fx, list) and len(fx) > 0
    fids = []
    for f in fx if ok else []:
        f = f if isinstance(f, dict) else {}
        fids.append(f.get("id"))
        for part in ("input", "worked_answer"):
            r = f.get(part)
            if isinstance(r, dict) and text(r.get("path")):
                g.use(r["path"])
            ok = ok and ref_current(root, r)
        ok = ok and isinstance(f.get("keys"), list) and len(f["keys"]) > 0
    g.add("Fixtures with worked answers", ok and len(set(fids)) == len(fids) and all(text(i) for i in fids),
          "fixtures: [{id, input {path, sha256}, worked_answer {path, sha256}, keys}] all current")
    rc = d.get("reconciliation")
    outs = rc.get("outputs") if isinstance(rc, dict) else None
    g.add("Reconciliation outputs declared", isinstance(outs, list) and len(outs) > 0 and all(
        isinstance(o, dict) and text(o.get("name")) and isinstance(o.get("keys"), list) and o["keys"] for o in outs),
        "reconciliation.outputs: [{name, keys, tolerance?}]")
    subj = [s for s in d.get("review_subjects", []) if text(s)] if isinstance(d.get("review_subjects"), list) else []
    g.add("Review subjects declared", bool(subj) and GROK_DESIGN in subj and R_STEP["G3"][1] in subj,
          "review_subjects must include the locked design files")
    design_lock_guards(g, [GROK_DESIGN, R_STEP["G3"][1]] + subj)
    lock_completeness_checks(g, d, outs)
    next_stage_entry_checks(g, root, d)
    decision_flip_checks(g, d)
    judgment_rule_checks(g, d)
    decision_rule_checks(g, d)
    carried_term_rule_checks(g, d)
    review_cost_checks(g, "3")
    rounding_tolerance_checks(g, d)
    design_version_checks(g, _plain(R_STEP["G3"][1], g))
    assembled_version_checks(g, root, _plain(R_STEP["G3"][1], g), d)
    stale_nested_ref_checks(g, root, "design")
    PKG.package_checks(g)          # FIX_PLAN_v01 item 4: manifest-backed reference lint, decision labels, G3S rerun
    CC.contract_checks(g, d)       # FIX_PLAN_v01 item 4: check contract (producers, scopes, overbroad stops)
    DF.stage3_checks(g, d)         # FIX_PLAN_v01 item 6: every design choice links to the locked framing or an owner ruling
    review_checks(g, "artifacts/stage3/reviews/second_designer_compare.json", "second_designer", subj, "Second Designer compare")
    review_checks(g, "artifacts/stage3/reviews/risk_reviewer_red_team.json", "risk_reviewer", subj, "Risk Reviewer red-team")
    review_checks(g, "artifacts/stage3/reviews/risk_reviewer_source_gates.json", "risk_reviewer",
                  [G3S_MANIFEST] + _g3s_sql_paths(root), "Risk Reviewer source-gate")
    for gid in ("G3S", "G3K"):
        okg, det, _ = gate_record_current(root, gid)
        g.add(f"{gid} PASS and current", okg, det)
    return s3


def g3_lock_checks(g):
    """The lock checks of G3; kept apart from the readiness checks, which never include them.
    FIX_PLAN_v01 item 5 (lock split): Stage 3 is locked technically by the Gate Runner (gates.techlock) after every check
    passes; no owner approval is needed. An owner approval file that is present is still validated in full (a fabricated
    or stale "owner approved" record FAILs; it never substitutes for the technical lock)."""
    TL.gate_checks(g, "3")
    stage3_approval_checks(g)


def stage3_approval_checks(g):
    """A present Stage 3 owner approval is validated in full (G3, and the technical lock's preconditions; rc2 review B2)."""
    root = g.root
    if not os.path.exists(os.path.join(root, "artifacts/stage3_owner_approval.json")):
        return
    ap = g.load("artifacts/stage3_owner_approval.json", "Owner design approval") or {}
    cur_design = ref_of(root, R_STEP["G3"][1])["sha256"]
    cur_grok = ref_of(root, GROK_DESIGN)["sha256"]
    g.add("Owner approved the exact design hash", approval_ok(ap) and cur_design is not None and cur_grok is not None
          and str(ap.get("design_sha256", "")).lower() == cur_design and str(ap.get("grok_design_sha256", "")).lower() == cur_grok,
          "stage3_owner_approval.json design_sha256 and grok_design_sha256 must equal the current files")
    _use_capture(g, ap)
    AP.owner_approval_checks(g, root, ap, "3", "Owner design approval")


def _use_capture(g, ap):
    cap = ap.get("capture") if isinstance(ap, dict) else None
    if isinstance(cap, dict) and text(cap.get("path")) and safe_rel(g.root, cap["path"]) is not None:
        g.use(cap["path"])


# Fields the nested R Workflow Gate (gates/workflow_gate.py, run inside G4d) reads from the locked Stage 3 design.
# Lesson L14 (2026-11-15): G3 passed a design without them and the run could only fail at G4d. Check them at lock time.
WG_STAGE3_REQUIRED = ("stage", "status", "design_version", "population", "grain", "window_start", "window_end", "decision_rules",
                      "required_outputs")
WG_STAGE3_SCALARS = ("fixture_version",)
WG_STAGE3_LISTS = ("fixture_ids", "reconciliation_critical_fields")


def workflow_gate_field_gaps(s3, s2):
    """Names of Stage 3 fields the Workflow Gate needs at G4d that the locked design lacks (plain dicts in, list out)."""
    s3 = s3 if isinstance(s3, dict) else {}
    s2 = s2 if isinstance(s2, dict) else {}
    gaps = [k for k in WG_STAGE3_REQUIRED if k not in s3]
    if s3.get("ml_mode") not in ("None", "A", "B"):
        gaps.append("ml_mode")
    gaps += [k for k in WG_STAGE3_SCALARS if not text(s3.get(k))]
    gaps += [k for k in WG_STAGE3_LISTS if not (isinstance(s3.get(k), list) and s3[k] and all(text(v) for v in s3[k]))]
    if s2.get("capacity_stance") == "hard_attention_budget":
        rc = s3.get("ranking_contract")
        n = rc.get("n") if isinstance(rc, dict) else None
        n_ok = isinstance(n, (int, float)) and not isinstance(n, bool) and n >= 1 and float(n) == int(n)
        if not (isinstance(rc, dict) and all(text(rc.get(k)) for k in ("key", "tie_break", "capacity_unit"))
                and rc.get("membership_first") is True and rc.get("padding_allowed") is False
                and (rc.get("owner_n_deferred") is True or n_ok)):
            gaps.append("ranking_contract")
    return gaps


def lock_completeness_checks(g, d, outs):
    """Case02 changes 1, 7, 8: Workflow Gate fields present at lock; decision thresholds declared for the Stage 5 report;
    any owner hold declared with its source and a decision output that records both the rule's action and the hold."""
    gaps = workflow_gate_field_gaps(_plain(R_STEP["G3"][1], g), _plain(R_STEP["G2"][1], g))
    g.add("Workflow Gate fields present at lock", not gaps,
          "the locked design must carry every Stage 3 field the R Workflow Gate reads at G4d" + (f"; missing: {gaps}" if gaps else ""))
    th = d.get("decision_thresholds")
    th_ok = isinstance(th, list) and len(th) > 0 and all(
        isinstance(t, dict) and text(t.get("id")) and threshold_value(t) is not None and text(t.get("statement")) for t in th)
    th_ok = th_ok and len({t["id"] for t in th}) == len(th)
    g.add("Decision thresholds declared", th_ok,
          "decision_thresholds: [{id, number (or value), statement}] for every threshold the decision rule uses (the Stage 5 report "
          "must state each one numerically with its id)")
    oh = d.get("owner_holds")
    if oh is None:
        g.add("Owner holds declared with source", True, "no owner hold in the design")
        return
    names = {o.get("name") for o in outs or [] if isinstance(o, dict)}
    do = oh.get("decision_output") if isinstance(oh, dict) else None
    holds = oh.get("holds") if isinstance(oh, dict) else None
    ok = (isinstance(do, dict) and do.get("output") in names and text(do.get("final_action_field"))
          and isinstance(do.get("rule_action_fields"), list) and do["rule_action_fields"] and all(text(f) for f in do["rule_action_fields"])
          and isinstance(do.get("hold_values"), list) and do["hold_values"] and all(text(v) for v in do["hold_values"])
          and isinstance(holds, list) and holds
          and all(isinstance(h, dict) and text(h.get("id")) and text(h.get("owner_source")) and text(h.get("statement")) for h in holds))
    if ok:
        from gates import decision_fit as DF
        _t, tprob = DF.hold_triggers(oh)
        ok = tprob is None          # rc2 review M5: more than one hold -> each names its trigger {field, value}
    g.add("Owner holds declared with source", ok,
          "owner_holds: {decision_output {output (a reconciled output), final_action_field, rule_action_fields[], hold_values[]}, "
          "holds [{id, owner_source, statement}]}: a hold comes from an owner decision and the output keeps the rule's action beside it")


def threshold_value(t):
    """A decision threshold's number (case02 change A6: docs say `number`, older gate code read `value`; both are accepted).
    When both are given they must agree."""
    if not isinstance(t, dict):
        return None
    vals = [_num(str(t[k])) for k in ("number", "value") if k in t and t[k] is not None]
    if not vals or any(v is None for v in vals) or len(set(vals)) != 1:
        return None
    return vals[0]


def _tolerance_shape_ok(tol):
    """The tolerance shape G4a/G4b read: absent, or {fields: [names], absolute_tolerance?, relative_tolerance?,
    numeric_missingness?}. A bare number is not accepted (case02 lesson A2)."""
    if tol is None:
        return True
    if not isinstance(tol, dict) or not isinstance(tol.get("fields", []), list) or not all(text(f) for f in tol.get("fields", [])):
        return False
    for k in ("absolute_tolerance", "relative_tolerance"):
        v = tol.get(k, 0)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            return False
    nm = tol.get("numeric_missingness")
    return nm is None or isinstance(nm, dict)


DECISION_FLIP_KINDS = ("threshold_boundary", "pooling", "missing_values", "duplicate_join")


def _branch_answer(g, branch, fixture, columns):
    if not (_strings(columns) and len(columns) == 2 and columns[0] != columns[1]):
        return False
    answer = _obj(fixture.get("worked_answer"))
    if not ref_current(g.root, answer):
        return False
    path = answer["path"]
    g.use(path)
    body = _read_text(g.root, path)
    if body is None:
        return False
    reader = csv.DictReader(io.StringIO(body), delimiter="\t" if path.lower().endswith(".tsv") else ",")
    if not all(col in (reader.fieldnames or []) for col in columns):
        return False
    matched = False
    for row in reader:
        lo, hi = (row.get(col) for col in columns)
        if branch == "no_rate":
            matched |= lo == hi == ""
            continue
        try:
            a, b = Decimal(lo), Decimal(hi)
            valid = a.is_finite() and b.is_finite() and a <= b
        except (InvalidOperation, TypeError):
            valid = False
        if branch == "bounded" and not valid:
            return False
        if valid:
            matched |= a < b if branch == "bounded" else a == b
    return matched



# Documented default kind labels only. The gate does not restrict `kind` to this list.
DEFAULT_JUDGMENT_KINDS = ("share", "difference", "effect")  # documented defaults; aliases such as rate or comparison may be used as labels
SHARE_KIND_LABELS = frozenset({"rate", "share", "proportion"})


def _claim_rank(name):
    try:
        return CLAIM_TYPES.index(name)
    except ValueError:
        return -1



def _input_grounds_ok(rule, resolves, terms=None):
    names = list(rule.get("inputs") or []) if _strings(rule.get("inputs")) else []
    grounds = _rows(rule.get("input_grounds"))
    by = {}
    ok = True
    for gnd in grounds:
        name = gnd.get("input")
        if not _written(name) or name in by:
            ok = False
            continue
        by[name] = gnd
        if not (_written(gnd.get("establishes")) and _written(gnd.get("term")) and resolves(_obj(gnd.get("completeness")))):
            ok = False
        if terms is not None and gnd.get("term") not in terms:
            ok = False
        absence = bool(gnd.get("absence"))
        if "coverage" in gnd:
            if not resolves(_obj(gnd.get("coverage"))):
                ok = False
        elif _written(gnd.get("coverage_immaterial")):
            if absence:
                ok = False
        else:
            ok = False
    return ok and set(names) == set(by)


def _promises_share(rule):
    kind = str(rule.get("kind") or "").strip().lower()
    return kind in SHARE_KIND_LABELS or bool(rule.get("bound_columns") or rule.get("branches"))


def _claims_causal(rule):
    return "causal" in (rule.get("claim_types") or [])


def judgment_rule_checks(g, d):

    rules = _rows(d.get("judgment_rules"))
    fixtures = _index(d.get("fixtures"))
    manifest = G3S_MANIFEST
    decision = R_STEP["G1"][1]
    g.use(manifest)
    g.use(decision)
    g.use(R_STEP["G2"][1])
    terms = {row.get("term") for row in _rows((_plain(R_STEP["G2"][1], g) or {}).get("terms")) if _written(row.get("term"))} or None
    meth = _obj((_plain(R_STEP["G3"][1], g) or {}).get("methodology"))
    ceiling = _obj(meth.get("analytical_target")).get("allowed_claim_types") or []
    results = [a.get("result") for a in _rows((_plain(decision, g) or {}).get("actions_per_result"))]
    early = _obj(d.get("early_checks"))
    ids = {"source_gate": _index((_plain(manifest, g) or {}).get("gates")), "fixture": fixtures,
           "early_check": {**_index(early.get("keys")), **_index(early.get("counts"))},
           "premise": _index(meth.get("premises"))}

    def resolves(check):
        return (isinstance(check, dict) and text(check.get("kind")) and text(check.get("id"))
                and check["id"] in ids.get(check["kind"], {}))

    declared = bool(rules) and len(_index(rules)) == len(rules)
    bad_conditions, bad_branches, bad_grounds, bad_assumptions, bad_merges, bad_causal = [], [], [], [], [], []
    causal = False
    for rule in rules:
        rid, kind = rule.get("id"), rule.get("kind")
        conditions = _rows(rule.get("conditions"))
        types, fx = rule.get("claim_types"), rule.get("fixtures")
        declared &= bool(_written(kind)
                         and _written(rule.get("rule")) and _strings(rule.get("inputs"))
                         and _strings(types) and all(t in ceiling for t in types)
                         and conditions and _strings(fx) and all(f in fixtures for f in fx))
        rule_rank = max((_claim_rank(x) for x in types or []), default=-1)
        rule_causal_fallback = False
        if not _input_grounds_ok(rule, resolves, terms):
            bad_grounds.append(rid)
        assumptions = _rows(rule.get("assumptions"))
        if _claims_causal(rule) and not all(_written(_obj(a).get("text")) and _written(_obj(a).get("if_wrong"))
                                            for a in assumptions if assumptions):
            bad_assumptions.append(rid)
        if not assumptions and _claims_causal(rule):
            bad_assumptions.append(rid)
        for cond in conditions:
            fallback = _obj(cond.get("if_fails"))
            check = _obj(cond.get("check"))
            fb_type = fallback.get("claim_type")
            if not (_written(cond.get("id")) and _written(cond.get("condition")) and resolves(check)
                    and _written(fallback.get("conclusion"))
                    and ("claim_type" not in fallback or (fb_type in CLAIM_TYPES and _claim_rank(fb_type) <= rule_rank))):
                bad_conditions.append((rid, cond.get("id")))
            elif _claims_causal(rule) and check["kind"] == "premise" and fallback.get("claim_type") in ("associational", "descriptive"):
                causal = True
                rule_causal_fallback = True
        if _claims_causal(rule) and not rule_causal_fallback:
            bad_causal.append(rid)
        merges = rule.get("merges")
        if merges is not None:
            merge_ok = isinstance(merges, list) and merges
            for entry in merges if isinstance(merges, list) else []:
                entry = entry if isinstance(entry, dict) else {}
                inherited = entry.get("fixtures")
                merge_ok = merge_ok and _written(entry.get("kind")) and _strings(inherited) and all(
                    f in fixtures and f in (fx or []) for f in inherited)
            if not merge_ok:
                bad_merges.append(rid)
        if not _promises_share(rule):
            continue
        for name in ("exact", "bounded", "no_rate"):
            branch = _obj(_obj(rule.get("branches")).get(name))
            if "not_applicable" in branch:
                valid = "fixture" not in branch and _written(branch["not_applicable"]) and resolves(branch.get("check"))
            else:
                fid = branch.get("fixture")
                valid = (text(fid) and fid in fixtures and _branch_answer(g, name, fixtures[fid], rule.get("bound_columns"))
                         and (name == "exact" or branch.get("result") in results))
            if not valid:
                bad_branches.append((rid, name))
    g.add("Judgment rules declared", declared, "design.judgment_rules needs unique ids, a kind label, rule, inputs, claim_types, conditions and fixtures")
    g.add("Judgment rule conditions resolve and state what survives", not bad_conditions,
          f"repair judgment_rules.conditions check and if_fails for {bad_conditions}")
    g.add("Judgment rule inputs are grounded", not bad_grounds,
          f"repair judgment_rules.input_grounds (completeness, coverage, Stage 2 term) for {bad_grounds}")
    g.add("Causal rules name assumptions and what if they are wrong", not bad_assumptions,
          f"repair judgment_rules.assumptions for {bad_assumptions}")
    g.add("Merged rules keep every inherited fixture", not bad_merges,
          f"repair judgment_rules.merges so every fixture of each merged kind still passes for {bad_merges}")
    g.add("Rate rules cover exact, bounded and no-rate results", not bad_branches,
          f"repair judgment_rules.branches, bound_columns, worked answers or Stage 1 result for {bad_branches}")
    g.add("Causal ceiling has a causal rule", "causal" not in ceiling or causal,
          "allowed_claim_types: add the rule or remove causal from the ceiling before lock")
    g.add("Each causal rule has an associational or descriptive fallback", not bad_causal,
          f"repair a premise whose failure leaves an associational or descriptive conclusion for {bad_causal}")


def decision_flip_checks(g, d):
    """Stage 3 change (2026-11-22): hand-checkable fixtures where a plausible mistake flips the decision. The Grok design
    declares `decision_flip_fixtures` [{kind, fixture, flips}] covering every kind in DECISION_FLIP_KINDS
    (a value exactly at the threshold versus just over it, pooled versus per-unit, missing values, duplicate join rows).
    `fixture` names a declared fixture whose worked answer can be checked by hand and `flips` says which decision the
    mistake would change; a kind that cannot arise in this case gives `not_applicable` with a reason instead.
    These fixtures are the known answers G4a checks for R-A, R-B and SQL, even when the three agree with each other."""
    fids = {f.get("id") for f in d.get("fixtures", []) if isinstance(f, dict)} if isinstance(d.get("fixtures"), list) else set()
    df = d.get("decision_flip_fixtures")
    got, bad = set(), []
    for e in df if isinstance(df, list) else []:
        e = e if isinstance(e, dict) else {}
        k = e.get("kind")
        if k not in DECISION_FLIP_KINDS:
            bad.append(f"unknown kind {k!r}")
            continue
        if text(e.get("not_applicable")) and not PLACEHOLDER_RE.search(e["not_applicable"]):
            got.add(k)
        elif e.get("fixture") in fids and text(e.get("flips")):
            got.add(k)
        else:
            bad.append(f"{k}: needs a declared fixture id and `flips`, or `not_applicable` with a reason")
    missing = [k for k in DECISION_FLIP_KINDS if k not in got]
    g.add("Decision-flip fixtures declared", isinstance(df, list) and not missing and not bad,
          "decision_flip_fixtures: [{kind, fixture, flips} | {kind, not_applicable}] for each of " + ", ".join(DECISION_FLIP_KINDS)
          + (f"; missing: {missing}" if missing else "") + (f"; bad: {bad[:4]}" if bad else ""))


def rounding_tolerance_checks(g, d):
    """Stage 4 change (2026-11-22), within the locked numeric boundary policy (control C39: no post hoc widening).
    A tolerance is allowed only on fields where rounding legitimately differs: every tolerance with fields and a non-zero
    width carries `rounding_reason` (why these fields round differently). Every other field, and every key, identifier,
    count and decision field, is compared exactly."""
    tols = []
    for f in d.get("fixtures", []) if isinstance(d.get("fixtures"), list) else []:
        if isinstance(f, dict):
            tols.append((f"fixture {f.get('id')}", f.get("tolerance")))
    rc = d.get("reconciliation")
    for o in rc.get("outputs", []) if isinstance(rc, dict) and isinstance(rc.get("outputs"), list) else []:
        if isinstance(o, dict):
            tols.append((f"output {o.get('name')}", o.get("tolerance")))
    bad = []
    for lab, t in tols:
        if not isinstance(t, dict) or not t.get("fields"):
            continue
        wide = any(isinstance(t.get(k), (int, float)) and not isinstance(t.get(k), bool) and t.get(k) > 0
                   for k in ("absolute_tolerance", "relative_tolerance"))
        if wide and not (text(t.get("rounding_reason")) and not PLACEHOLDER_RE.search(t["rounding_reason"])):
            bad.append(lab)
    g.add("Tolerances only on declared rounding fields", not bad,
          "a non-zero tolerance names its fields and gives `rounding_reason`; all other fields match exactly"
          + (f"; no rounding_reason: {bad}" if bad else ""))


def next_stage_entry_checks(g, root, d):
    """Case02 change A2 (owner rule: a design is not locked until the next stage's entry gates pass on it). Runs the
    G4a/G4b shape checks on the locked fixtures now: each worked answer is compared with itself using the fixture's keys
    and tolerance through the same reconcile.compare that G4a uses, and every tolerance has the shape G4a/G4b read.
    A blank or duplicated key, a missing key column or a bare-number tolerance fails here instead of at Stage 4."""
    fx = d.get("fixtures") if isinstance(d.get("fixtures"), list) else []
    bad = []
    for f in fx:
        f = f if isinstance(f, dict) else {}
        lab = f"fixture {f.get('id')}"
        tol = f.get("tolerance")
        if not _tolerance_shape_ok(tol):
            bad.append(f"{lab}: tolerance must be {{fields: [...], absolute_tolerance, relative_tolerance}}, not {type(tol).__name__}")
            tol = None
        wa = f.get("worked_answer")
        if not ref_current(root, wa):
            bad.append(f"{lab}: worked answer not current")
            continue
        ok, det = reconcile.compare(root, wa, wa, f.get("keys") or [], tol)
        if not ok:
            bad.append(f"{lab}: {det.get('error') or 'self-comparison failed'}")
    rc = d.get("reconciliation")
    outs = rc.get("outputs") if isinstance(rc, dict) and isinstance(rc.get("outputs"), list) else []
    for o in outs:
        o = o if isinstance(o, dict) else {}
        if not _tolerance_shape_ok(o.get("tolerance")):
            bad.append(f"output {o.get('name')}: tolerance must be {{fields: [...], ...}}, not {type(o.get('tolerance')).__name__}")
        keys = o.get("keys")
        if not (isinstance(keys, list) and keys and all(text(k) for k in keys) and len(set(keys)) == len(keys)):
            bad.append(f"output {o.get('name')}: keys must be non-blank and unique")
    g.add("Next-stage entry check (G4a/G4b shape) passes on the locked design", bool(fx) and not bad,
          "each fixture's worked answer compared with itself by G4a's compare, and every tolerance in G4a/G4b's shape"
          + (f"; failed: {bad[:6]}" if bad else ""))


VERSION_IN_NAME = re.compile(r"_v(\d+)\.[A-Za-z0-9]+$")


def _version_number(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if not isinstance(v, str):
        return None
    m = re.search(r"(?:^|[^A-Za-z0-9])v(\d+)\b", v) or re.search(r"\b(\d+)\b", v)
    return int(m.group(1)) if m else None


def design_version_checks(g, s3):
    """Case02 change A7: every versioned docs/stage3 file the locked design names (deliverables, stage_records) carries the
    locked design version; fixture files carry the fixture version when it has a number. Catches a design locked as v04
    whose deliverables still name the v02 files."""
    s3 = s3 if isinstance(s3, dict) else {}
    dv, fv = _version_number(s3.get("design_version")), _version_number(s3.get("fixture_version"))
    paths = [x for x in s3.get("deliverables", []) if isinstance(x, str)] if isinstance(s3.get("deliverables"), list) else []
    sr = s3.get("stage_records")
    paths += [x.get("path") for x in sr if isinstance(x, dict) and isinstance(x.get("path"), str)] if isinstance(sr, list) else []
    wrong = []
    for pth in dict.fromkeys(paths):
        m = VERSION_IN_NAME.search(pth)
        if not m or not pth.startswith("docs/stage3/"):
            continue
        want = fv if "/fixtures/" in pth else dv
        if want is not None and int(m.group(1)) != want:
            wrong.append(f"{pth} (expected v{want:02d})")
    g.add("Locked design names its own version's files", dv is not None and not wrong,
          f"design_version {s3.get('design_version')!r}" + (f"; wrong version: {wrong[:6]}" if wrong else "; every versioned file matches")
          + ("" if dv is not None else "; design_version has no version number"))


VERSIONED_STAGE3_REF = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)*docs/stage3/[\w./-]*?_v(\d+)\.[A-Za-z0-9]+)(?![\w])")
SUPERSEDE_LINE = re.compile(r"supersed|replaced by|replaces\b|history", re.IGNORECASE)


def assembled_files(root, s3, d):
    """Project paths of the assembled design package: the locked design's deliverables and stage_records, the
    review_subjects of GROK_DESIGN (the pin's design file), and the two design receipts themselves."""
    s3 = s3 if isinstance(s3, dict) else {}
    d = d if isinstance(d, dict) else {}
    out = [R_STEP["G3"][1], GROK_DESIGN]
    for x in s3.get("deliverables") or [] if isinstance(s3.get("deliverables"), list) else []:
        p = x if isinstance(x, str) else (x.get("path") if isinstance(x, dict) else None)
        if text(p):
            out.append(p)
    for x in s3.get("stage_records") or [] if isinstance(s3.get("stage_records"), list) else []:
        if isinstance(x, dict) and text(x.get("path")):
            out.append(x["path"])
    out += [x for x in d.get("review_subjects") or [] if text(x)] if isinstance(d.get("review_subjects"), list) else []
    return list(dict.fromkeys(out))


def assembled_version_checks(g, root, s3, d):
    """Slimming review change 8 (case02 FR-01: the assembled deliverables still named the v02 design files after the
    design was locked at a later version; the Risk Reviewer caught it, G3 did not). Every versioned docs/stage3 path
    named INSIDE an assembled design file (deliverables, stage records, review subjects, the design receipts) carries the
    locked design version (fixture files: the fixture version). rc2 review M8: a path may name an older version only with
    an explicit marker right before it ("history: <path>", "superseded: <path>", "[historical] <path>"); a word such as
    "superseded" elsewhere on the line no longer exempts it. The file-name check of case02 change A7 stays as it is."""
    s3 = s3 if isinstance(s3, dict) else {}
    dv, fv = _version_number(s3.get("design_version")), _version_number(s3.get("fixture_version"))
    wrong, unreadable = [], []
    for rel in assembled_files(root, s3, d):
        full = safe_rel(root, rel)
        if full is None or not os.path.isfile(full):
            unreadable.append(rel)
            continue
        try:
            with open(full, "r", encoding="utf-8") as fh:
                body = fh.read()
        except UnicodeDecodeError:
            continue   # binary files name no paths
        g.use(rel)
        for line in body.splitlines():
            for m in VERSIONED_STAGE3_REF.finditer(line):
                if PKG._marked_historical(line, m.start(1)):
                    continue        # rc2 review M8: only an explicit marker right before the path, never a whole line
                want = fv if "/fixtures/" in m.group(1) else dv
                if want is not None and int(m.group(2)) != want:
                    wrong.append(f"{rel} names {m.group(1)} (locked v{want:02d})")
    g.add("Assembled design files name the locked design version", dv is not None and not wrong and not unreadable,
          f"design_version {s3.get('design_version')!r}"
          + (f"; older/other version named: {sorted(set(wrong))[:6]}" if wrong else "")
          + (f"; assembled file missing: {unreadable[:4]}" if unreadable else "")
          + ("" if dv is not None else "; design_version has no version number")
          + ("" if wrong or unreadable or dv is None else "; every versioned docs/stage3 path inside the package matches"))


def stale_nested_refs(root, stage):
    """Case02 change A10. [(send id, attachment, nested path, cited sha256)] for every {path, sha256} reference inside a
    JSON attachment of a send in artifacts/operations/<stage>.json that no longer matches the current file, and that is
    not resolved by an H1 historical-send record (artifacts/operations/<stage>.historical.json naming the send, whose
    supersession record maps the path in superseded_inputs to a current archived copy with the cited hash)."""
    ops = _plain_at(root, f"artifacts/operations/{stage}.json")
    sends = ops.get("sends") if isinstance(ops, dict) and isinstance(ops.get("sends"), list) else []
    hist = _plain_at(root, f"artifacts/operations/{stage}.historical.json")
    hmap = {}
    for e in (hist.get("historical_sends") if isinstance(hist, dict) and isinstance(hist.get("historical_sends"), list) else []):
        if isinstance(e, dict) and ref_current(root, e.get("supersession")):
            rec = _plain_at(root, e["supersession"]["path"]) or {}
            named = rec.get("historical_sent_fail") == e.get("send_id") or e.get("send_id") in (rec.get("historical_sends") or [])
            si = rec.get("superseded_inputs") if isinstance(rec.get("superseded_inputs"), dict) else {}
            if named:
                hmap[e.get("send_id")] = si
    out = []
    for snd in sends:
        if not isinstance(snd, dict):
            continue
        for att in snd.get("attachments") or []:
            if not (isinstance(att, dict) and text(att.get("path")) and att["path"].lower().endswith(".json") and ref_current(root, att)):
                continue
            obj = _plain_at(root, att["path"])
            for ref in guards.nested_refs(obj):
                cited = str(ref.get("sha256")).lower()
                if ref_current(root, ref):
                    continue
                arch = hmap.get(snd.get("id"), {}).get(ref.get("path"))
                if isinstance(arch, dict) and str(arch.get("sha256", "")).lower() == cited and ref_current(root, arch):
                    continue
                out.append((snd.get("id"), att["path"], ref.get("path"), cited))
    return out


def stale_nested_ref_checks(g, root, stage):
    stale = stale_nested_refs(root, stage)
    g.add(f"No stale nested references in the {stage} sends", not stale,
          "every {path, sha256} cited inside a sent JSON attachment is current, or the send is declared historical (H1) with an "
          "archived copy of the cited bytes" + (f"; stale: {[f'{a} -> {c} ({b})' for a, b, c, _ in stale[:5]]}" if stale else ""))


def design_lock_guards(g, rels):
    """Lessons L11/L12 (gates/guards.py): no template placeholder reference anywhere in the design files or the JSON files
    they reference, and no blanket ban on labeled descriptive rates."""
    rels = list(dict.fromkeys(r for r in rels if text(r)))
    hits = guards.placeholder_refs(g.root, rels)
    g.add("No template placeholder references in the design", not hits,
          (guards.describe(hits) + " -- " + guards.TEMPLATE_HINT) if hits else "none")
    bans = []
    for rel in rels:
        body = _read_text(g.root, rel)
        if body is None:
            continue
        if rel.lower().endswith(".json"):
            obj = _plain(rel, g)
            body = "\n".join(guards.text_strings(obj, skip_keys=guards.EXPOSURE_KEYS)) if obj is not None else body
        bans += [f"{rel}: {h}" for h in guards.rate_ban_hits(body)]
    g.add("Descriptive rates not banned", not bans,
          "labeled descriptive (associational) rates and differences are allowed and expected; restrict causal wording "
          "instead of banning rates" + (f"; ban found: {bans[:4]}" if bans else ""))


def _g3s_sql_paths(root):
    from gates.common import load_json_strict
    full = safe_rel(root, G3S_MANIFEST)
    m, err = load_json_strict(full) if full else (None, "x")
    if err or not isinstance(m, dict) or not isinstance(m.get("gates"), list):
        return []
    return [x["sql"]["path"] for x in m["gates"] if isinstance(x, dict) and isinstance(x.get("sql"), dict) and text(x["sql"].get("path"))]


# ------------------------------------------------------------------------------------------------ G4 helpers
def _design_and_outputs(g):
    d = g.load(GROK_DESIGN, "Grok design") or {}
    o = g.load(OUTPUTS, "Stage 4 outputs record") or {}
    ok3, det3, _ = gate_record_current(g.root, "G3")
    g.add("G3 PASS and current (design locked)", ok3, det3)
    bad3 = [f"{n}: {d}" for n, ok, d in TL.validate(g.root, "3") if not ok]
    g.add("Stage 3 technical lock valid", not bad3, f"{bad3[:3]}" if bad3 else "valid; bound evidence current")
    snapshot_binding_checks(g, g.root, o)
    return d, o


def _impl_ref(g, o, section, impl, name):
    r = (((o.get(section) or {}).get(impl) or {}).get(name)) if isinstance(o.get(section), dict) else None
    if isinstance(r, dict) and text(r.get("path")):
        g.use(r["path"])
    return r


# ------------------------------------------------------------------------------------------------ G4a fixtures
def g4a(root):
    g = Gate("G4a", root)
    d, o = _design_and_outputs(g)
    fx = d.get("fixtures") if isinstance(d.get("fixtures"), list) else []
    g.add("Fixtures declared", bool(fx), "design fixtures")
    declared = {f.get("id") for f in fx if isinstance(f, dict)}
    for impl in IMPLS:
        got = set(((o.get("fixtures") or {}).get(impl) or {}).keys()) if isinstance(o.get("fixtures"), dict) else set()
        g.add(f"{impl}: fixture outputs match the declared set", got == declared, f"missing {sorted(declared - got)}; extra {sorted(got - declared)}")
    reports = []
    for f in fx:
        f = f if isinstance(f, dict) else {}
        wa = f.get("worked_answer")
        for impl in IMPLS:
            r = _impl_ref(g, o, "fixtures", impl, f.get("id"))
            lab = f"Fixture {f.get('id')} {impl}"
            if not (ref_current(root, r) and ref_current(root, wa)):
                g.add(f"{lab} matches worked answer", False, "output and worked answer must be current {path, sha256}")
                continue
            ok, det = reconcile.compare(root, r, wa, f.get("keys") or [], f.get("tolerance"))
            reports.append({"fixture": f.get("id"), "impl": impl, "match": ok, **det})
            g.add(f"{lab} matches worked answer", ok, f"mismatches={det.get('mismatch_count')}; {det.get('error', '')}".strip("; "))
    g.extra["comparisons"] = reports
    return g.result()


# ------------------------------------------------------------------------------------------------ G4b reconciliation
def g4b(root):
    g = Gate("G4b", root)
    d, o = _design_and_outputs(g)
    oka, deta, _ = gate_record_current(root, "G4a")
    g.add("G4a PASS and current", oka, deta)
    outs = (d.get("reconciliation") or {}).get("outputs") if isinstance(d.get("reconciliation"), dict) else None
    outs = outs if isinstance(outs, list) else []
    g.add("Reconciliation outputs declared", bool(outs), "design reconciliation.outputs")
    declared = {x.get("name") for x in outs if isinstance(x, dict)}
    for impl in IMPLS:
        got = set(((o.get("outputs") or {}).get(impl) or {}).keys()) if isinstance(o.get("outputs"), dict) else set()
        g.add(f"{impl}: outputs match the declared set", got == declared, f"missing {sorted(declared - got)}; extra {sorted(got - declared)}")
    total, reports = 0, []
    for x in outs:
        x = x if isinstance(x, dict) else {}
        refs = {impl: _impl_ref(g, o, "outputs", impl, x.get("name")) for impl in IMPLS}
        for a, b in (("ra", "rb"), ("ra", "sql"), ("rb", "sql")):
            lab = f"{x.get('name')}: {a} vs {b}"
            if not (ref_current(root, refs[a]) and ref_current(root, refs[b])):
                g.add(f"{lab} exact match", False, "both outputs must be current {path, sha256} (frozen)")
                total += 1
                continue
            ok, det = reconcile.compare(root, refs[a], refs[b], x.get("keys") or [], x.get("tolerance"))
            n = det.get("mismatch_count", 1 if not ok else 0) or (0 if ok else 1)
            total += n
            reports.append({"output": x.get("name"), "pair": [a, b], "match": ok, **det})
            tol = " (design tolerance on " + ", ".join(det.get("tolerance_fields") or []) + ")" if det.get("tolerance_fields") else " (full-field exact)"
            g.add(f"{lab} exact match", ok, f"mismatches={det.get('mismatch_count')}{tol} {det.get('error', '')}".strip())
    g.add("Mismatch count 0", total == 0, f"{total} mismatches")
    g.extra["mismatch_count"] = total
    g.extra["comparisons"] = reports
    repair.cap_checks(g, gates_scope={"G4a", "G4b"})
    return g.result()


# ------------------------------------------------------------------------------------------------ G4c post-reconciliation review
def g4c(root):
    g = Gate("G4c", root)
    g4c_core_checks(g)
    return g.result()


def g4c_core_checks(g):
    """Every G4c check (shared with gates.readiness at Stage 4)."""
    root = g.root
    okb, detb, refb = gate_record_current(root, "G4b")
    g.add("G4b PASS and current", okb, detb)
    o = _plain(OUTPUTS, g) or {}
    files = ["artifacts/gates/G4b.json"]
    for impl in IMPLS:
        for r in ((o.get("outputs") or {}).get(impl) or {}).values() if isinstance(o.get("outputs"), dict) else []:
            if isinstance(r, dict) and text(r.get("path")):
                files.append(r["path"])
    corr = corrections_checks(g, root)
    review_checks(g, "artifacts/stage4/reviews/risk_reviewer_g4c.json", "risk_reviewer", files + corr, "Risk Reviewer post-reconciliation")
    # FIX_PLAN_v01 item 6: decision fit (same rule; no owner hold suppressed). Through readiness it blocks the Stage 4 lock.
    DF.stage4_checks(g, _plain(GROK_DESIGN, g) or {}, o)


CORRECTIONS = "artifacts/stage4/corrections.json"


def corrections_checks(g, root):
    """Case02 change 4: a builder never unlocks and re-freezes a file. A correction to its own file before send is logged in
    artifacts/stage4/corrections.json {corrections[{id, path, old_path?, old_sha256, new_sha256, author_role, reason, logged_at}]};
    `path` is the corrected (new) version and its current hash is new_sha256 (old_path names the earlier version when it differs), and the log is a subject of the G4c review. Returns extra review subjects."""
    full = safe_rel(root, CORRECTIONS)
    if full is None or not os.path.exists(full):
        g.add("Builder corrections logged", True, "no corrections logged")
        return []
    c = g.load(CORRECTIONS, "Builder corrections log") or {}
    es = c.get("corrections")
    bad = []
    for e in es if isinstance(es, list) else []:
        e = e if isinstance(e, dict) else {}
        well = (all(text(e.get(k)) for k in ("id", "path", "author_role", "reason", "logged_at"))
                and all(isinstance(e.get(k), str) and re.fullmatch(r"[0-9a-f]{64}", e[k].lower() or "") for k in ("old_sha256", "new_sha256"))
                and e.get("old_sha256", "").lower() != e.get("new_sha256", "").lower())
        if not (well and ref_current(root, {"path": e.get("path"), "sha256": e.get("new_sha256")})):
            bad.append(e.get("id"))
    g.add("Builder corrections logged", isinstance(es, list) and bool(es) and not bad,
          "corrections: [{id, path (new version), old_path (optional), old_sha256, new_sha256 (= current file at path), author_role, reason, logged_at}]"
          + (f"; malformed or not current: {bad}" if bad else ""))
    return [CORRECTIONS]


# ------------------------------------------------------------------------------------------------ G4d release
LOWER = ("G1", "G2", "G2F", "G3S", "G3K", "G3", "G4a", "G4b", "G4c")
RUN_STATE = "artifacts/procedure/run_state.json"
WG_REPORT = "artifacts/workflow_gate_status.json"


def g4d(root):
    g = Gate("G4d", root)
    for gid in LOWER:
        ok, det, ref = gate_record_current(root, gid)
        g.add(f"{gid} PASS and current", ok, det)
        if ref:
            g.inputs.append(ref)
    repair.cap_checks(g)
    # Change 15c: a later PASS supersedes an earlier FAIL receipt; no stale FAIL receipt is left current at close.
    from gates import stage4_receipts
    stage4_receipts.checks(g)
    r_stage_checks(g, "execution")
    # If the R Procedure Gate already recorded its Workflow Gate report (R `complete execution`), never overwrite it:
    # recompute every check without writing and require the recorded report to be unchanged.
    st = _plain(RUN_STATE, g)
    wgr = st.get("workflow_gate") if isinstance(st, dict) else None
    r_recorded = isinstance(wgr, dict) and text(wgr.get("report_sha256"))
    status, report, checks = WG.run(root, write=not r_recorded)
    cur = g.use(WG_REPORT)
    if r_recorded:
        g.add("R-recorded Workflow Gate report unchanged", cur["sha256"] == str(wgr.get("report_sha256")).lower(),
              "artifacts/workflow_gate_status.json must still have the hash the R Procedure Gate recorded")
    if report is None:
        g.add("R Workflow Gate (python port) ran", False, "the R workflow gate halts on this input")
    else:
        g.extend(checks or [], "Workflow Gate: ")
        g.add("Workflow Gate PASS", report.get("result") == "PASS" and status == 0, f"result={report.get('result')}")
    return g.result()




# ------------------------------------------------------------------------------------------------ G5 claims
CLAIMS = "artifacts/stage5_claims.json"
CLAIM_TYPES = ("descriptive", "associational", "predictive", "causal", "recommendation")
NUM_RE = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?%?(?![\w])")
SEALED_GATES = LOWER + ("G4d",)


def _num(tok):
    t = tok.replace(",", "").rstrip("%").lstrip("+")
    try:
        return str(Decimal(t).normalize()) if t not in ("", "-") else None
    except InvalidOperation:
        return None


def numbers_in(s):
    return {n for n in (_num(m.group(0)) for m in NUM_RE.finditer(s)) if n is not None}


def evidence_numbers(rel, body):
    """Numbers in an evidence file. CSV/TSV files are read cell by cell (lesson L15: a whole row such as `x,6,3,0.5`
    otherwise reads as one comma-grouped number and no cell value can be traced)."""
    if not isinstance(body, str):
        return set()
    low = str(rel or "").lower()
    if low.endswith((".csv", ".tsv")):
        out = set()
        for row in csv.reader(io.StringIO(body), delimiter="\t" if low.endswith(".tsv") else ","):
            for cell in row:
                out |= numbers_in(cell)
        return out
    return numbers_in(body)


def _read_text(root, rel):
    full = safe_rel(root, rel)
    try:
        with open(full, "rb") as fh:
            return fh.read().decode("utf-8")
    except (OSError, TypeError, UnicodeDecodeError):
        return None


def sealed_evidence(root):
    """{path: sha256} of every input of a current PASS gate record G1..G4d, plus those gate records themselves."""
    out = {}
    for gid in SEALED_GATES:
        ok, _, ref = gate_record_current(root, gid)
        if not ok:
            continue
        out[ref["path"]] = ref["sha256"]
        from gates.common import load_json_strict
        rec, _ = load_json_strict(os.path.join(root, ref["path"]))
        for i in (rec if isinstance(rec, dict) else {}).get("inputs", []):
            if isinstance(i, dict) and text(i.get("path")) and isinstance(i.get("sha256"), str):
                out[i["path"]] = i["sha256"].lower()
    return out


def g5(root):
    g = Gate("G5", root)
    TL.gate_checks(g, "4")
    r5 = r_stage_checks(g, "finish")
    ok4, det4, _ = gate_record_current(root, "G4d")
    g.add("G4d PASS and current (release)", ok4, det4)
    c = g.load(CLAIMS, "Claims ledger") or {}
    dl = c.get("deliverables")
    dl = dl if isinstance(dl, list) else []
    dpaths = [d.get("path") for d in dl if isinstance(d, dict)]
    g.add("Deliverables declared and current", bool(dl) and all(ref_current(root, d) for d in dl) and len(set(dpaths)) == len(dpaths),
          "deliverables: [{path, sha256}] current, no duplicates")
    for pth in dpaths:
        if text(pth):
            g.use(pth)
    r_dl = M.dollar(r5, "deliverables") if M.is_list(r5) else None
    r_dl = [x for x in (r_dl if isinstance(r_dl, list) else [r_dl] if isinstance(r_dl, str) else []) if isinstance(x, str)]
    g.add("Deliverables equal the R finish receipt", bool(r_dl) and set(r_dl) == set(dpaths),
          f"R receipt {sorted(r_dl)}; claims ledger {sorted(p for p in dpaths if text(p))}")
    claim_checks(g, root, c, dpaths)
    finish_content_checks(g, root, dpaths)
    ap5 = _plain(FINISH_APPROVAL, g)
    if ap5 is not None:
        g.use(FINISH_APPROVAL)
    comps = companion_checks(g, root, c, approval=ap5)
    status_word_checks(g, root, [pth for pth in dpaths if text(pth)] + comps)
    stale_nested_ref_checks(g, root, "finish")
    finish_order_checks(g, root, c, ap5 or {}, comps)
    _use_capture(g, ap5)
    AP.owner_approval_checks(g, root, ap5 or {}, "5", "Owner finish approval")
    subj = [CLAIMS] + [pth for pth in dpaths if text(pth)] + comps
    review_checks(g, S5_REVIEWS[0], "second_designer", subj, "Second Designer inference")
    review_checks(g, S5_REVIEWS[1], "risk_reviewer", subj, "Risk Reviewer numbers")
    review_cost_checks(g, "5")
    stage5_review_shape_checks(g, root)
    repair.cap_checks(g)
    return g.result()


def _ts(value):
    """An ISO 8601 timestamp with Z or a UTC offset as an aware datetime, else None."""
    if not isinstance(value, str) or not TIMESTAMP_RE.match(value):
        return None
    try:
        return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def finish_completed_at(root):
    """When the R procedure gate completed the finish step (run_state completed_steps.finish.completed_at_utc), or None."""
    st = _plain_at(root, RUN_STATE) or {}
    steps = st.get("completed_steps") if isinstance(st.get("completed_steps"), dict) else {}
    fin = steps.get("finish") if isinstance(steps.get("finish"), dict) else {}
    return _ts(fin.get("completed_at_utc"))


def exact_approval_ok(root, c, ap, comps=()):
    """The owner's finish approval covers the exact current claims ledger, deliverables and companions."""
    cdl = {d.get("path"): str(d.get("sha256")).lower() for d in (c or {}).get("deliverables", []) if isinstance(d, dict)}
    adl = {d.get("path"): str(d.get("sha256")).lower() for d in ap.get("deliverables", []) if isinstance(d, dict)} \
        if isinstance(ap.get("deliverables"), list) else {}
    cur_claims = ref_of(root, CLAIMS)["sha256"]
    return (approval_ok(ap) and cur_claims is not None and str(ap.get("claims_sha256", "")).lower() == cur_claims
            and bool(adl) and adl == cdl and all(ref_current(root, {"path": k, "sha256": v}) for k, v in adl.items())
            and all(ref_current(root, ref_of(root, p)) for p in comps))


def finish_order_checks(g, root, c, ap, comps):
    """Repair round 2: G5 enforces the documented finish order up to itself: the owner approves the exact finish package,
    then the R procedure gate completes the finish step, then G5 runs (G6 checks the rest)."""
    g.add("Owner approved the exact finish package before G5", exact_approval_ok(root, c, ap, comps),
          "stage5_owner_approval.json claims_sha256 and deliverables equal the current claims ledger and files")
    # run_state is read, not recorded as a G5 input: R finalization updates it after G5 by design (G6 records it)
    done, appr = finish_completed_at(root), _ts(ap.get("approval_timestamp"))
    now = datetime.datetime.now(datetime.timezone.utc)
    g.add("R finish step completed after the owner approval", done is not None and appr is not None and appr <= done,
          f"run_state completed_steps.finish.completed_at_utc {done} must exist and not precede approval_timestamp {appr}")
    g.add("R finish step completed before G5", done is not None and done <= now,
          f"run_state completed_steps.finish.completed_at_utc {done} must not be later than this G5 run ({now:%Y-%m-%dT%H:%M:%SZ})")



def decision_rule_checks(g, d):
    """Stage 3 locks how each judgment branch maps to a Stage 1 action, before results are seen."""
    rule = _obj(d.get("decision_rule"))
    g.use(R_STEP["G1"][1])
    apr = _rows((_plain(R_STEP["G1"][1], g) or {}).get("actions_per_result"))
    options = [r.get("action") for r in apr]
    result_action = {r.get("result"): r.get("action") for r in apr}
    branches = _obj(rule.get("branches"))
    share_rules = [r for r in _rows(d.get("judgment_rules")) if _promises_share(r)]
    needed = ("exact", "bounded", "no_rate") if share_rules else ()
    agrees = True
    for jr in share_rules:
        for name in needed:
            res = _obj(_obj(jr.get("branches")).get(name)).get("result")
            if res in result_action and branches.get(name) not in (None, result_action[res]):
                agrees = False
    ok = (_written(rule.get("id")) and rule.get("fallback") in options and bool(branches)
          and "gap" not in branches
          and all(_written(k) and v in options for k, v in branches.items())
          and all(name in branches for name in needed)
          and agrees)
    g.add("Decision rule maps each judgment branch to a locked action", ok,
          "design.decision_rule needs an id, a fallback in the Stage 1 actions, and branches mapping to those actions"
          + ("; a population share needs exact, bounded and no_rate branches that match the Stage 1 result" if share_rules else "")
          + "; reserve the name gap")


def recommendation_trace_checks(g, claim, ledger, meth, sealed):
    label = f"Claim {claim.get('id')}"
    lex = _obj(meth.get("operational")).get("action_lexicon") or []
    hit = text(claim.get("quote")) and M.m_words(claim["quote"], lex)
    recommendation = claim.get("type") == "recommendation"
    g.add(f"{label} action wording typed recommendation", not hit or recommendation,
          f"{label}.type: action wording in quote requires recommendation")
    if not (hit or recommendation):
        return
    trace = _obj(claim.get("trace"))
    stage1 = R_STEP["G1"][1]
    for path in (stage1, GROK_DESIGN):
        g.use(path)
    decision = _plain(stage1, g) or {}
    options = [r.get("action") for r in _rows(decision.get("actions_per_result"))]
    obj = _obj(trace.get("objective")).get("quote")
    objective_ok = _written(obj) and obj in (_read_text(g.root, stage1) or "")
    if _written(obj) and not objective_ok:
        for stage in ("1", "2"):
            conv = SH.conversation_checks(g, stage)
            if conv and any(SH._authorized(conv, s) and SH._in(s.get("quote"), conv.bodies.get(s.get("capture")))
                            and obj in s["quote"] for s in conv.statements.values()):
                objective_ok = True
                break
    action = trace.get("action")
    limits = trace.get("limits")
    limits_ok = _strings(limits, empty=True) and all(v in decision.get("limits", []) for v in limits)
    locked_rule = _obj((_plain(GROK_DESIGN, g) or {}).get("decision_rule"))
    selectable = {locked_rule.get("fallback"), *(_obj(locked_rule.get("branches")).values())}
    g.add(f"{label} trace uses locked options", objective_ok and limits_ok and action in options
          and all(trace.get(k) in options and trace[k] != action and trace[k] in selectable
                  for k in ("alternative", "if_condition_fails"))
          and _written(trace.get("alternative_why")), f"{label}.trace: repair objective.quote, action, alternative, alternative_why, if_condition_fails or limits")
    design = _plain(GROK_DESIGN, g) or {}
    locked = _obj(design.get("decision_rule"))
    applied = trace.get("applied_branch")
    gap = _written(trace.get("gap"))
    findings = trace.get("findings") if isinstance(trace.get("findings"), list) else []
    cond_status = _obj(trace.get("condition")).get("status")
    if gap or applied == "gap":
        applies = (trace.get("decision_rule_ref") == locked.get("id") and applied == "gap" and gap
                   and action == locked.get("fallback")
                   and _written(trace.get("gap_finding")) and trace.get("gap_finding") in findings)
        repair = f"{label}.trace: record the gap, cite a finding in the trace, and take the decision_rule fallback; do not improvise"
    elif cond_status == "uncertain" and "uncertain" not in _obj(locked.get("branches")):
        applies = (trace.get("decision_rule_ref") == locked.get("id") and action == locked.get("fallback"))
        repair = f"{label}.trace: an uncertain condition takes the decision_rule fallback unless the rule names an uncertain branch"
    else:
        selected = _obj(locked.get("branches")).get(applied)
        applies = (trace.get("decision_rule_ref") == locked.get("id") and applied in _obj(locked.get("branches"))
                   and applied != "gap" and action == selected)
        repair = f"{label}.trace: decision_rule_ref and applied_branch must select the locked action"
    g.add(f"{label} applies the locked decision rule", applies, repair)
    rules = _index((_plain(GROK_DESIGN, g) or {}).get("judgment_rules"))
    ok, _, ref, rec = gate_record_read(g.root, "G4b")
    if ok:
        g.use(ref["path"])
    inputs = _index(rec.get("inputs"), "path") if ok else {}
    findings = trace.get("findings")
    valid = _strings(findings)
    for fid in findings if valid else []:
        finding = ledger.get(fid, {})
        rid = finding.get("rule")
        rule = rules.get(rid, {}) if text(rid) else {}
        valid &= bool(finding.get("type") != "recommendation" and finding.get("type") in (rule.get("claim_types") or [])
                      and any(text(e.get("path")) and e["path"] in inputs and inputs[e["path"]]["sha256"] == e.get("sha256")
                              for e in _rows(finding.get("evidence"))))
    g.add(f"{label} findings resolve to rules and Stage 4 evidence", valid,
          f"{label}.trace.findings: cite ledger findings with an allowed rule type and evidence from the current G4b inputs")
    cond = _obj(trace.get("condition"))
    statement, evidence = cond.get("statement"), _rows(cond.get("evidence"))
    nums = numbers_in(" ".join(limits)) if limits_ok else set()
    valid = bool(evidence) and _written(statement)
    for e in evidence:
        if not ref_current(g.root, e) or sealed.get(e["path"]) != e["sha256"].lower():
            valid = False
            continue
        path = e["path"]
        g.use(path)
        nums |= evidence_numbers(path, _read_text(g.root, path))
    derived = cond.get("derived", [])
    valid &= isinstance(derived, list)
    for der in _rows(derived):
        value = _num(str(der.get("value", "")))
        if value is None or not _written(der.get("basis")):
            valid = False
        nums.add(value)
    g.add(f"{label} condition backed by sealed evidence", valid and cond.get("status") in ("met", "uncertain")
          and numbers_in(statement) <= nums, f"{label}.trace.condition: "
          + ("recommend if_condition_fails and trace its own condition" if cond.get("status") == "not_met"
             else "state met or uncertain and trace each number to sealed evidence, derived or cited limits"))


def claim_checks(g, root, c, dpaths):
    """The G5 claim checks, shared by G5 and the G5P precheck so that a precheck mirrors G5 exactly."""
    g.use(R_STEP["G3"][1])
    s3 = _plain(R_STEP["G3"][1], g) or {}
    allowed = ((s3.get("methodology") or {}).get("analytical_target") or {}).get("allowed_claim_types") if isinstance(s3.get("methodology"), dict) else None
    allowed = [a for a in allowed if a in CLAIM_TYPES] if isinstance(allowed, list) and allowed else list(CLAIM_TYPES)
    claims = c.get("claims")
    claims = claims if isinstance(claims, list) else []
    ids = [x.get("id") for x in claims if isinstance(x, dict)]
    g.add("Claims listed", bool(claims) and len(ids) == len(claims) and all(text(i) for i in ids) and len(set(ids)) == len(ids),
          "claims: non-empty list with unique ids (every material claim in the deliverables)")
    sealed = sealed_evidence(root)
    texts = {pth: _read_text(root, pth) for pth in dpaths if text(pth)}
    ledger = _index(claims)
    covered = set()
    for x in claims:
        x = x if isinstance(x, dict) else {}
        lab = f"Claim {x.get('id')}"
        g.add(f"{lab} type within the claim ceiling", x.get("type") in allowed, f"type in {allowed} (locked design)")
        recommendation_trace_checks(g, x, ledger, _obj(s3.get("methodology")), sealed)
        q, dv = x.get("quote"), x.get("deliverable")
        g.add(f"{lab} deliverable listed in deliverables", text(dv) and dv in dpaths,
              f"claim deliverable {dv!r} must be one of the ledger deliverables {sorted(p for p in dpaths if text(p))}; when the report "
              "path changes, update every claim's deliverable field, not only the deliverables list")
        if guards.states_rate(q):
            g.add(f"{lab} rate labeled descriptive", guards.rate_claim_labeled(x),
                  "a rate or difference is reported as descriptive/associational, not causal: say so in `label` or the quote")
        in_dl = text(q) and dv in texts and texts[dv] is not None and q in texts[dv]
        g.add(f"{lab} quoted verbatim from a deliverable", in_dl, "quote must appear verbatim in the named deliverable")
        if in_dl:
            covered.add(dv)
        ev = x.get("evidence")
        ev = ev if isinstance(ev, list) else []
        not_sealed = [e.get("path") if isinstance(e, dict) else e for e in ev
                      if not (isinstance(e, dict) and ref_current(root, e) and sealed.get(e.get("path")) == str(e.get("sha256")).lower())]
        g.add(f"{lab} tied to sealed evidence", bool(ev) and not not_sealed,
              "evidence: [{path, sha256}] each an input of a current PASS gate record G1-G4d (or that record)"
              + (f"; not sealed or not current: {not_sealed}" if not_sealed else ""))
        for e in ev:
            if isinstance(e, dict) and text(e.get("path")):
                g.use(e["path"])
        ev_nums = set()
        for e in ev:
            t = _read_text(root, e.get("path")) if isinstance(e, dict) and text(e.get("path")) else None
            ev_nums |= evidence_numbers(e.get("path"), t) if t else set()
        der = x.get("derived", [])
        der = der if isinstance(der, list) else []
        der_ok = all(isinstance(d, dict) and _num(str(d.get("value", ""))) is not None and text(d.get("basis")) for d in der)
        der_vals = {_num(str(d.get("value"))) for d in der if isinstance(d, dict)} if der_ok else set()
        loose = sorted(numbers_in(q) - ev_nums - der_vals) if text(q) else []
        g.add(f"{lab} every number traced", der_ok and not loose,
              "each number in the quote appears in its evidence (CSV evidence is read cell by cell) or is listed under derived "
              "[{value (a numeral), basis}]" + (f"; untraced: {loose}" if loose else "") + ("" if der_ok else "; derived entries malformed"))
    uncovered = [pth for pth in dpaths if text(pth) and pth not in covered]
    g.add("Every deliverable carries a recorded claim", bool(dpaths) and not uncovered, f"no claim quoted from: {uncovered}" if uncovered else "ok")


def _lines(root, dpaths):
    out = []
    for pth in dpaths:
        t = _read_text(root, pth) if text(pth) else None
        out += [(pth, ln) for ln in (t or "").splitlines()]
    return out


def _decision_rows(root, do):
    o = _plain_at(root, OUTPUTS) or {}
    impl = do.get("impl", "ra") if isinstance(do, dict) else "ra"
    ref = (((o.get("outputs") or {}).get(impl) or {}).get(do.get("output")) if isinstance(o.get("outputs"), dict) else None) or {}
    body = _read_text(root, ref.get("path")) if isinstance(ref, dict) and text(ref.get("path")) else None
    if body is None:
        return None
    return list(csv.DictReader(io.StringIO(body)))


def finish_content_checks(g, root, dpaths):
    """Case02 changes 7 and 8 on the Stage 5 deliverables (shared by G5 and G5P)."""
    d = _plain(GROK_DESIGN, g) or {}
    lines = _lines(root, dpaths)
    th = d.get("decision_thresholds") if isinstance(d.get("decision_thresholds"), list) else []
    missing = []
    for t in th:
        if not isinstance(t, dict):
            continue
        tid, val = str(t.get("id", "")), threshold_value(t)
        idre = re.compile(r"(?<![\w-])" + re.escape(tid) + r"(?![\w-])")
        if not any(idre.search(ln) and val in numbers_in(ln) for _, ln in lines):
            missing.append(tid)
    g.add("Decision thresholds stated numerically", bool(th) and not missing,
          "each decision_thresholds entry of the Grok design appears in a deliverable as its number and its id on the same line"
          + (f"; not stated: {missing}" if missing else "") + ("" if th else "; the design declares no decision_thresholds"))
    oh = d.get("owner_holds")
    if not isinstance(oh, dict):
        g.add("Owner hold reported beside the rule's action", True, "no owner hold in the design")
        return
    do = oh.get("decision_output") or {}
    rows = _decision_rows(root, do)
    if rows is None:
        g.add("Owner hold reported beside the rule's action", False, f"decision output {do.get('output')!r} not readable from {OUTPUTS}")
        return
    hold_ids = [h.get("id") for h in oh.get("holds", []) if isinstance(h, dict) and text(h.get("id"))]
    held = [r for r in rows if r.get(do.get("final_action_field")) in (do.get("hold_values") or [])]
    bad = []
    for r in held:
        acts = [r.get(f) for f in do.get("rule_action_fields") or [] if text(r.get(f))]
        ok = bool(acts) and any(all(a in ln for a in acts) and any(h in ln for h in hold_ids) for _, ln in lines)
        if not ok:
            bad.append(acts)
    g.add("Owner hold reported beside the rule's action", not bad,
          ("no hold triggered" if not held else "a triggered owner hold is reported on the same line as the action the stated rule "
           "decides (rule action values and the hold id); the hold stays with the owner, the rule's action is never withheld")
          + (f"; rule action not reported beside the hold: {bad}" if bad else ""))


S5_REVIEWS = ("artifacts/stage5/reviews/second_designer_inference.json", "artifacts/stage5/reviews/risk_reviewer_numbers.json")
G4C_REVIEW = "artifacts/stage4/reviews/risk_reviewer_g4c.json"
COMPANION_IN_APPROVAL = re.compile(r"\bcompanion\s+(?:file\s+)?(\S+?)\s+sha256[ =:]*([0-9a-fA-F]{64})\b")


def declared_companions(c, approval):
    """Companion files of the finish package (case02 change A5): `companions: [{path, sha256}]` in the claims ledger or the
    owner finish approval, or a `companion <path> sha256 <hash>` phrase in the approval text. Returns {path: sha256}."""
    out = {}
    for src in (c, approval):
        cs = src.get("companions") if isinstance(src, dict) else None
        for x in cs if isinstance(cs, list) else []:
            if isinstance(x, dict) and text(x.get("path")):
                out.setdefault(x["path"], str(x.get("sha256", "")).lower())
    at = approval.get("approval_text") if isinstance(approval, dict) else None
    for m in COMPANION_IN_APPROVAL.finditer(at or ""):
        out.setdefault(m.group(1).rstrip(";,."), m.group(2).lower())
    return out


def companion_checks(g, root, c, approval):
    """Every declared companion is current at its declared hash and every source declares the same hash. Returns the paths,
    which G5 adds to the review subjects of both Stage 5 reviews and to the status-word check."""
    comps = declared_companions(c, approval)
    srcs = []
    for src in (c, approval):
        cs = src.get("companions") if isinstance(src, dict) and isinstance(src.get("companions"), list) else []
        srcs.append({x.get("path"): str(x.get("sha256", "")).lower() for x in cs if isinstance(x, dict)})
    at = approval.get("approval_text") if isinstance(approval, dict) else None
    srcs.append({m.group(1).rstrip(";,."): m.group(2).lower() for m in COMPANION_IN_APPROVAL.finditer(at or "")})
    clash = sorted({p for s in srcs for p in s if any(p in t and t[p] != s[p] for t in srcs)})
    stale = [p for p, h in comps.items() if not ref_current(root, {"path": p, "sha256": h})]
    for p in comps:
        if not stale or p not in stale:
            g.use(p)
    g.add("Companion files current", not stale and not clash,
          ("no companion declared" if not comps else f"companions {sorted(comps)}")
          + (f"; not current: {stale}" if stale else "") + (f"; declared with different hashes: {clash}" if clash else ""))
    return sorted(comps)


ID_TOKEN = r"(?:[A-Z][A-Z0-9]*-[A-Z0-9]*\d+|-\d+)"
STATUS_CLAIM_RE = re.compile(r"(?P<ids>" + ID_TOKEN + r"(?:\s*(?:,|and|&|or|,\s*and)\s*" + ID_TOKEN + r")*)\s+"
                             r"(?:(?:is|are|was|were|has\s+been|have\s+been|now|marked|listed|recorded|treated|as)\s+){0,3}"
                             r"(?P<word>resolved|closed|fixed)\b", re.IGNORECASE)
NEGATED_RE = re.compile(r"\b(?:not|never|un)\s*(?:yet\s+)?$", re.IGNORECASE)
CARRY_NEG_RE = re.compile(r"\b(?:does\s+not|do\s+not|not)\s+carr|\bomit|\bleaves?\s+out\b", re.IGNORECASE)


def _expand_ids(chunk):
    ids, prefix = [], None
    for tok in re.findall(ID_TOKEN, chunk):
        if tok.startswith("-"):
            if prefix:
                ids.append(prefix + tok[1:].zfill(2) if len(tok) <= 3 else prefix + tok[1:])
        else:
            ids.append(tok)
            prefix = tok.rsplit("-", 1)[0] + "-"
    return ids


def status_claims(body):
    """[(finding id, word, sentence)] where text calls a finding resolved, closed or fixed (e.g. "marks G4C-02, -04 and -07 as
    resolved"; "G4C-11 is closed"). A negated statement ("is not resolved") is not a claim."""
    out = []
    for sent in re.split(r"(?<=[.;!?])\s+|\n+", body or ""):
        for m in STATUS_CLAIM_RE.finditer(sent):
            between = sent[m.end("ids"):m.start("word")]
            if re.search(r"\bnot\b|\bnever\b|\byet\b", between, re.IGNORECASE):
                continue
            ids = _expand_ids(m.group("ids"))
            if re.match(r"\s*(?:is|was|has\s+been)\b", between, re.IGNORECASE):
                ids = ids[-1:]  # singular verb: only the last id is the subject ("..., and G4C-11 is closed")
            for fid in ids:
                out.append((fid, m.group("word").lower(), sent.strip()[:200]))
    return out


def status_word_checks(g, root, rels):
    """Case02 change A5. (1) A deliverable or companion that calls a G4c finding resolved/closed/fixed must agree with the
    sealed G4c review, where that finding must be closed. (2) Every finding the Stage 4 methodology triage disposes of as
    carried to the Stage 5 disclosures must be carried: named in a deliverable or companion on a line that does not say it
    is not carried."""
    rv = _plain_at(root, G4C_REVIEW)
    fnd = rv.get("findings") if isinstance(rv, dict) and isinstance(rv.get("findings"), list) else []
    status = {f.get("id"): f.get("status") for f in fnd if isinstance(f, dict) and text(f.get("id"))}
    if not status:
        g.add("Finding status words match the G4c review", True, "no G4c review findings to compare")
        return
    g.use(G4C_REVIEW)
    bodies = {r: _read_text(root, r) or "" for r in rels}
    wrong = [f"{r}: {fid} called {w} but open in the G4c review" for r, b in bodies.items() for fid, w, _ in status_claims(b)
             if status.get(fid) == "open"]
    g.add("Finding status words match the G4c review", not wrong,
          "a statement that a review finding is resolved/closed/fixed must match that finding's status in "
          f"{G4C_REVIEW}" + (f"; mismatch: {wrong[:5]}" if wrong else ""))
    s4 = _plain_at(root, R_STEP["G4d"][1]) or {}
    mref = (s4.get("evidence_receipts") or {}).get("methodology") if isinstance(s4.get("evidence_receipts"), dict) else None
    meth = _plain_at(root, mref["path"]) if ref_current(root, mref) else None
    tri = meth.get("triage") if isinstance(meth, dict) and isinstance(meth.get("triage"), list) else []
    carried = [t.get("id") for t in tri if isinstance(t, dict) and t.get("id") in status
               and re.search(r"carried|disclos", str(t.get("disposition", "")), re.IGNORECASE)]
    lines = [ln for b in bodies.values() for ln in b.splitlines()]
    not_carried = []
    for fid in carried:
        idre = re.compile(r"(?<![\w-])" + re.escape(fid) + r"(?![\w-])")
        if not any(idre.search(ln) and not _id_in_negated_carry(ln, fid) for ln in lines):
            not_carried.append(fid)
    if tri:
        g.use(mref["path"])
    g.add("Triage 'carried' findings carried in the report", not not_carried,
          ("no triage receipt" if not tri else f"{len(carried)} G4c findings the triage carries to Stage 5")
          + (f"; triage says carried but no deliverable or companion carries: {not_carried}" if not_carried else ""))


def _id_in_negated_carry(line, fid):
    """True when `fid` sits in the part of the line after a "does not carry" style phrase (up to the next ; or .)."""
    for m in CARRY_NEG_RE.finditer(line):
        tail = re.split(r"[;.]", line[m.end():], maxsplit=1)[0]
        if re.search(r"(?<![\w-])" + re.escape(fid) + r"(?![\w-])", tail):
            return True
    return False


def stage5_review_shape_checks(g, root):
    """Case02 change A9: `uncovered_claims` is a list of claim ids ([] when none, never a note such as "nothing uncovered"),
    and the two Stage 5 reviews use different finding ids (role prefixes SD5-, RR5- and X5- for cross review)."""
    c = _plain_at(root, CLAIMS) or {}
    cids = {x.get("id") for x in c.get("claims", []) if isinstance(x, dict)} if isinstance(c.get("claims"), list) else set()
    bad, ids = [], {}
    for rel in S5_REVIEWS:
        rv = _plain_at(root, rel)
        if not isinstance(rv, dict):
            continue
        uc = rv.get("uncovered_claims", [])
        if not (isinstance(uc, list) and all(isinstance(u, str) and u in cids for u in uc)):
            bad.append(f"{rel}: uncovered_claims {uc!r}")
        for f in rv.get("findings", []) if isinstance(rv.get("findings"), list) else []:
            if isinstance(f, dict) and text(f.get("id")):
                ids.setdefault(f["id"], set()).add(rel)
    g.add("Stage 5 uncovered_claims are claim ids", not bad,
          "uncovered_claims: [] or a list of claim ids from the ledger; no notes" + (f"; bad: {bad}" if bad else ""))
    clash = sorted(i for i, rs in ids.items() if len(rs) > 1)
    g.add("Stage 5 finding ids distinct across reviews", not clash,
          "each review prefixes its finding ids by role (SD5-, RR5-; X5- for cross review)" + (f"; used by both: {clash[:8]}" if clash else ""))


def g5p(root, ledger=CLAIMS):
    """G5P: the G5 claim and content checks on any claims ledger (e.g. a child's reply before placement). Writes nothing unless run
    through gates.run with a record; no R, review or G4d checks. A clean G5P means these G5 checks will pass on the placed ledger."""
    g = Gate("G5P", root)
    TL.gate_checks(g, "4")    # FIX_PLAN_v01 item 5: Stage 5 starts only after the Stage 4 technical lock
    # repair round 4: the ledger's hash is taken from the same read that is parsed (Gate.load), and compared again at the end
    c = g.load(ledger, "Claims ledger") or {}
    ledger_start = dict(getattr(g, "last_loaded", None) or ref_of(root, ledger))
    g.extra["ledger"] = ledger_start          # the exact ledger this precheck judged (known fix 3; read by G0)
    dl = c.get("deliverables")
    dl = dl if isinstance(dl, list) else []
    dpaths = [x.get("path") for x in dl if isinstance(x, dict)]
    # Repair round 2: hash what will be reviewed before any check reads it, and require the same bytes at the end, so the
    # record cannot certify bytes that replaced the checked ones while G5P ran.
    start = {pth: ref_of(root, pth)["sha256"] for pth in [p for p in dpaths if text(p)] + list(declared_companions(c, None))}
    start[ledger] = ledger_start["sha256"]
    g.add("Deliverables declared and current", bool(dl) and all(ref_current(root, x) for x in dl) and len(set(dpaths)) == len(dpaths),
          "deliverables: [{path, sha256}] current, no duplicates")
    claim_checks(g, root, c, dpaths)
    finish_content_checks(g, root, dpaths)
    comps = companion_checks(g, root, c, approval=None)
    status_word_checks(g, root, [pth for pth in dpaths if text(pth)] + comps)
    stale_nested_ref_checks(g, root, "finish")
    # Repair round 1 (2026-11-22): bind the precheck to every report it reviewed, not only the ledger. Each deliverable and
    # companion is recorded with its hash and listed as an input, so G0 refuses a packet whose report changed after G5P.
    reviewed = [pth for pth in dict.fromkeys([p for p in dpaths if text(p)] + list(comps))]
    g.extra["deliverables"] = [ref_of(root, pth) for pth in reviewed]
    moved = [pth for pth in dict.fromkeys(list(start) + reviewed)
             if start.get(pth) is None or ref_of(root, pth)["sha256"] != start.get(pth)]
    g.add("Reviewed files unchanged while G5P ran", not moved,
          "the ledger, deliverables and companions hashed before the checks equal the bytes recorded" + (f"; changed: {moved[:4]}" if moved else ""))
    for pth in reviewed:
        if safe_rel(root, pth):
            g.use(pth)
    return g.result()


# ------------------------------------------------------------------------------------------------ G6 certificate
CHAIN = ("G0",) + LOWER + ("G4d", "G5")
DEPS = {"G2": ("G1",), "G2F": ("G2",), "G3S": ("G2F",), "G3K": ("G2F",), "G3": ("G3S", "G3K"), "G4a": ("G3",), "G4b": ("G4a",),
        "G4c": ("G4b",), "G4d": ("G4c",), "G5": ("G4d",)}
R_CERT = "artifacts/final_certificate.json"
FINISH_APPROVAL = "artifacts/stage5_owner_approval.json"
R_STEPS = ("start", "framing", "design", "execution", "finish")


def _t(rec):
    try:
        return datetime.datetime.strptime(rec.get("checked_at_utc", ""), "%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, TypeError, AttributeError):
        return None


def g6(root):
    g = Gate("G6", root)
    TL.gate_checks(g, "4")
    recs, refs = {}, {}
    for gid in CHAIN:
        ok, det, ref, rec = gate_record_read(root, gid)   # repair round 4: verdict, hash and inputs from one read
        g.add(f"{gid} PASS and current", ok, det)
        if ref:
            g.inputs.append(ref)
            refs[gid] = ref
            recs[gid] = rec or {}
            # Repair round 2: a G6 record depends on everything the chain depended on, so an accepted G6 attempt is stale
            # as soon as any report, companion or other input of an earlier gate changes.
            for i in recs[gid].get("inputs", []) if isinstance(recs[gid].get("inputs"), list) else []:
                if isinstance(i, dict) and text(i.get("path")) and i not in g.inputs:
                    g.inputs.append({"path": i["path"], "sha256": i.get("sha256")})
    g0 = recs.get("G0", {})
    un = g0.get("unanswered") if isinstance(g0.get("unanswered"), list) else None
    g.add("Every packet answered", "G0" in recs and un == [], f"unanswered packets: {un}" if un else "G0 lists none unanswered")
    late = []
    for gid, deps in DEPS.items():
        for d in deps:
            a, b = _t(recs.get(gid, {})), _t(recs.get(d, {}))
            if gid in recs and d in recs and (a is None or b is None or a < b):
                late.append(f"{gid} before {d}")
    g.add("All stages in order", len(recs) == len(CHAIN) and not late,
          "each gate ran after the gates it depends on" + (f"; out of order: {late}" if late else ""))
    repair.cap_checks(g)
    # owner approval of the exact finish package
    c = _plain(CLAIMS, g)
    g.use(CLAIMS)
    ap = g.load(FINISH_APPROVAL, "Owner finish approval") or {}
    cdl = {d.get("path"): str(d.get("sha256")).lower() for d in (c or {}).get("deliverables", []) if isinstance(d, dict)}
    adl = {d.get("path"): str(d.get("sha256")).lower() for d in ap.get("deliverables", []) if isinstance(d, dict)} \
        if isinstance(ap.get("deliverables"), list) else {}
    comps = companion_checks(g, root, c or {}, approval=ap)
    for pth in comps:
        g.use(pth)
    cur_claims = ref_of(root, CLAIMS)["sha256"]
    g.add("Owner approved the exact finish package", approval_ok(ap) and cur_claims is not None
          and str(ap.get("claims_sha256", "")).lower() == cur_claims and bool(adl) and adl == cdl
          and all(ref_current(root, {"path": k, "sha256": v}) for k, v in adl.items()),
          "stage5_owner_approval.json claims_sha256 and deliverables must equal the current claims ledger and files")
    _use_capture(g, ap)
    AP.owner_approval_checks(g, root, ap, "5", "Owner finish approval")
    # R Procedure Gate certificate, and every hash it recorded still current
    cert = g.load(R_CERT, "R final certificate") or {}
    g.add("R certificate PASS", cert.get("result") == PASS and cert.get("certified") is True
          and cert.get("certificate") == "five_stage_procedure_certificate", "R `finalize` must have certified the run")
    # Repair round 2: the documented finish order, from the recorded times: owner approval of the exact package, then R
    # finish completion, then G5, then R finalization (the certificate), then this G6.
    seq = [("owner approval", _ts(ap.get("approval_timestamp"))), ("R finish completion", finish_completed_at(root)),
           ("G5", _ts(recs.get("G5", {}).get("checked_at_utc"))), ("R finalization", _ts(cert.get("certified_at_utc")))]
    g.use(RUN_STATE)
    bad = [f"{a} {ta} after {b} {tb}" for (a, ta), (b, tb) in zip(seq, seq[1:]) if ta is None or tb is None or ta > tb]
    g.add("Finish steps in the documented order", not bad,
          "owner approval <= R finish completion <= G5 <= R finalization (recorded times)" + (f"; {bad[:3]}" if bad else ""))
    cs = cert.get("completed_steps") if isinstance(cert.get("completed_steps"), list) else []
    got = [s.get("id") for s in cs if isinstance(s, dict)]
    stale = [s.get("id") for s in cs if not (isinstance(s, dict) and ref_current(root, {"path": s.get("artifact_path"), "sha256": s.get("artifact_sha256")}))]
    g.add("R certificate stages complete and unchanged", got == list(R_STEPS) and not stale,
          f"completed_steps {got}; changed since certification: {stale}")
    for s in cs:
        if isinstance(s, dict) and text(s.get("artifact_path")):
            g.use(s["artifact_path"])
    dls = cert.get("deliverables") if isinstance(cert.get("deliverables"), list) else []
    rdl = {d.get("path"): str(d.get("sha256")).lower() for d in dls if isinstance(d, dict)}
    g.add("R certificate deliverables unchanged", bool(rdl) and all(ref_current(root, {"path": k, "sha256": v}) for k, v in rdl.items())
          and rdl == cdl, "certified deliverables still current and equal to the approved finish package")
    inv = cert.get("evidence_inventory")
    g.add("R evidence inventory unchanged", ref_current(root, inv), "evidence_inventory {path, sha256} current")
    if isinstance(inv, dict) and text(inv.get("path")):
        g.use(inv["path"])
    g.add("R Workflow Gate report unchanged", ref_of(root, WG_REPORT)["sha256"] == str(cert.get("workflow_gate_report_sha256", "")).lower(),
          "workflow_gate_status.json still has the hash the certificate recorded")
    st = _plain(RUN_STATE, g) or {}
    fc = st.get("final_certificate") if isinstance(st.get("final_certificate"), dict) else {}
    g.add("R run state certified this certificate", st.get("status") == "CERTIFIED" and fc.get("path") == R_CERT
          and fc.get("sha256") == ref_of(root, R_CERT)["sha256"], "run_state status CERTIFIED and final_certificate hash current")
    g.extra["certificate"] = {"certificate": "grok_five_stage_gate_certificate", "gates": refs, "r_certificate": ref_of(root, R_CERT),
                              "claims": ref_of(root, CLAIMS), "owner_finish_approval": ref_of(root, FINISH_APPROVAL),
                              "note": "Recorded gate checks and approvals; not a proof of correctness or AI independence."}
    return g.result()


GATES = {"G1": g1, "G2": g2, "G2F": g2f, "G3S": g3s, "G3K": g3k, "G3": g3, "G4a": g4a, "G4b": g4b, "G4c": g4c, "G4d": g4d,
         "G5": g5, "G5P": g5p, "G6": g6}
