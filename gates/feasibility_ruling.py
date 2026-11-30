"""Conditional Stage 2F feasibility ruling, captured at the Stage 2 lock (FIX_PLAN_v01 items 5 and 7; built to the handling
relayed as owner-confirmed: limits within the owner's stated conditions proceed without pause; anything outside them
escalates to the owner).

artifacts/stage2_feasibility_ruling.json
  {"capture": "<id of an owner capture in the Stage 2 conversation, made at or before the Stage 2 lock capture>",
   "quote": "<the owner's words, found in that capture>",
   "conditions": [{"term": "<term name as G2F records it>", "accept": ["partly"] | ["partly", "no"], "limit": "<limit in words>"}]}

Validity: the Stage 2 lock exists; the capture is the owner's, in the Stage 2 record, not later than the lock capture; the
quote is in it; every condition names a term that appears in the quote, accepts only partly/no and states the limit.
Within: a term confirmed partly/no whose name matches a condition that accepts that level; a question answered partly/no
is within only when its answer equals its weakest term and every weak term is within. Anything else escalates (G2F then
requires the owner's own decision, as before). A ruling that is present but not valid FAILs G2F (never ignored). The
weakest-term rule and the term-by-term check are unchanged.
"""
from __future__ import annotations

import os

from gates import stakeholder as SH
from gates.common import load_json_strict, text

RULING = "artifacts/stage2_feasibility_ruling.json"
RANK = {"yes": 2, "partly": 1, "no": 0}


def _n(s):
    return SH.norm(s).lower()


def load(g):
    """(present, valid, conditions, detail)."""
    root = g.root
    if not os.path.exists(os.path.join(root, RULING)):
        return False, False, [], "no conditional ruling captured"
    r = g.load(RULING, "Conditional 2F ruling") or {}
    probs = []
    lk, err = load_json_strict(os.path.join(root, SH.lock_rel("2")))
    rec, err2 = load_json_strict(os.path.join(root, SH.record_rel("2")))
    if err or err2 or not isinstance(lk, dict) or not isinstance(rec, dict):
        return True, False, [], "Stage 2 owner lock or conversation record missing"
    g.use(SH.lock_rel("2"))
    g.use(SH.record_rel("2"))
    caps = {c.get("id"): c for c in rec.get("captures", []) if isinstance(c, dict)}
    c = caps.get(r.get("capture"))
    lc = caps.get(lk.get("capture"))
    body = None
    if c is None:
        probs.append(f"capture {r.get('capture')!r} is not in the Stage 2 conversation")
    else:
        _, body = SH._capture_body(root, rec, r.get("capture"))
        if c.get("speaker") != "owner":
            probs.append("the ruling capture is not the owner's")
        t, tl = SH.parse_ts(c.get("timestamp")), SH.parse_ts((lc or {}).get("timestamp"))
        if t is None or tl is None or t > tl:
            probs.append("the ruling is not captured at the Stage 2 lock (later than the lock capture, or no time)")
    q = r.get("quote")
    if not (text(q) and body is not None and SH._in(q, body)):
        probs.append("the quote is not in the owner capture")
    conds = r.get("conditions") if isinstance(r.get("conditions"), list) else []
    if not conds:
        probs.append("no conditions stated")
    for x in conds:
        x = x if isinstance(x, dict) else {}
        acc = x.get("accept")
        if not (text(x.get("term")) and isinstance(acc, list) and acc and set(acc) <= {"partly", "no"} and text(x.get("limit"))):
            probs.append(f"condition {x.get('term')!r} malformed (term, accept partly|no, limit)")
        elif not (text(q) and _n(x["term"]) in _n(q)):
            probs.append(f"condition term {x.get('term')!r} is not in the owner's words")
    return True, not probs, (conds if not probs else []), ("valid: " + ", ".join(f"{x['term']} {x['accept']}" for x in conds)
                                                        if not probs else "; ".join(probs))


def outside(qs, conds):
    """Limits outside the stated conditions: ['question-1: term X confirmed no', 'question-1: answered partly ...']."""
    acc = {_n(x["term"]): set(x["accept"]) for x in conds}
    out = []
    for q in qs:
        q = q if isinstance(q, dict) else {}
        qid = q.get("question_id")
        terms = [t for t in q.get("terms", []) if isinstance(t, dict)] if isinstance(q.get("terms"), list) else []
        weak = [t for t in terms if t.get("confirmed") in ("partly", "no")]
        for t in weak:
            if t.get("confirmed") not in acc.get(_n(t.get("term")), set()):
                out.append(f"{qid}: term {t.get('term')!r} confirmed {t.get('confirmed')}")
        if q.get("feasibility") in ("partly", "no"):
            lowest = min((RANK.get(t.get("confirmed"), 0) for t in terms), default=2)
            if not weak or RANK.get(q.get("feasibility"), 0) != lowest:
                out.append(f"{qid}: answered {q.get('feasibility')} beyond any stated term limit")
    return out
