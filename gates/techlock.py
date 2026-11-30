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
(every file the readiness checks read), reviews [...], attempts [gate records], attempt_records [{path, sha256, gate,
attempt_id}], lockprecheck, close [close records, one per gate, recorded by the lock],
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
FIELDS = ("tool", "stage", "run", "pin", "actor", "locked_at_utc", "subjects", "reviews", "attempts", "attempt_records", "close",
          "readiness", "history")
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
    """The latest recorded close per gate of the stage (rc2 review B2: required, and read for its verdict by the validator)."""
    d = os.path.join(root, "artifacts/gates/close")
    out = []
    for gid in ATTEMPT_GATES[stage]:
        names = sorted(n for n in os.listdir(d) if n.startswith(gid + "-")) if os.path.isdir(d) else []
        if names:
            out.append(ref_of(root, f"artifacts/gates/close/{names[-1]}"))
    return out


def _attempt_of(root, gid):
    rec, err = load_json_strict(os.path.join(root, f"artifacts/gates/{gid}.json"))
    return rec.get("attempt_id") if isinstance(rec, dict) and not err else None


def _close_ok(root, ref, gid, before=None):
    """(ok, detail) for a recorded close: current, for this gate, result PASS with every check PASS, not after `before`."""
    if not (isinstance(ref, dict) and ref_current(root, ref)):
        return False, f"close record for {gid} missing or changed"
    c, err = load_json_strict(os.path.join(root, ref["path"]))
    if err or not isinstance(c, dict) or c.get("close") != gid:
        return False, f"close record {ref.get('path')} is not a close of {gid}"
    chk = c.get("checks") if isinstance(c.get("checks"), list) else []
    bad = [x.get("check") for x in chk if not (isinstance(x, dict) and x.get("result") == PASS)]
    if c.get("result") != PASS or not chk or bad:
        return False, f"close of {gid} is {c.get('result')!r}" + (f"; failing: {bad[:4]}" if bad else "")
    t = _ts(c.get("checked_at_utc"))
    if before is not None and (t is None or t > before):
        return False, f"close of {gid} was recorded after the lock"
    return True, f"close of {gid} PASS"


def _lp_counted(LP, c):
    return (c.get("check") not in LP.NOT_COUNTED.get(c.get("gate"), {})) if c.get("gate") in LP.NOT_COUNTED else True


def _packet_stage(root, p):
    from gates.packet import parse_packet
    full = safe_rel(root, p.get("path") or "") if text(p.get("path")) else None
    try:
        with open(full, encoding="utf-8") as fh:
            st = (parse_packet(fh.read()).get("STAGE") or [""])[0].strip().upper()
    except (OSError, TypeError, UnicodeDecodeError):
        return None
    return {"2F": 2}.get(st, int(st) if st.isdigit() else None)


def _close_recheck(root, gid, stage):
    """rc3 review B3: gates.close.close_check re-run now. Its gate-record checks must PASS on the current files; its packet
    checks (no captured reply waiting, no sent packet unanswered) are applied to this stage's and earlier packets, so a
    later stage's packet in flight does not undo an earlier stage's lock."""
    from gates import close as C
    cc = C.close_check(root, gid)
    bad = [c["check"] for c in cc["checks"] if c["result"] != PASS and c["check"].endswith("PASS and current")]
    idx, _ = load_json_strict(os.path.join(root, "artifacts/packets/index.json"))
    pk = idx.get("packets") if isinstance(idx, dict) and isinstance(idx.get("packets"), list) else []
    g0, _ = load_json_strict(os.path.join(root, "artifacts/gates/G0.json"))
    cap = set(g0.get("captured") or []) if isinstance(g0, dict) and isinstance(g0.get("captured"), list) else set()
    if not isinstance(g0, dict) or "result" not in g0:
        bad.append("G0 record missing")
    for p in pk:
        if not isinstance(p, dict) or any(k in p for k in ("superseded_by", "superseded_reason", "superseded_at")):
            continue
        ps = _packet_stage(root, p)
        if ps is not None and ps > int(stage):
            continue
        if p.get("status") == "sent":
            bad.append(f"sent, not answered: {p.get('id')}")
        if p.get("id") in cap:
            bad.append(f"captured, not promoted: {p.get('id')}")
    return (not bad), (f"close of {gid} re-run now FAILs: {bad[:5]}" if bad else f"close of {gid} re-run PASS")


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
    """[(name, ok, detail)] that must all hold before a lock (also re-checked by the validator). rc2 review B2: every
    applicable, non-circular predicate: readiness, each gate's recorded attempt (gates.attempt.attempt_check), each gate's
    close (gates.close.close_check), the lock precheck (Stage 3), a present owner approval in full (Stage 3), the pin, and the
    Stage 3 technical lock (Stage 4)."""
    from gates import attempt as A
    from gates import close as C
    from gates import readiness as RD
    out = []
    rd = RD.design_readiness_checks(root, "prelock", stage)
    bad = [c["check"] for c in rd["checks"] if c["result"] != PASS]
    out.append(("readiness PASS at prelock, nothing pending", rd["result"] == PASS and rd["counts"].get("PENDING", 0) == 0,
                f"{rd['counts']}" + (f"; failing: {bad[:6]}" if bad else "")))
    for gid in ATTEMPT_GATES[stage]:
        ok, det, _ = gate_record_current(root, gid)
        out.append((f"{gid} PASS and current", ok, det))
        aid = _attempt_of(root, gid)
        oka, deta = A.attempt_check(root, gid, aid) if aid else (False, f"current {gid} record names no attempt")
        out.append((f"{gid} attempt check", oka, deta))
        cc = C.close_check(root, gid)
        badc = [c["check"] for c in cc["checks"] if c["result"] != PASS]
        out.append((f"{gid} close check", cc["result"] == PASS, f"failing: {badc[:5]}" if badc else "close PASS"))
    pin = ref_of(root, PIN)
    out.append(("workflow pin present", pin.get("sha256") is not None, PIN))
    if stage == "3":
        from gates import lockprecheck as LP
        ok, det = LP.current_ok(root)
        out.append(("lock precheck PASS on the current files", ok, det))
        if os.path.exists(os.path.join(root, "artifacts/stage3_owner_approval.json")):
            from gates.common import Gate
            from gates import stage_gates as SG
            g = Gate("G3-approval", root)
            SG.stage3_approval_checks(g)
            bada = [c["check"] for c in g.checks if c["result"] != PASS]
            out.append(("present Stage 3 owner approval valid", not bada, f"failing: {bada[:5]}" if bada else "valid"))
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
    st, _ = load_json_strict(os.path.join(root, H.STATE))
    declared = st.get("run") if isinstance(st, dict) and text(st.get("run")) else None
    if declared is not None and text(run) and run != declared:
        raise Refused(f"--run {run!r} is not this project's declared run {declared!r}")
    pre, rd = preconditions(root, stage)
    bad = [f"{n}: {d}" for n, ok, d in pre if not ok]
    if bad:
        raise Refused(f"Stage {stage} technical lock refused; not every check passed: {bad}")
    from gates import attempt as A
    from gates import close as C
    closes = []
    for gid in ATTEMPT_GATES[stage]:       # the Gate Runner records each close it relied on (rc2 review B2)
        cc = C.close_check(root, gid)
        if cc["result"] != PASS:
            raise Refused(f"Stage {stage} technical lock refused; close of {gid} not PASS")
        closes.append(ref_of(root, C.record_close(root, cc)))
    if declared is None:      # rc3: the first technical lock declares the project's run (identity is always required)
        os.makedirs(os.path.join(root, os.path.dirname(H.STATE)), exist_ok=True)
        st = dict(st) if isinstance(st, dict) else {}
        st["run"] = _run_id(root, run)
        with open(os.path.join(root, H.STATE), "w", encoding="utf-8") as fh:
            json.dump(st, fh, indent=2)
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
           "attempt_records": [dict(ref_of(root, f"{A.ATTEMPT_DIR}/{_attempt_of(root, g)}.json"), gate=g,
                                    attempt_id=_attempt_of(root, g)) for g in ATTEMPT_GATES[stage]],
           "close": closes,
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
    problems += _recomputed(root, stage, rec, t)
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


def _recomputed(root, stage, rec, t):
    """rc2 review B3: nothing in the receipt is taken on trust. The tool/actor strings, the history copy and the ledger line
    only show the bundle is complete; validity comes from recomputing every predicate it records:
      * readiness is re-run now (phase prelock) and must PASS with nothing pending; the recorded readiness record must list
        the same checks, each PASS, with counts that match; every input the recomputed readiness reads is bound in
        `subjects` at its current hash (complete dependency coverage);
      * each bound attempt record passes gates.attempt.attempt_check now and was recorded before the lock;
      * each gate of the stage has a bound close record whose verdict and every check are PASS, recorded before the lock;
      * run and pin identity: the run is the project's declared run (artifacts/handoff/state.json) when one is declared;
        the pin commit is the commit the pin file names."""
    from gates import attempt as A
    from gates import handoff as H
    from gates import readiness as RD
    probs = []
    rd = RD.design_readiness_checks(root, "prelock", stage)
    if rd["result"] != PASS or rd["counts"].get("PENDING", 0):
        probs.append(f"readiness recomputed now is {rd['result']} {rd['counts']}: "
                     f"{[c['check'] for c in rd['checks'] if c['result'] != PASS][:5]}")
    rr = rec.get("readiness") if isinstance(rec.get("readiness"), dict) else {}
    rdoc, err = load_json_strict(os.path.join(root, rr.get("path", ""))) if safe_rel(root, rr.get("path", "") or "") else (None, "missing")
    chk = rdoc.get("checks") if isinstance(rdoc, dict) and isinstance(rdoc.get("checks"), list) else []
    names = [c.get("check") for c in chk if isinstance(c, dict)]
    notpass = [c.get("check") for c in chk if not (isinstance(c, dict) and c.get("result") == PASS)]
    cnt = (rdoc or {}).get("counts") if isinstance(rdoc, dict) else None
    if not chk or notpass or not isinstance(cnt, dict) or cnt.get(PASS) != len(chk) or any(cnt.get(k) for k in (FAIL, "PENDING")):
        probs.append(f"recorded readiness checks are not all PASS or the counts do not match them ({notpass[:4]})")
    if sorted(names) != sorted(c["check"] for c in rd["checks"]):
        probs.append("recorded readiness lists other checks than readiness lists now (a check was dropped or added)")
    subj = {r.get("path"): str(r.get("sha256", "")).lower() for r in rec.get("subjects") or [] if isinstance(r, dict)}
    unbound = [i.get("path") for i in rd["inputs"] if isinstance(i, dict) and i.get("sha256") is not None
               and subj.get(i.get("path")) != str(i.get("sha256")).lower()]
    if unbound:
        probs.append(f"readiness reads files the lock does not bind at their current hash: {unbound[:5]}")
    ars = rec.get("attempt_records") if isinstance(rec.get("attempt_records"), list) else []
    by = {a.get("gate"): a for a in ars if isinstance(a, dict)}
    for gid in ATTEMPT_GATES[stage]:
        a = by.get(gid)
        if not (isinstance(a, dict) and ref_current(root, {"path": a.get("path"), "sha256": a.get("sha256")})
                and a.get("path") == f"{A.ATTEMPT_DIR}/{a.get('attempt_id')}.json"):
            probs.append(f"{gid}: no current attempt record bound")
            continue
        ok, det = A.attempt_check(root, gid, a.get("attempt_id"))
        at, _ = load_json_strict(os.path.join(root, a["path"]))
        ta = _ts((at or {}).get("checked_at_utc")) if isinstance(at, dict) else None
        if not ok:
            probs.append(f"{gid}: {det}")
        elif t is None or ta is None or ta > t:
            probs.append(f"{gid}: attempt recorded after the lock")
    cl = rec.get("close") if isinstance(rec.get("close"), list) else []
    for gid in ATTEMPT_GATES[stage]:
        refs = [c for c in cl if isinstance(c, dict) and os.path.basename(str(c.get("path", ""))).startswith(gid + "-")]
        if not refs:
            probs.append(f"no close record of {gid} bound")
            continue
        ok, det = _close_ok(root, refs[-1], gid, before=t)
        if not ok:
            probs.append(det)
        # rc3 review B3: the close predicate is re-run now (gates.close.close_check), scoped to this stage's packets
        okc, detc = _close_recheck(root, gid, stage)
        if not okc:
            probs.append(detc)
    if stage == "3":
        from gates import lockprecheck as LP
        lpr = rec.get("lockprecheck") if isinstance(rec.get("lockprecheck"), dict) else {}
        lrec, _ = load_json_strict(os.path.join(root, lpr.get("path", ""))) if safe_rel(root, lpr.get("path", "") or "") else (None, "")
        lchk = [c for c in (lrec.get("checks") if isinstance(lrec, dict) and isinstance(lrec.get("checks"), list) else [])
                if isinstance(c, dict)]
        # rc3 review B3: whether a check counts is decided by the tool's NOT_COUNTED list, never by the record's flag
        lbad = [c.get("check") for c in lchk if _lp_counted(LP, c) and c.get("result") != PASS]
        if not isinstance(lrec, dict) or not lchk or lbad or lrec.get("failing") or (lrec.get("readiness") or {}).get("result") != PASS:
            probs.append(f"recorded lock precheck has failing counted checks or no checks ({lbad[:4]})")
        # rc3 review B3: the fixture exercise is re-run now; the recorded check names must be exactly the required ones
        now = LP.fixture_exercise(root)
        if now.get("result") != PASS:
            probs.append(f"lock precheck re-run now FAILs: {now.get('failing', [])[:4]}")
        want = sorted((c["gate"], c["check"]) for c in now.get("checks", []))
        have = sorted((c.get("gate"), c.get("check")) for c in lchk)
        if want != have:
            probs.append(f"recorded lock precheck does not list the required checks (missing {sorted(set(want) - set(have))[:3]}, "
                         f"extra {sorted(set(have) - set(want))[:3]})")
    # rc3 review: run identity is always required. The first technical lock declares the run in artifacts/handoff/state.json
    # (when the project has none); every receipt must name exactly that run.
    st, _ = load_json_strict(os.path.join(root, H.STATE))
    declared = st.get("run") if isinstance(st, dict) and text(st.get("run")) else None
    if declared is None:
        probs.append(f"run identity: no run declared in {H.STATE}")
    elif rec.get("run") != declared:
        probs.append(f"run {rec.get('run')!r} is not this project's run {declared!r}")
    pobj, _ = load_json_strict(os.path.join(root, PIN))
    pin = rec.get("pin") if isinstance(rec.get("pin"), dict) else {}
    if not (isinstance(pobj, dict) and pin.get("path") == PIN and pin.get("commit") == pobj.get("commit") and text(pin.get("commit"))):
        probs.append("pin identity: the receipt's pin is not artifacts/workflow_pin.json at the commit it names")
    return probs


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
