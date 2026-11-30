"""Technical lock for Stages 3 and 4 (FIX_PLAN_v01 item 5: lock split).

The owner locks Stages 1, 2 and 5 with his own captured words (gates.stakeholder lock, gates.approval approve). Stages 3 and 4
are locked by the Gate Runner with this tool, only after every check passes; no human words are needed and none substitute.
A note such as "owner already approved" or "all checks passed, Parent locked" is never read: only this receipt counts, and
the validator recomputes everything it binds.

  python3 -m gates.techlock lock <root> --stage 3|4 --expect-ledger LINES:SHA256 [--ledger PATH] [--run ID]
  python3 -m gates.techlock check <root> --stage 3|4                       (exit 0 valid, 1 not)
  python3 -m gates.techlock supersede <root> --stage 3|4 --reason TEXT    (moves the receipt aside before a re-lock)

lock refuses unless:
  * no receipt exists for the stage (write-once; a re-lock supersedes first);
  * the ledger is exactly the prefix the request was made on (count and hash, as gates.handoff);
  * the readiness checks (gates.readiness, phase prelock, so nothing may be PENDING) PASS for the stage;
  * Stage 3: G3S and G3K are PASS and current and the lock precheck (G4a/G4b on the exact fixtures) is PASS on the current
    files; Stage 4: G4a, G4b, G4c and G4d are PASS and current and the Stage 3 technical lock is valid.
It writes, in this order, each file write-once and read-only:
  artifacts/techlock/stage<N>_readiness_<time>.json   the readiness record it was made after;
  artifacts/techlock/history/stage<N>_<time>.json     the receipt bytes (history copy);
  artifacts/stage<N>_technical_lock.json              the receipt (same bytes);
then appends one runner ledger line naming the receipt hash. A retry after a crash before the ledger line completes it; a
retry after a crash earlier starts afresh (the orphan files are never named by a receipt). The reviewed bytes are never
changed: the receipt is a separate file that binds them by hash.

Receipt: {tool, stage, run, pin {path, sha256, commit}, actor "gate_runner", locked_at_utc, subjects [{path, sha256}]
(every file the readiness checks read), reviews [...], attempts [gate records], lockprecheck, close [close records],
stage3_lock (Stage 4), readiness {path, sha256, result, counts, phase}, history {path}}.
"""
from __future__ import annotations

import datetime
import json
import os
import secrets
import sys

from gates.common import (FAIL, PASS, gate_record_current, load_json_strict, now_utc, ref_current, ref_of, safe_rel,
                          sha256_bytes, text)

TOOL = "gates.techlock"
ACTOR = "gate_runner"
RECEIPT = {"3": "artifacts/stage3_technical_lock.json", "4": "artifacts/stage4_technical_lock.json"}
DIR = "artifacts/techlock"
ATTEMPT_GATES = {"3": ("G3S", "G3K"), "4": ("G4a", "G4b", "G4c", "G4d")}
REVIEWS = {"3": ("artifacts/stage3/reviews/second_designer_compare.json", "artifacts/stage3/reviews/risk_reviewer_red_team.json",
                 "artifacts/stage3/reviews/risk_reviewer_source_gates.json"),
           "4": ("artifacts/stage4/reviews/risk_reviewer_g4c.json",)}
PIN = "artifacts/workflow_pin.json"
FIELDS = ("tool", "stage", "run", "pin", "actor", "locked_at_utc", "subjects", "reviews", "attempts", "close", "readiness", "history")
_CRASH_AT = None   # tests: "after_readiness" | "after_history" | "after_receipt"


class Refused(Exception):
    pass


class Crash(Exception):
    pass


def _crash(step):
    if _CRASH_AT == step:
        raise Crash(step)


def _ts(s):
    from gates.approval import _ts as ats
    return ats(s)


def _write_once(root, rel, data):
    full = os.path.join(root, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "xb") as fh:
        fh.write(data)
    os.chmod(full, 0o444)
    return {"path": rel, "sha256": sha256_bytes(data)}


def _read(full):
    with open(full, "rb") as fh:
        return fh.read()


def _dumps(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _close_refs(root, stage):
    d = os.path.join(root, "artifacts/gates/close")
    out = []
    if os.path.isdir(d):
        for gid in ATTEMPT_GATES[stage]:
            names = sorted(n for n in os.listdir(d) if n.startswith(gid + "-"))
            if names:
                out.append(ref_of(root, f"artifacts/gates/close/{names[-1]}"))
    return out


def _run_id(root, run):
    if text(run):
        return run
    from gates import handoff as H
    return H._run_id(root)


def _ledger_line_for(ledger, receipt_sha):
    from gates import handoff as H
    for i, raw in enumerate(H._ledger_lines(ledger), 1):
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("actor") == ACTOR and d.get("tool") == TOOL and d.get("receipt_sha256") == receipt_sha:
            return i
    return None


def preconditions(root, stage):
    """[(name, ok, detail)] that must all hold before a lock (also re-checked by the validator)."""
    from gates import readiness as RD
    out = []
    rd = RD.design_readiness_checks(root, "prelock", stage)
    bad = [c["check"] for c in rd["checks"] if c["result"] != PASS]
    out.append(("readiness PASS at prelock, nothing pending", rd["result"] == PASS and rd["counts"].get("PENDING", 0) == 0,
                f"{rd['counts']}" + (f"; failing: {bad[:6]}" if bad else "")))
    for gid in ATTEMPT_GATES[stage]:
        ok, det, _ = gate_record_current(root, gid)
        out.append((f"{gid} PASS and current", ok, det))
    if stage == "3":
        from gates import lockprecheck as LP
        ok, det = LP.current_ok(root)
        out.append(("lock precheck PASS on the current files", ok, det))
    else:
        v = validate(root, "3")
        bad3 = [n for n, ok, _ in v if not ok]
        out.append(("Stage 3 technical lock valid", not bad3, f"failing: {bad3}" if bad3 else "valid"))
    return out, rd


def lock(root, stage, expect=None, ledger=None, run=None):
    from gates import handoff as H
    from gates import lockprecheck as LP
    stage = str(stage)
    if stage not in RECEIPT:
        raise Refused("--stage 3 or 4")
    led = H.ledger_path(root, ledger)
    rel = RECEIPT[stage]
    full = os.path.join(root, rel)
    if os.path.exists(full):
        # crash retry: the receipt was written but the ledger line was not; finish it if the receipt is still valid
        data = _read(full)
        sha = sha256_bytes(data)
        if _ledger_line_for(led, sha) is None:
            v = [x for x in validate(root, stage, need_ledger=False) if not x[1]]
            if v:
                raise Refused(f"{rel} exists without its ledger line and is not valid: {[n for n, _, _ in v]}; supersede it")
            if expect is not None:
                H.check_prefix(led, expect)
            H.append_ledger(led, {"event": f"Stage {stage} technical lock (completed after interruption)", "actor": ACTOR,
                                  "tool": TOOL, "stage": stage, "receipt": rel, "receipt_sha256": sha})
            return json.loads(data)
        raise Refused(f"{rel} exists; a new lock is a new version (supersede it first)")
    if expect is not None:
        H.check_prefix(led, expect)
    pre, rd = preconditions(root, stage)
    bad = [f"{n}: {d}" for n, ok, d in pre if not ok]
    if bad:
        raise Refused(f"Stage {stage} technical lock refused; not every check passed: {bad}")
    t = now_utc()
    stamp = t.replace(":", "").replace("-", "") + "_" + secrets.token_hex(3)
    rrec = {k: rd[k] for k in ("tool", "stage", "phase", "result", "counts", "checked_at_utc")}
    rrec["checks"] = [{"check": c["check"], "result": c["result"]} for c in rd["checks"]]
    rrec["inputs"] = rd["inputs"]
    rref = _write_once(root, f"{DIR}/stage{stage}_readiness_{stamp}.json", _dumps(rrec))
    _crash("after_readiness")
    pin = ref_of(root, PIN)
    pobj, _ = load_json_strict(os.path.join(root, PIN))
    rec = {"tool": TOOL, "stage": stage, "run": _run_id(root, run),
           "pin": dict(pin, commit=(pobj or {}).get("commit") if isinstance(pobj, dict) else None),
           "actor": ACTOR, "locked_at_utc": t,
           "subjects": [i for i in rd["inputs"] if isinstance(i, dict)],
           "reviews": [ref_of(root, r) for r in REVIEWS[stage]],
           "attempts": [ref_of(root, f"artifacts/gates/{g}.json") for g in ATTEMPT_GATES[stage]],
           "close": _close_refs(root, stage),
           "readiness": dict(rref, result=rd["result"], counts=rd["counts"], phase="prelock"),
           "history": {"path": f"{DIR}/history/stage{stage}_{stamp}.json"}}
    if stage == "3":
        rec["lockprecheck"] = LP.history_ref(root)
    else:
        rec["stage3_lock"] = ref_of(root, RECEIPT["3"])
    data = _dumps(rec)
    _write_once(root, rec["history"]["path"], data)
    _crash("after_history")
    _write_once(root, rel, data)
    _crash("after_receipt")
    H.append_ledger(led, {"event": f"Stage {stage} technical lock", "actor": ACTOR, "tool": TOOL, "stage": stage,
                          "receipt": rel, "receipt_sha256": sha256_bytes(data)})
    return rec


def supersede(root, stage, reason):
    """Move the receipt aside (write-once copy under artifacts/techlock/superseded/) so a re-lock can be made."""
    rel = RECEIPT[str(stage)]
    full = os.path.join(root, rel)
    if not os.path.exists(full):
        raise Refused(f"{rel} does not exist")
    if not text(reason):
        raise Refused("a reason is required")
    data = _read(full)
    dst = f"{DIR}/superseded/stage{stage}_{now_utc().replace(':', '').replace('-', '')}_{sha256_bytes(data)[:12]}_{secrets.token_hex(3)}.json"
    _write_once(root, dst, data)
    _write_once(root, dst[:-5] + "_reason.txt", (reason.strip() + "\n").encode("utf-8"))
    os.chmod(full, 0o644)
    os.remove(full)
    return dst


def _refs_ok(root, refs):
    if not isinstance(refs, list):
        return False, ["(not a list)"]
    bad = [r.get("path") if isinstance(r, dict) else r for r in refs if not (isinstance(r, dict) and ref_current(root, r, need_nonempty=False))]
    return not bad, bad


def validate(root, stage, need_ledger=True, ledger=None):
    """[(name, ok, detail)] for the stage's technical lock. Names start with 'Stage <N> technical lock'."""
    from gates import handoff as H
    stage = str(stage)
    L = f"Stage {stage} technical lock"
    rel = RECEIPT[stage]
    full = safe_rel(root, rel)
    out = []
    if full is None or not os.path.isfile(full):
        return [(f"{L}: receipt written by the lock tool", False,
                 f"{rel} missing: Stage {stage} is locked only by python3 -m gates.techlock lock after every check passes "
                 "(a note or a human approval never substitutes)")]
    data = _read(full)
    rec, err = load_json_strict(full)
    rec = rec if isinstance(rec, dict) and not err else {}
    miss = [k for k in FIELDS if k not in rec]
    ok_shape = (not err and not miss and rec.get("tool") == TOOL and rec.get("actor") == ACTOR and str(rec.get("stage")) == stage
                and text(rec.get("run")) and (stage != "3" or isinstance(rec.get("lockprecheck"), dict))
                and (stage != "4" or isinstance(rec.get("stage3_lock"), dict)))
    out.append((f"{L}: receipt written by the lock tool", ok_shape,
                f"{err}" if err else (f"missing fields {miss}" if miss else
                                      f"tool {rec.get('tool')!r}, actor {rec.get('actor')!r}, stage {rec.get('stage')!r} (want {TOOL}, {ACTOR}, {stage})")))
    h = rec.get("history") if isinstance(rec.get("history"), dict) else {}
    hp = safe_rel(root, h.get("path")) if text(h.get("path")) else None
    same = hp is not None and os.path.isfile(hp) and str(h.get("path")).startswith(f"{DIR}/history/stage{stage}_") \
        and _read(hp) == data
    out.append((f"{L}: history copy equals the receipt", same, f"history {h.get('path')!r}"))
    stale = []
    for k in ("subjects", "reviews", "attempts", "close"):
        ok, bad = _refs_ok(root, rec.get(k))
        stale += [f"{k}:{b}" for b in bad]
    if not rec.get("subjects"):
        stale.append("subjects: none bound")
    for k in ("readiness", "pin") + (("lockprecheck",) if stage == "3" else ("stage3_lock",)):
        r = rec.get(k)
        if not (isinstance(r, dict) and ref_current(root, {"path": r.get("path"), "sha256": r.get("sha256")})):
            stale.append(f"{k}:{r.get('path') if isinstance(r, dict) else r}")
    have = {r.get("path") for r in rec.get("reviews") or [] if isinstance(r, dict)} | \
        {r.get("path") for r in rec.get("attempts") or [] if isinstance(r, dict)}
    need = set(REVIEWS[stage]) | {f"artifacts/gates/{g}.json" for g in ATTEMPT_GATES[stage]}
    stale += [f"not bound:{p}" for p in sorted(need - have)]
    out.append((f"{L}: bound evidence current", ok_shape and not stale,
                f"changed, missing or unbound since the lock: {stale[:8]}" if stale else "every bound file has its locked hash"))
    t = _ts(rec.get("locked_at_utc"))
    problems = []
    rd, _ = load_json_strict(os.path.join(root, (rec.get("readiness") or {}).get("path", ""))) if isinstance(rec.get("readiness"), dict) \
        and safe_rel(root, rec["readiness"].get("path", "")) else (None, "missing")
    if not (isinstance(rd, dict) and rd.get("result") == PASS and (rd.get("counts") or {}).get("PENDING", 1) == 0
            and rd.get("phase") in ("prelock", "lock") and str(rd.get("stage")) == stage):
        problems.append("readiness record is not a PASS at prelock with nothing pending")
    elif t is None or _ts(rd.get("checked_at_utc")) is None or _ts(rd.get("checked_at_utc")) > t:
        problems.append("readiness ran after the lock")
    for gid in ATTEMPT_GATES[stage]:
        ok, det, _ = gate_record_current(root, gid)
        if not ok:
            problems.append(det)
        else:
            g, _ = load_json_strict(os.path.join(root, f"artifacts/gates/{gid}.json"))
            gt = _ts((g or {}).get("checked_at_utc"))
            if t is None or gt is None or gt > t:
                problems.append(f"{gid} ran after the lock")
    if stage == "3":
        from gates import lockprecheck as LP
        ok, det = LP.current_ok(root, ref=rec.get("lockprecheck"), before=rec.get("locked_at_utc")) \
            if isinstance(rec.get("lockprecheck"), dict) else (False, "no lock precheck bound")
        if not ok:
            problems.append(det)
    else:
        bad3 = [n for n, ok, _ in validate(root, "3", need_ledger=need_ledger, ledger=ledger) if not ok]
        if bad3:
            problems.append(f"Stage 3 technical lock not valid: {bad3}")
    now = datetime.datetime.now(datetime.timezone.utc)
    if t is None or t > now:
        problems.append(f"lock time {rec.get('locked_at_utc')!r} missing or in the future")
    out.append((f"{L}: every check passed before the lock", ok_shape and not problems,
                f"{problems[:6]}" if problems else f"readiness PASS, attempts PASS and current, locked at {rec.get('locked_at_utc')}"))
    if need_ledger:
        led = H.ledger_path(root, ledger)
        try:
            n = _ledger_line_for(led, sha256_bytes(data))
        except H.Stop as e:
            n, err2 = None, str(e)
        else:
            err2 = None
        out.append((f"{L}: runner ledger line names the receipt", n is not None,
                    f"ledger line {n}" if n else (err2 or "no gate_runner line from gates.techlock names this receipt's hash")))
    return out


def gate_checks(g, stage):
    """Add the technical-lock checks to a gate (G3 for Stage 3; G5P, G5, G6 for Stage 4)."""
    rel = RECEIPT[str(stage)]
    if os.path.isfile(os.path.join(g.root, rel)):
        g.use(rel)
    for name, ok, det in validate(g.root, stage):
        g.add(name, ok, det)


def lock_time(root, stage):
    """Locked time (aware datetime) of a valid technical lock, else None (used by gates.approval for Stage 5)."""
    if not all(ok for _, ok, _ in validate(root, stage)):
        return None
    rec, err = load_json_strict(os.path.join(root, RECEIPT[str(stage)]))
    return _ts(rec.get("locked_at_utc")) if isinstance(rec, dict) else None


def main(argv=None):
    from gates import handoff as H
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) < 2 or a[0] not in ("lock", "check", "supersede") or not os.path.isdir(a[1]):
        print(__doc__)
        return 2
    o = {a[i][2:]: a[i + 1] for i in range(2, len(a) - 1, 2) if a[i].startswith("--")}
    stage = o.get("stage")
    if stage not in RECEIPT:
        print(json.dumps({"result": "USAGE", "error": "--stage 3 or 4"}))
        return 2
    try:
        if a[0] == "lock":
            if "expect-ledger" not in o:
                raise Refused("--expect-ledger LINES:SHA256 is required (from python3 -m gates.handoff request)")
            rec = lock(a[1], stage, expect=H._parse_expect(o["expect-ledger"]), ledger=o.get("ledger"), run=o.get("run"))
            print(json.dumps({"result": "LOCKED", "receipt": ref_of(a[1], RECEIPT[stage])}, indent=1))
            return 0
        if a[0] == "supersede":
            print(json.dumps({"result": "SUPERSEDED", "moved_to": supersede(a[1], stage, o.get("reason"))}, indent=1))
            return 0
        v = validate(a[1], stage, ledger=o.get("ledger"))
        ok = all(x[1] for x in v)
        print(json.dumps({"result": PASS if ok else FAIL, "checks": [{"check": n, "result": PASS if k else FAIL, "detail": d}
                                                                       for n, k, d in v]}, indent=1))
        return 0 if ok else 1
    except (Refused, H.Stop) as e:
        print(json.dumps({"result": "REFUSED", "error": str(e)}, indent=1))
        return 1


if __name__ == "__main__":
    sys.exit(main())
