"""Shared readiness checks with due phases (FIX_PLAN_v01 item 1; Stage 3 review problem 3, "late lock checks").

One function, design_readiness_checks(root, phase, stage="3"), runs every non-lock check of the stage gate (for Stage 3:
every G3 check except the lock checks, i.e. the R `complete design` checks incl. m_design, m_operations with
m_review_coverage and operations closure, step_closure, and every G3 predicate on the Stage 3 design file). It is called by
  - stage_gates.g3 (through g3_core_checks, the same function),
  - receipt.precheck at Stage 3 (so the owner/lock card is never printed while a G3 check would still FAIL), and
  - lockprecheck.run (beside the extracted fixture exercise, which does not call this function: no recursion),
so all three report the same check ids with the same results.

Each check gets a status PASS, FAIL or PENDING and the phase at which it becomes due:
  first_send < intake < first_candidate < final_review < prelock < lock
A FAILing check is PENDING only while its due phase is later than the current phase AND the evidence it waits for does
not exist yet. Malformed evidence that already exists FAILs at once, whatever the phase. At `prelock` and `lock` every
check is due: nothing may be PENDING. Approval and technical-lock checks are not readiness checks (due only at the lock).

CLI (no record is written; the full no-record prelock):
  python3 -m gates.readiness <root> [--stage 3|4] [--phase first_send|intake|first_candidate|final_review|prelock|lock]
exit 0 = no FAIL and (at prelock/lock) nothing PENDING; 1 = FAIL or PENDING at prelock/lock; 2 = usage.
"""
from __future__ import annotations

import json
import os
import re
import sys

from gates.common import FAIL, PASS, Gate, load_json_strict, now_utc, safe_rel, text

PENDING = "PENDING"
PHASES = ("first_send", "intake", "first_candidate", "final_review", "prelock", "lock")
RANK = {p: i for i, p in enumerate(PHASES)}
OPS = {"3": "artifacts/operations/design.json", "4": "artifacts/operations/execution.json"}
STAGE3_RECEIPTS = ("artifacts/stage3_locked_design.json", "artifacts/stage3_grok_design.json")
STAGE3_REVIEWS = {
    "Second Designer compare": "artifacts/stage3/reviews/second_designer_compare.json",
    "Risk Reviewer red-team": "artifacts/stage3/reviews/risk_reviewer_red_team.json",
    "Risk Reviewer source-gate": "artifacts/stage3/reviews/risk_reviewer_source_gates.json",
}

# (regex on the check id, due phase, evidence kind). First match wins; the default is first_candidate / receipts.
STAGE3_RULES = [
    (re.compile(r"^Review cost logged for Stage 3$"), "final_review", "stage3_reviews"),
    (re.compile(r"^R: Methodology operations ledger "), "first_send", "ops"),
    (re.compile(r"^R: Methodology send identity "), "first_send", "ops"),
    (re.compile(r"^R: Methodology review coverage \S+ capture (?P<sid>.+)$"), "intake", "send_reply"),
    (re.compile(r"^R: Methodology review coverage \S+ reply "), "intake", "ops"),
    (re.compile(r"^R: Methodology review coverage \S+ unique send ids"), "intake", "ops"),
    (re.compile(r"^R: Methodology review coverage \S+ distinct replies"), "intake", "ops"),
    (re.compile(r"^R: Methodology review coverage \S+ receipt"), "first_candidate", "receipts"),
    (re.compile(r"^R: Methodology review coverage \S+ review subjects"), "final_review", "ops"),
    (re.compile(r"^R: Methodology review coverage \S+ role "), "final_review", "replies"),
    (re.compile(r"^(?P<label>Second Designer compare|Risk Reviewer red-team|Risk Reviewer source-gate) "), "final_review", "review"),
    (re.compile(r"^R: Methodology supersession resolutions"), "first_candidate", "ops"),
    (re.compile(r"^R: Methodology operations evidence closure"), "first_candidate", "ops"),
    (re.compile(r"^R: Stage evidence closure"), "first_candidate", "receipts"),
    (re.compile(r"^(?P<gid>G3S|G3K) PASS and current"), "first_candidate", "gate_record"),
    (re.compile(r"^No stale nested references"), "first_candidate", "ops"),
    (re.compile(r"^Decision fit"), "first_candidate", "receipts"),
    # rc2 review m11: prerequisites classified per check, keyed to the check's own evidence, so a malformed existing
    # file FAILs at once instead of showing PENDING while the design receipts are absent.
    (re.compile(r"^Check contract"), "first_candidate", "contract"),
    (re.compile(r"^Changed operative SQL"), "first_candidate", "g3s_manifest"),
    (re.compile(r"^Repair matrices"), "first_candidate", "repairs"),
    (re.compile(r"^Package manifest"), "prelock", "package_manifest"),
]
STAGE4_RULES = [
    (re.compile(r"^(?P<gid>G4a|G4b|G4c|G4d) PASS and current"), "prelock", "gate_record"),
    (re.compile(r"^Risk Reviewer post-reconciliation "), "final_review", "g4c_review"),
    (re.compile(r"^Decision fit"), "final_review", "g4c_review"),
]


def _exists(root, rel):
    full = safe_rel(root, rel)
    return full is not None and os.path.exists(full)


def _ops_sends(root, stage):
    obj, err = load_json_strict(os.path.join(root, OPS[stage])) if _exists(root, OPS[stage]) else (None, "missing")
    sends = obj.get("sends") if isinstance(obj, dict) and isinstance(obj.get("sends"), list) else []
    return [s for s in sends if isinstance(s, dict)]


def _evidence_exists(root, stage, kind, m):
    """True when the evidence a check waits for already exists (so a FAIL is a real FAIL, not PENDING)."""
    if kind == "ops":
        return _exists(root, OPS[stage])
    if kind == "send_reply":
        sid = m.group("sid") if m and "sid" in m.groupdict() else None
        s = next((x for x in _ops_sends(root, stage) if x.get("id") == sid), None)
        return s is None or s.get("reply") is not None or s.get("capture") is not None
    if kind == "replies":
        return any(s.get("reply") is not None for s in _ops_sends(root, stage))
    if kind == "stage3_reviews":
        return all(_exists(root, path) for path in STAGE3_REVIEWS.values())
    if kind == "review":
        return _exists(root, STAGE3_REVIEWS.get(m.group("label"), "")) if m else True
    if kind == "gate_record":
        return _exists(root, f"artifacts/gates/{m.group('gid')}.json") if m else True
    if kind == "contract":
        return _exists(root, "artifacts/stage3/check_contract.json")
    if kind == "g3s_manifest":
        return _exists(root, "artifacts/stage3/source_gates/manifest.json")
    if kind == "repairs":
        d = os.path.join(root, "artifacts/stage3/repairs")
        return os.path.isdir(d) and any(n.endswith(".json") for n in os.listdir(d))
    if kind == "package_manifest":
        return _exists(root, "artifacts/stage3/package_manifest.json")
    if kind == "g4c_review":
        return _exists(root, "artifacts/stage4/reviews/risk_reviewer_g4c.json")
    # receipts
    return any(_exists(root, r) for r in STAGE3_RECEIPTS)


def classify(root, stage, phase, checks):
    rules = STAGE3_RULES if stage == "3" else STAGE4_RULES
    out = []
    for c in checks:
        cid = c["check"]
        due, kind, m = "first_candidate" if stage == "3" else "final_review", "receipts" if stage == "3" else "g4c_review", None
        for rx, d, k in rules:
            mm = rx.search(cid)
            if mm:
                due, kind, m = d, k, mm
                break
        status = c["result"]
        if status != PASS:
            not_due = RANK[due] > RANK[phase]
            status = PENDING if (not_due and not _evidence_exists(root, stage, kind, m)) else FAIL
        out.append({"check": cid, "result": status, "due": due, "detail": c.get("detail", "")})
    return out


def _stage3_raw(root):
    from gates import stage_gates as SG
    g = Gate("G3", root)
    SG.g3_core_checks(g)
    return g


def _stage4_raw(root):
    from gates import stage_gates as SG
    from gates.common import gate_record_current
    g = Gate("G4-readiness", root)
    ok, det, _ = gate_record_current(root, "G4a")
    g.add("G4a PASS and current", ok, det)
    SG.g4c_core_checks(g)          # carries "G4b PASS and current" (rc3: no longer added twice)
    for gid in ("G4c", "G4d"):
        ok, det, _ = gate_record_current(root, gid)
        g.add(f"{gid} PASS and current", ok, det)
    return g


def design_readiness_checks(root, phase, stage="3"):
    """{stage, phase, result, counts, checks[{check, result PASS|FAIL|PENDING, due, detail}], inputs, checked_at_utc}."""
    stage = str(stage)
    if phase not in RANK:
        raise ValueError(f"phase must be one of {PHASES}")
    if stage not in ("3", "4"):
        raise ValueError("stage must be 3 or 4")
    g = _stage3_raw(root) if stage == "3" else _stage4_raw(root)
    checks = classify(root, stage, phase, g.checks)
    n = {k: sum(1 for c in checks if c["result"] == k) for k in (PASS, FAIL, PENDING)}
    final = RANK[phase] >= RANK["prelock"]
    if final:
        for c in checks:          # nothing may be PENDING at prelock or lock (every check is due)
            if c["result"] == PENDING:
                c["result"] = FAIL
        n = {k: sum(1 for c in checks if c["result"] == k) for k in (PASS, FAIL, PENDING)}
    result = FAIL if n[FAIL] else (PENDING if n[PENDING] else PASS)
    return {"tool": "readiness", "stage": stage, "phase": phase, "result": result, "counts": n, "checks": checks,
            "inputs": g.inputs, "checked_at_utc": now_utc()}


def as_gate_checks(rec):
    """Readiness checks in the {check, result, detail} form other tools list (PENDING is not PASS)."""
    return [{"check": c["check"], "result": PASS if c["result"] == PASS else FAIL,
             "detail": (f"[{c['result']}; due {c['due']}] " if c["result"] != PASS else "") + str(c.get("detail") or "")}
            for c in rec["checks"]]


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or not os.path.isdir(a[0]):
        print(__doc__)
        return 2
    stage = a[a.index("--stage") + 1] if "--stage" in a and a.index("--stage") + 1 < len(a) else "3"
    phase = a[a.index("--phase") + 1] if "--phase" in a and a.index("--phase") + 1 < len(a) else "prelock"
    try:
        rec = design_readiness_checks(a[0], phase, stage)
    except ValueError as e:
        print(json.dumps({"result": "USAGE", "error": str(e)}))
        return 2
    print(json.dumps({k: rec[k] for k in ("tool", "stage", "phase", "result", "counts", "checked_at_utc")}
                     | {"not_pass": [c for c in rec["checks"] if c["result"] != PASS]}, indent=1))
    return 0 if rec["result"] == PASS or (rec["result"] == PENDING and RANK[phase] < RANK["prelock"]) else 1


if __name__ == "__main__":
    sys.exit(main())
