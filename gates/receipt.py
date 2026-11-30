"""Structured receipt step (lock-receipt step, slimming review 2026-11-23 sections 1C, 2C, 3C, 4C and change 2).

The owning role writes the stage receipt JSON first (Stage 1 decision, Stage 2 framing, Stage 3 locked design and Grok
design, Stage 4 validation status, Stage 5 interpretation status and claims ledger). A deterministic renderer writes
the readable view from the receipt bytes. Before any owner lock (Stages 1-2) or owner approval (Stages 3 and 5) the
receipt is checked here; the lock and approval tools refuse unless this precheck PASSes, and they record the precheck
so G1, G2, G3, G5 and G6 can verify that the locked or approved receipt is the one that was checked.

Commands (exit 0 PASS / written, 1 FAIL / refused, 2 usage):
  python3 -m gates.receipt render <root> --stage 1|2|3|4|5     # writes docs/receipts/<receipt name>.md for each receipt
  python3 -m gates.receipt check  <root> --stage 1|2|3|4|5 [--expect-sha256 <64 hex>[,<64 hex>]]
      prints the owner card (path, bytes, sha256 of each receipt and view, generated from the files) and every check.
      The card is printed only when every check PASSes; at Stage 3 that includes a current lock precheck PASS
      (python3 -m gates.lockprecheck: G4a/G4b on the exact fixtures, change 9).

A view is never typed: it is render(receipt), byte for byte, and names the receipt's sha256 and bytes. An edited
view, a missing view, or a view of an older receipt fails the precheck. Hashes on the card come from the files; an
expected hash that is shortened, mistyped or stale is refused.
"""
from __future__ import annotations

import json
import os
import re
import sys

from gates.common import FAIL, PASS, HEX64, load_json_strict, now_utc, ref_of, safe_rel, sha256_bytes, text

RECEIPTS = {
    "1": ["artifacts/stage1_decision.json"],
    "2": ["artifacts/stage2_framing.json"],
    "3": ["artifacts/stage3_locked_design.json", "artifacts/stage3_grok_design.json"],
    "4": ["artifacts/stage4_validation_status.json"],
    "5": ["artifacts/stage5_interpretation_status.json", "artifacts/stage5_claims.json"],
}
R_STEP = {"artifacts/stage1_decision.json": "start", "artifacts/stage2_framing.json": "framing",
          "artifacts/stage3_locked_design.json": "design", "artifacts/stage4_validation_status.json": "execution",
          "artifacts/stage5_interpretation_status.json": "finish"}
# Fields the Grok gates read from each receipt (gates/README.md inputs table). The owning role's packet asks for them.
GROK_FIELDS = {
    "artifacts/stage1_decision.json": ("decision_statement", "decision_owner", "agreed_question", "actions_per_result", "limits",
                                       "sources"),
    "artifacts/stage2_framing.json": ("analytical_question", "question_id", "population", "window", "metric", "threshold",
                                      "capacity_stance", "review_subjects", "sources"),
    "artifacts/stage3_grok_design.json": ("fixtures", "reconciliation", "early_checks", "decision_flip_fixtures", "review_subjects"),
    "artifacts/stage5_claims.json": ("deliverables", "claims"),
}
VIEW_DIR = "docs/receipts"
LIST_SEP = re.compile(r"\s*,\s*")


def view_rel(receipt_rel):
    return f"{VIEW_DIR}/{os.path.basename(receipt_rel)[:-len('.json')]}.md"


def render(receipt_rel, raw):
    """The readable view of a receipt: deterministic in the receipt bytes (key order kept, values as JSON)."""
    obj = json.loads(raw.decode("utf-8"))
    out = [f"# Receipt view: {receipt_rel}", "",
           f"Rendered from the receipt bytes by gates/receipt.py. Do not edit; re-render after any receipt change.", "",
           f"- receipt: {receipt_rel}", f"- sha256: {sha256_bytes(raw)}", f"- bytes: {len(raw)}", ""]
    for k, v in obj.items():
        out.append(f"## {k}")
        out.append("")
        if isinstance(v, str):
            out.append(v)
        else:
            out.append("```json")
            out.append(json.dumps(v, indent=2, ensure_ascii=False))
            out.append("```")
        out.append("")
    return ("\n".join(out).rstrip("\n") + "\n").encode("utf-8")


def _read(root, rel):
    full = safe_rel(root, rel)
    if full is None or not os.path.isfile(full):
        return None
    with open(full, "rb") as fh:
        return fh.read()


def precheck(root, stage, expect=None):
    """List of {check, result, detail} for one stage's receipts and views. expect: list of expected sha256 or None."""
    from gates import methodology as M
    from gates import procedure as P
    from gates.rsem import RError
    checks = []

    def add(name, ok, detail=""):
        checks.append({"check": name, "result": PASS if ok else FAIL, "detail": detail})

    rels = RECEIPTS.get(str(stage))
    if not rels:
        add("Receipt stage known", False, f"stage {stage} not in {sorted(RECEIPTS)}")
        return checks
    if expect is not None:
        add("Expected hashes given for every receipt", len(expect) == len(rels) and all(HEX64.match(e or "") for e in expect),
            f"{len(rels)} full lowercase sha256 values in receipt order {rels}; a shortened or typed hash is refused")
    for i, rel in enumerate(rels):
        raw = _read(root, rel)
        add(f"{rel}: receipt built by the owning role", raw is not None and len(raw) > 0, "the receipt JSON exists and is not empty")
        if not raw:
            continue
        obj, err = load_json_strict(os.path.join(root, rel))
        add(f"{rel}: strict JSON object", err is None and isinstance(obj, dict), err or "parses; no duplicate keys, NaN or Infinity")
        if err or not isinstance(obj, dict):
            continue
        for f in GROK_FIELDS.get(rel, ()):
            v = obj.get(f)
            add(f"{rel}: field {f}", v is not None and v != "" and v != [] and v != {}, f"{f} present and not empty")
        step = R_STEP.get(rel)
        if step:
            try:
                rec = P.read_artifact_safe(os.path.join(os.path.realpath(root), rel))
                for c in P.validate_stage_receipt(step, rec, root):
                    add(f"{rel}: R {c['check']}", c["result"] == PASS, c.get("detail", ""))
            except (RError, P.Stop) as e:
                add(f"{rel}: R receipt checks ran", False, str(e))
        sha = sha256_bytes(raw)
        if expect is not None and i < len(expect):
            add(f"{rel}: owner card hash equals the file", (expect[i] or "") == sha, f"expected {expect[i]!r}; file {sha}")
        vrel = view_rel(rel)
        vraw = _read(root, vrel)
        add(f"{vrel}: view rendered from the current receipt", vraw is not None and vraw == render(rel, raw),
            "view == render(receipt) byte for byte" if vraw is not None else f"{vrel} missing; run gates.receipt render")
    if str(stage) == "3":
        # FIX_PLAN_v01 item 1: the card check runs the same readiness checks as G3 (incl. operations ledger, review
        # coverage and closure), at the prelock phase: nothing PENDING, so no card prints while G3 would still FAIL.
        from gates import readiness as RD
        rd = RD.design_readiness_checks(root, "prelock", "3")
        checks.extend(RD.as_gate_checks(rd))
    if str(stage) == "3":
        # Change 9 (owner rule: no lock card until the next stage's entry gates pass on the exact files): no Stage 3 lock card until G4a/G4b pass on the exact fixtures.
        from gates import lockprecheck as LP
        ok_lp, det_lp = LP.current_ok(root)
        add("Lock precheck: G4a/G4b PASS on the exact fixtures (no Stage 3 card before it)", ok_lp, det_lp)
    return checks


def precheck_record(root, stage, expect=None):
    """The record a lock or approval stores: result, the checked receipts and views, the time. Raises nothing."""
    checks = precheck(root, stage, expect)
    ok = bool(checks) and all(c["result"] == PASS for c in checks)
    rels = RECEIPTS.get(str(stage), [])
    return {"result": PASS if ok else FAIL, "stage": str(stage), "receipts": [ref_of(root, r) for r in rels],
            "views": [ref_of(root, view_rel(r)) for r in rels], "checked_at_utc": now_utc(),
            "failing": [c["check"] for c in checks if c["result"] != PASS]}


def recorded_precheck_ok(root, rec, stage):
    """(ok, detail): a lock/approval's stored precheck is PASS and its receipts and views are still the current files,
    and each view is still render(receipt)."""
    pc = rec.get("receipt_precheck") if isinstance(rec, dict) else None
    if not isinstance(pc, dict):
        return False, "receipt_precheck missing: the lock/approval was not made through the receipt precheck"
    rels = RECEIPTS.get(str(stage), [])
    if pc.get("result") != PASS or str(pc.get("stage")) != str(stage):
        return False, f"receipt_precheck result {pc.get('result')!r} for stage {pc.get('stage')!r}"
    got = {r.get("path"): r.get("sha256") for r in pc.get("receipts", []) if isinstance(r, dict)}
    vgot = {r.get("path"): r.get("sha256") for r in pc.get("views", []) if isinstance(r, dict)}
    for rel in rels:
        raw = _read(root, rel)
        if raw is None or got.get(rel) != sha256_bytes(raw):
            return False, f"{rel} changed since the precheck (or was not checked)"
        vraw = _read(root, view_rel(rel))
        if vraw is None or vgot.get(view_rel(rel)) != sha256_bytes(vraw) or vraw != render(rel, raw):
            return False, f"{view_rel(rel)} is not the checked render of the current receipt"
    return True, "precheck PASS; receipts and views unchanged"


def render_views(root, stage):
    out = []
    for rel in RECEIPTS[str(stage)]:
        raw = _read(root, rel)
        if raw is None:
            raise FileNotFoundError(f"{rel} missing: the owning role writes the receipt first")
        json.loads(raw.decode("utf-8"))
        data = render(rel, raw)
        full = os.path.join(root, view_rel(rel))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        if os.path.exists(full):
            with open(full, "rb") as fh:
                if fh.read() == data:
                    out.append(ref_of(root, view_rel(rel)))
                    continue
            if not os.access(full, os.W_OK):
                raise PermissionError(f"{view_rel(rel)} is sealed and differs; the receipt changed after sealing")
        with open(full, "wb") as fh:
            fh.write(data)
        out.append(ref_of(root, view_rel(rel)))
    return out


def card(root, stage):
    rows = []
    for rel in RECEIPTS[str(stage)]:
        for r in (rel, view_rel(rel)):
            raw = _read(root, r)
            rows.append({"path": r, "bytes": len(raw) if raw is not None else None,
                         "sha256": sha256_bytes(raw) if raw is not None else None})
    return rows


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) < 4 or a[0] not in ("render", "check") or not os.path.isdir(a[1]) or "--stage" not in a:
        print(__doc__)
        return 2
    root = a[1]
    stage = a[a.index("--stage") + 1] if a.index("--stage") + 1 < len(a) else None
    if stage not in RECEIPTS:
        print(__doc__)
        return 2
    if a[0] == "render":
        try:
            views = render_views(root, stage)
        except (FileNotFoundError, PermissionError, ValueError, UnicodeDecodeError) as e:
            print(json.dumps({"result": "REFUSED", "error": f"{type(e).__name__}: {e}"}))
            return 1
        print(json.dumps({"result": "OK", "views": views}, indent=1))
        return 0
    expect = None
    if "--expect-sha256" in a:
        i = a.index("--expect-sha256") + 1
        expect = LIST_SEP.split(a[i].strip()) if i < len(a) else [""]
    checks = precheck(root, stage, expect)
    ok = bool(checks) and all(c["result"] == PASS for c in checks)
    # Change 9: no owner card is produced unless every check passes (the card is what the owner approves).
    print(json.dumps({"result": PASS if ok else FAIL, "stage": stage, "card": card(root, stage) if ok else None,
                      **({} if ok else {"card_withheld": "no owner card until every check PASSes"}), "checks": checks}, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
