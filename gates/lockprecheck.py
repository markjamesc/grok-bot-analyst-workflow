"""Lock precheck (slimming review change 9; owner rule: no lock card until the next stage's entry gates pass on the exact files): no Stage 3 lock card until the next stage's entry gates
pass on the exact files being locked.

The real G4a and G4b gate functions are run on a scratch mirror of the locked fixtures: every implementation's fixture
output is the fixture's own worked answer (worked answer versus itself), and every reconciliation output is a locked
worked answer that carries that output's keys and tolerance fields. So the keys, tolerance shape and CSV shape that
G4a/G4b will read at Stage 4 are proved on the exact fixture bytes before the owner sees a card (case02 v04: a bare-float
tolerance and blank F1 keys reached the lock card and failed only at Stage 4).

Only checks that cannot hold before the design is locked are not counted, and each is named:
  - "G3 PASS and current (design locked)": the design is being locked now;
  - "Stage 4 snapshot is the one G3S checked": no Stage 4 run exists yet;
  - "G4a PASS and current" (in G4b): the mirror G4a is not a recorded gate run.
Every other G4a and G4b check must PASS.

Record: artifacts/stage3/lockprecheck/LP-<UTC stamp>.json (write-once) and artifacts/stage3/lockprecheck.json (the
current copy). It binds both design files (the pin's stage3_locked_design.json and stage3_grok_design.json) and every fixture input and worked answer by sha256.
`gates.receipt check --stage 3` prints no lock card, `gates.approval approve --stage 3` refuses, and G3 FAILs unless the
current record is a PASS on the current files, made before the approval.

usage: python3 -m gates.lockprecheck <root>
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

from gates import reconcile
from gates.common import FAIL, PASS, load_json_strict, now_utc, ref_current, ref_of, safe_rel, text, write_once

CURRENT = "artifacts/stage3/lockprecheck.json"
HISTORY_DIR = "artifacts/stage3/lockprecheck"
GROK_DESIGN = "artifacts/stage3_grok_design.json"
LOCKED_DESIGN = "artifacts/stage3_locked_design.json"
NOT_COUNTED = {
    "G4a": {"G3 PASS and current (design locked)": "the design is being locked now",
            "Stage 3 technical lock valid": "the technical lock is made after this precheck",
            "Stage 4 snapshot is the one G3S checked": "no Stage 4 run exists before the lock"},
    "G4b": {"G3 PASS and current (design locked)": "the design is being locked now",
            "Stage 3 technical lock valid": "the technical lock is made after this precheck",
            "Stage 4 snapshot is the one G3S checked": "no Stage 4 run exists before the lock",
            "G4a PASS and current": "the mirror G4a run is not a recorded gate run"},
}


def _copy(root, mirror, rel):
    src = safe_rel(root, rel)
    if src is None or not os.path.isfile(src):
        return False
    dst = os.path.join(mirror, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copyfile(src, dst)
    return True


def _header(root, ref):
    full = safe_rel(root, ref.get("path")) if isinstance(ref, dict) else None
    try:
        with open(full, "r", encoding="utf-8") as fh:
            return [h.strip().strip('"') for h in fh.readline().rstrip("\r\n").split(",")]
    except (OSError, TypeError, UnicodeDecodeError):
        return []


def run(root):
    """Returns the lock precheck record (not written): the fixture exercise plus the shared readiness checks at the
    prelock phase (FIX_PLAN_v01 item 1). The fixture exercise never calls readiness, and readiness never calls the
    lock precheck, so there is no recursion."""
    from gates import readiness as RD
    rec = fixture_exercise(root)
    rd = RD.design_readiness_checks(root, "prelock", "3")
    rec["readiness"] = {"phase": rd["phase"], "result": rd["result"], "counts": rd["counts"],
                        "failing": [c["check"] for c in rd["checks"] if c["result"] != PASS]}
    rec["failing"] = rec["failing"] + [f"Readiness: {c}" for c in rec["readiness"]["failing"]]
    if rd["result"] != PASS:
        rec["result"] = FAIL
    known = {(i.get("path"), i.get("sha256")) for i in rec["inputs"]}
    rec["inputs"] += [i for i in rd["inputs"] if isinstance(i, dict) and i.get("sha256") and (i.get("path"), i.get("sha256")) not in known
                      and not str(i.get("path", "")).startswith(CURRENT[:-5])]
    return rec


def fixture_exercise(root):
    """The G4a/G4b rehearsal on a mirror of the locked fixtures (extracted from run(); FIX_PLAN_v01 item 1)."""
    from gates import stage_gates as SG
    problems, inputs = [], []
    d, err = load_json_strict(os.path.join(root, GROK_DESIGN))
    d = d if isinstance(d, dict) and not err else {}
    for rel in (LOCKED_DESIGN, GROK_DESIGN):
        r = ref_of(root, rel)
        inputs.append(r)
        if r["sha256"] is None:
            problems.append(f"{rel} missing")
    fx = d.get("fixtures") if isinstance(d.get("fixtures"), list) else []
    outs = (d.get("reconciliation") or {}).get("outputs") if isinstance(d.get("reconciliation"), dict) else None
    outs = outs if isinstance(outs, list) else []
    if not fx:
        problems.append(f"no fixtures declared in {GROK_DESIGN}")
    checks = []
    with tempfile.TemporaryDirectory(prefix="lockprecheck-") as mirror:
        _copy(root, mirror, GROK_DESIGN)
        fixtures = {}
        for f in fx:
            f = f if isinstance(f, dict) else {}
            for part in ("input", "worked_answer"):
                r = f.get(part)
                if isinstance(r, dict) and text(r.get("path")):
                    inputs.append({"path": r["path"], "sha256": str(r.get("sha256") or "").lower()})
                    if not (ref_current(root, r) and _copy(root, mirror, r["path"])):
                        problems.append(f"fixture {f.get('id')}: {part} {r.get('path')} not current")
            wa = f.get("worked_answer")
            if isinstance(wa, dict) and text(wa.get("path")):
                fixtures[f.get("id")] = {"path": wa["path"], "sha256": wa.get("sha256")}
        outputs = {}
        for o in outs:
            o = o if isinstance(o, dict) else {}
            need = set(o.get("keys") or []) | set(((o.get("tolerance") or {}).get("fields") or []) if isinstance(o.get("tolerance"), dict) else [])
            hit = next((wa for wa in fixtures.values() if need and need <= set(_header(root, wa))), None)
            if hit is None:
                problems.append(f"output {o.get('name')}: no locked worked answer carries its keys/tolerance fields {sorted(need)}; "
                                "G4b cannot be rehearsed on the fixtures")
                continue
            outputs[o.get("name")] = hit
        rec_o = {"fixtures": {i: dict(fixtures) for i in SG.IMPLS}, "outputs": {i: dict(outputs) for i in SG.IMPLS}}
        os.makedirs(os.path.join(mirror, "artifacts/stage4"), exist_ok=True)
        with open(os.path.join(mirror, SG.OUTPUTS), "w", encoding="utf-8") as fh:
            json.dump(rec_o, fh)
        for gid, fn in (("G4a", SG.g4a), ("G4b", SG.g4b)):
            try:
                rec = fn(mirror)
            except Exception as e:  # noqa: BLE001 - a gate that crashes on the locked fixtures is a FAIL here, as at Stage 4
                checks.append({"gate": gid, "check": f"{gid} runs on the locked fixtures", "result": FAIL,
                               "detail": f"{gid} crashed: {type(e).__name__}: {e}", "counted": True})
                continue
            checks.append({"gate": gid, "check": f"{gid} runs on the locked fixtures", "result": PASS, "detail": "ran", "counted": True})
            for c in rec["checks"]:
                why = NOT_COUNTED[gid].get(c["check"])
                checks.append({"gate": gid, "check": c["check"], "result": c["result"], "detail": c.get("detail", ""),
                               "counted": why is None, **({"not_counted_reason": why} if why else {})})
    counted = [c for c in checks if c["counted"]]
    ok = not problems and bool(counted) and all(c["result"] == PASS for c in counted) \
        and any(c["gate"] == "G4a" and c["check"].endswith("matches worked answer") for c in counted) \
        and any(c["gate"] == "G4b" and c["check"].endswith("exact match") for c in counted)
    dedup = list({(r["path"], r["sha256"]): r for r in inputs if isinstance(r, dict) and r.get("path")}.values())
    return {"tool": "lockprecheck", "result": PASS if ok else FAIL, "checked_at_utc": now_utc(), "inputs": dedup,
            "problems": problems, "checks": checks,
            "failing": problems + [f"{c['gate']}: {c['check']}" for c in counted if c["result"] != PASS]}


def record(root, rec):
    """Write the record once under HISTORY_DIR and as the current copy. Returns the history ref."""
    stamp = rec["checked_at_utc"].replace("-", "").replace(":", "")
    n, rel = 0, None
    while True:
        rel = f"{HISTORY_DIR}/LP-{stamp}{'-' + str(n) if n else ''}.json"
        if not os.path.exists(os.path.join(root, rel)):
            break
        n += 1
    data = (json.dumps(rec, indent=1, sort_keys=True) + "\n").encode("utf-8")
    os.makedirs(os.path.join(root, HISTORY_DIR), exist_ok=True)
    write_once(os.path.join(root, rel), data)
    cur = os.path.join(root, CURRENT)
    tmp = cur + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, cur)
    return ref_of(root, rel)


def history_ref(root):
    """{path, sha256} of the write-once history record whose bytes equal the current copy, or None."""
    cur = ref_of(root, CURRENT)
    d = os.path.join(root, HISTORY_DIR)
    if cur["sha256"] is None or not os.path.isdir(d):
        return None
    for name in sorted(os.listdir(d), reverse=True):
        r = ref_of(root, f"{HISTORY_DIR}/{name}")
        if r["sha256"] == cur["sha256"]:
            return r
    return None


def current_ok(root, ref=None, before=None):
    """(ok, detail): the lock precheck (the history record `ref`, or the current copy) is a PASS whose inputs are all
    still the current files, recorded no later than `before` (UTC 'YYYY-MM-DDTHH:MM:SSZ' or ISO with offset)."""
    from gates.approval import _ts
    rel = ref.get("path") if isinstance(ref, dict) else CURRENT
    if isinstance(ref, dict) and not ref_current(root, ref):
        return False, f"lock precheck record {rel} missing or changed"
    full = safe_rel(root, rel) if text(rel) else None
    rec, err = load_json_strict(full) if full and os.path.exists(full) else (None, "missing")
    if err or not isinstance(rec, dict):
        return False, f"no lock precheck record ({rel}: {err}); run python3 -m gates.lockprecheck <root> before any Stage 3 card"
    if rec.get("tool") != "lockprecheck" or rec.get("result") != PASS:
        return False, f"lock precheck result {rec.get('result')!r}: {rec.get('failing', [])[:4]}"
    ins = rec.get("inputs")
    stale = [i.get("path") for i in ins if not ref_current(root, i)] if isinstance(ins, list) and ins else ["(no inputs)"]
    if stale or not {LOCKED_DESIGN, GROK_DESIGN} <= {i.get("path") for i in ins if isinstance(i, dict)}:
        return False, f"files changed since the lock precheck: {stale[:4]}"
    if before is not None:
        a, b = _ts(rec.get("checked_at_utc")), _ts(before)
        if a is None or b is None or a > b:
            return False, f"lock precheck at {rec.get('checked_at_utc')} is not before {before}"
    return True, f"lock precheck PASS at {rec.get('checked_at_utc')} on the current files"


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) != 1 or not os.path.isdir(a[0]):
        print(__doc__)
        return 2
    rec = run(a[0])
    ref = record(a[0], rec)
    print(json.dumps({"result": rec["result"], "record": ref, "failing": rec["failing"],
                      "counted_checks": sum(1 for c in rec["checks"] if c["counted"])}, indent=1))
    return 0 if rec["result"] == PASS else 1


if __name__ == "__main__":
    sys.exit(main())
