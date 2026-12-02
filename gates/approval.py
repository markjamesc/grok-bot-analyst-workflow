"""Owner approvals for Stage 3 (design) and Stage 5 (finish package), hardened like the Stage 1-2 lock
(slimming review sections 2C and 4C, change 4; probes P1-P4 on pin 194cbf6 showed refusal text and a 2020 timestamp
both PASSing G3 and G5 through the bare `approval_ok()`).

Commands (exit 0 ok, 1 refused, 2 usage):
  python3 -m gates.approval capture <root> --stage 2F|3|5 --id <ID> --timestamp <ISO, seconds, zone> --text-file <file>
          [--label "REHEARSAL MOCK"]
      writes captures/stage<N>_owner/<ID>.txt (write-once, read-only): the owner's exact words.
  python3 -m gates.approval approve <root> --stage 3 --capture <ID> --quote <text>
          --expect-sha256 <locked design sha256>,<Grok design sha256>
  python3 -m gates.approval approve <root> --stage 5 --capture <ID> --quote <text>
          --expect-sha256 <interpretation status sha256>,<claims ledger sha256>
      writes artifacts/stage3_owner_approval.json / artifacts/stage5_owner_approval.json (write-once). Refuses unless
      the quote is in the owner capture and is a plain approval (not negated or conditional), the structured-receipt
      precheck (gates/receipt.py) PASSes with the expected hashes from the owner card, and the capture time is strictly
      later than the previous stage (R run_state completion of framing / execution; Stage 3 also after the Stage 2
      owner lock) and not in the future.

The same rules are checked inside G3, G5 and G6 by owner_approval_checks(); the older approval checks stay as they were.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys

from gates import receipt as RC
from gates import stakeholder as SH
from gates.common import FAIL, PASS, load_json_strict, ref_current, ref_of, sha256_file, text, write_json_atomic

APPROVAL = {"3": "artifacts/stage3_owner_approval.json", "5": "artifacts/stage5_owner_approval.json"}
CAPTURE_STAGES = ("2F", "3", "5")   # rc2 B1: an escalated Stage 2F owner decision is captured here too (gates.feasibility_ruling)
PRIOR_STEP = {"3": "framing", "5": "execution"}   # the approval must be strictly later than this R step's completion
RUN_STATE = "artifacts/procedure/run_state.json"
CLAIMS = "artifacts/stage5_claims.json"


def capture_dir(stage):
    return f"captures/stage{stage}_owner"


def _ts(value):
    if not isinstance(value, str) or not SH.SECONDS_TS_RE.match(value):
        return None
    try:
        return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def prior_step_completed_at(root, stage):
    st, err = load_json_strict(os.path.join(root, RUN_STATE))
    steps = st.get("completed_steps") if isinstance(st, dict) and isinstance(st.get("completed_steps"), dict) else {}
    s = steps.get(PRIOR_STEP[stage]) if isinstance(steps.get(PRIOR_STEP[stage]), dict) else {}
    return _ts(s.get("completed_at_utc"))


def _stage2_lock_time(root):
    lk, err = load_json_strict(os.path.join(root, SH.lock_rel("2")))
    rec, err2 = load_json_strict(os.path.join(root, SH.record_rel("2")))
    if err or err2 or not isinstance(lk, dict) or not isinstance(rec, dict):
        return None
    c = next((c for c in rec.get("captures", []) if isinstance(c, dict) and c.get("id") == lk.get("capture")), None)
    return SH.parse_ts(c.get("timestamp")) if c else None


def _stage4_lock_time(root):
    from gates import techlock as TL
    return TL.lock_time(root, "4")


def previous_stage_time(root, stage):
    """(time, basis): when the previous stage was done. The R run_state completion of the previous step when recorded;
    Stage 3 also never earlier than the Stage 2 owner lock capture. Without R run_state, Stage 5 uses the time of a valid
    Stage 4 technical lock (FIX_PLAN_v01 item 5: the old fallback to the Stage 3 owner approval is removed; G5, G5P and G6
    also require the valid Stage 4 technical lock itself). None when nothing records it
    (the approval then FAILs)."""
    r = prior_step_completed_at(root, stage)
    if stage == "3":
        cands = [(t, b) for t, b in ((r, f"R {PRIOR_STEP[stage]} completion"), (_stage2_lock_time(root), "Stage 2 owner lock"))
                 if t is not None]
        return max(cands, key=lambda x: x[0]) if cands else (None, "nothing records Stage 2 as done")
    if r is not None:
        return r, f"R {PRIOR_STEP[stage]} completion"
    t = _stage4_lock_time(root)
    return (t, "Stage 4 technical lock") if t is not None else (None, "nothing records Stage 4 as done")


def read_capture(root, ref):
    """(header, body) of an owner capture named by {path, sha256}, or (None, None)."""
    if not (isinstance(ref, dict) and ref_current(root, ref)):
        return None, None
    with open(os.path.join(root, ref["path"]), "rb") as fh:
        return SH.parse_capture(fh.read())


def owner_approval_checks(g, root, ap, stage, label):
    """Hardened approval checks, added beside the existing exact-hash checks (none of which is removed)."""
    ap = ap if isinstance(ap, dict) else {}
    q = ap.get("approval_text")
    cap = ap.get("capture")
    h, body = read_capture(root, cap)
    ok_cap = (h is not None and h.get("SPEAKER") == "owner" and h.get("STAGE") == stage
              and isinstance(cap, dict) and str(cap.get("path", "")).startswith(capture_dir(stage) + "/"))
    g.add(f"{label}: owner's own words captured", ok_cap,
          f"capture {{path, sha256}} under {capture_dir(stage)}/, current, speaker owner, stage {stage}")
    g.add(f"{label}: approval text is in the owner capture", ok_cap and SH._in(q, body), "approval_text found in the capture")
    g.add(f"{label}: plain approval words", SH.plain_lock(q),
          "approve/lock/confirm/agree/go ahead/sign off/accept, not negated or conditional (refusal text never approves)")
    t = _ts(ap.get("approval_timestamp"))
    g.add(f"{label}: timestamp with seconds equals the capture time", t is not None and ok_cap and _ts(h.get("TIMESTAMP")) == t,
          "approval_timestamp has seconds and a zone and equals the capture TIMESTAMP")
    prior, basis = previous_stage_time(root, stage)
    now = datetime.datetime.now(datetime.timezone.utc)
    g.add(f"{label}: strictly later than the previous stage and not in the future",
          t is not None and prior is not None and t > prior and t <= now,
          f"approval {t} must be strictly after {basis} {prior} and not after now")
    ok_pc, det_pc = RC.recorded_precheck_ok(root, ap, stage)
    g.add(f"{label}: structured receipt checked before the approval", ok_pc, det_pc)
    if stage == "3":
        # Change 9: the approval cites the lock precheck record it was made after; that record is a PASS on the current files.
        from gates import lockprecheck as LP
        lp = ap.get("lockprecheck")
        ok_lp, det_lp = LP.current_ok(root, ref=lp, before=ap.get("approval_timestamp")) if isinstance(lp, dict) \
            else (False, "approval cites no lock precheck record (lockprecheck {path, sha256})")
        g.add(f"{label}: lock precheck (G4a/G4b on the exact fixtures) PASS before the approval", ok_lp, det_lp)


# ------------------------------------------------------------------------------------------------ tool (writes)
def capture(root, stage, cid, timestamp, chat_bytes, label=None):
    if stage not in CAPTURE_STAGES:
        raise SH.Refused("--stage 2F, 3 or 5")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", cid or ""):
        raise SH.Refused("capture id: letters, digits, _ . - only")
    if _ts(timestamp) is None:
        raise SH.Refused("timestamp must be ISO 8601 with seconds and a zone, e.g. 2026-11-29T11:40:12-06:00")
    try:
        chat_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise SH.Refused("text is not UTF-8") from None
    if not chat_bytes.strip():
        raise SH.Refused("text is empty")
    if label is not None and label != SH.MOCK_LABEL:
        raise SH.Refused(f"the only label is \"{SH.MOCK_LABEL}\" (rehearsal)")
    rel = f"{capture_dir(stage)}/{cid}.txt"
    full = os.path.join(root, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    head = f"CAPTURE_ID: {cid}\nSTAGE: {stage}\nSPEAKER: owner\nTIMESTAMP: {timestamp}\n" + (f"LABEL: {label}\n" if label else "")
    with open(full, "xb") as fh:
        fh.write(head.encode("utf-8") + b"---\n" + chat_bytes)
    os.chmod(full, 0o444)
    return {"path": rel, "sha256": sha256_file(full)}


def approve(root, stage, cid, quote, expect):
    if stage not in APPROVAL:
        raise SH.Refused("--stage 3 or 5")
    out = os.path.join(root, APPROVAL[stage])
    if os.path.exists(out):
        raise SH.Refused(f"{APPROVAL[stage]} exists; a new approval is a new version (supersede it first)")
    cref = ref_of(root, f"{capture_dir(stage)}/{cid}.txt")
    h, body = read_capture(root, cref)
    if h is None or h.get("SPEAKER") != "owner":
        raise SH.Refused(f"capture {cid} is not an owner capture under {capture_dir(stage)}/")
    if not SH._in(quote, body):
        raise SH.Refused(f"the quote is not in capture {cid}")
    if not SH.plain_lock(quote):
        raise SH.Refused("the quote is not a plain approval (refusal, negated or conditional words never approve)")
    t, (prior, basis) = _ts(h.get("TIMESTAMP")), previous_stage_time(root, stage)
    if t is None or prior is None or not t > prior or t > datetime.datetime.now(datetime.timezone.utc):
        raise SH.Refused(f"capture time {t} must be strictly after {basis} {prior} and not in the future")
    pc = RC.precheck_record(root, stage, expect)
    if pc["result"] != PASS:
        raise SH.Refused(f"structured-receipt precheck FAIL for Stage {stage}: {pc['failing']}")
    rec = {"approval_text": quote, "approval_timestamp": h["TIMESTAMP"], "capture": cref}
    if stage == "3":
        rec.update(design_sha256=pc["receipts"][0]["sha256"], grok_design_sha256=pc["receipts"][1]["sha256"])
    else:
        c, err = load_json_strict(os.path.join(root, CLAIMS))
        dl = c.get("deliverables") if isinstance(c, dict) and isinstance(c.get("deliverables"), list) else []
        rec.update(claims_sha256=pc["receipts"][1]["sha256"],
                   deliverables=[ref_of(root, d.get("path")) for d in dl if isinstance(d, dict) and text(d.get("path"))])
    rec["receipt_precheck"] = pc
    if stage == "3":
        from gates import lockprecheck as LP
        ok_lp, det_lp = LP.current_ok(root, before=h["TIMESTAMP"])
        if not ok_lp:
            raise SH.Refused(f"lock precheck (G4a/G4b on the exact fixtures) not PASS before the approval: {det_lp}")
        rec["lockprecheck"] = LP.history_ref(root)
    write_json_atomic(rec, out)
    return rec


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) < 2 or a[0] not in ("capture", "approve") or not os.path.isdir(a[1]):
        print(__doc__)
        return 2
    try:
        _, o = SH._args(a[2:])
        stage = o.get("stage")
        if stage not in (CAPTURE_STAGES if a[0] == "capture" else APPROVAL):
            raise SH.Refused("--stage 2F, 3 or 5 (capture); 3 or 5 (approve)")
        if a[0] == "capture":
            with open(o["text_file"], "rb") as fh:
                res = capture(a[1], stage, o["id"], o["timestamp"], fh.read(), o.get("label"))
        else:
            if not text(o.get("expect_sha256")):
                raise SH.Refused("--expect-sha256 <hashes from the owner card> is required")
            res = approve(a[1], stage, o["capture"], o["quote"], RC.LIST_SEP.split(o["expect_sha256"].strip()))
    except (SH.Refused, KeyError, FileNotFoundError, FileExistsError) as e:
        print(json.dumps({"result": "REFUSED", "error": f"{type(e).__name__}: {e}"}))
        return 1
    print(json.dumps({"result": "OK", a[0]: res}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
