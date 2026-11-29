"""Versioned test reports for the R m_validation check (slimming review change 15a; ACC002 Stage 4 stopped because
m_validation required 20 component-bound versioned reports and no locked tool produced them).

The expected test ids are the ones m_validation (gates/methodology.py, ported from R contracts.R) requires:
fixtures:R-A, fixtures:R-B, replay, reconciliation, and metamorphic:<id>:R-A / :R-B for every applicable metamorphic
relation in the locked design. Each test is run on recorded evidence, never assumed:
  fixtures:R-A / fixtures:R-B  the current G4a record is PASS and every "Fixture <id> ra|rb matches worked answer" check
                               in it is PASS;
  reconciliation               the current G4b record is PASS with mismatch count 0;
  replay                       the methodology receipt's replay is PASS in a clean session with exit 0, its report is
                               current, it covers the locked replay_outputs, and every replayed output is byte-identical
                               to the original (same sha256, both current);
  metamorphic:<id>:<path>      exactly one metamorphic row for that id and path in the methodology receipt, result PASS,
                               report current.
Every test binds the locked validation components (R-A, R-B, harness, configuration, input) by sha256; if any component
changes while the tests run, the test FAILs (as R m_bound_test). A failing test is written as FAIL, never dropped.

Writes (all write-once): one report per test under reports/versioned-tests/, and a NEW methodology receipt (--out) equal to
the given receipt with test_versions replaced. The old receipt is kept. The owning role then points
stage4_validation_status.json evidence_receipts.methodology at the new receipt.

usage: python3 -m gates.versioned_reports <root> --receipt <methodology receipt> --out <new receipt path>
exit 0: every test PASS and m_validation's coverage and versioned-result checks PASS; 1: written, with a FAIL; 2: refused.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys

from gates import methodology as M
from gates.common import (PASS, FAIL, gate_record_read, load_json_strict, ref_current, ref_of, safe_rel, text, write_once)

LOCKED_DESIGN = "artifacts/stage3_locked_design.json"
REPORT_DIR = "reports/versioned-tests"
IMPL = {"R-A": "ra", "R-B": "rb"}


class Refused(Exception):
    pass


def expected_ids(s3):
    mr = (((s3.get("methodology") or {}).get("metamorphic")) or []) if isinstance(s3, dict) else []
    app = [x for x in mr if isinstance(x, dict) and x.get("applicable") is True]
    return ["fixtures:R-A", "fixtures:R-B", "replay", "reconciliation"] + [f"metamorphic:{x.get('id')}:{p}" for x in app for p in ("R-A", "R-B")]


def components(root, s3):
    locked = (((s3.get("methodology") or {}).get("operational") or {}).get("validation_components")) if isinstance(s3, dict) else None
    if not isinstance(locked, dict) or not locked:
        raise Refused(f"{LOCKED_DESIGN}: methodology.operational.validation_components missing")
    out = {}
    for k, paths in locked.items():
        refs = []
        for p in paths if isinstance(paths, list) else []:
            r = ref_of(root, p) if safe_rel(root, p) else {"path": p, "sha256": None}
            if r["sha256"] is None:
                raise Refused(f"validation component {k}: {p} missing")
            refs.append(r)
        out[k] = refs
    return out


def _gate(root, gid):
    ok, det, ref, rec = gate_record_read(root, gid)
    return ok, det, ref, rec if isinstance(rec, dict) else {}


def _fixtures(root, path_id):
    ok, det, ref, rec = _gate(root, "G4a")
    impl = IMPL[path_id]
    mine = [c for c in rec.get("checks", []) if re.fullmatch(rf"Fixture \S+ {impl} matches worked answer", c.get("check", ""))]
    bad = [c["check"] for c in mine if c.get("result") != PASS]
    if not ok:
        return False, f"G4a not PASS and current: {det}", [ref] if ref else []
    if not mine or bad:
        return False, f"G4a {impl} fixture checks: {len(mine)} found, failing {bad[:4]}", [ref]
    return True, f"G4a PASS; {len(mine)} {impl} fixture checks PASS", [ref]


def _reconciliation(root):
    ok, det, ref, rec = _gate(root, "G4b")
    mm = rec.get("mismatch_count")
    if not ok:
        return False, f"G4b not PASS and current: {det}", [ref] if ref else []
    if mm not in (0, None) and mm != 0:
        return False, f"G4b mismatch_count {mm}", [ref]
    return True, "G4b PASS; mismatch count 0", [ref]


def _replay(root, receipt, s3):
    rp = receipt.get("replay") if isinstance(receipt, dict) else None
    if not isinstance(rp, dict):
        return False, "methodology receipt has no replay section", []
    outs = rp.get("outputs") if isinstance(rp.get("outputs"), list) else []
    bad = []
    ev = [rp.get("report")] if isinstance(rp.get("report"), dict) else []
    for o in outs:
        a, b = (o or {}).get("original"), (o or {}).get("replayed")
        if not (ref_current(root, a) and ref_current(root, b) and str(a.get("sha256")).lower() == str(b.get("sha256")).lower()):
            bad.append((a or {}).get("path"))
        ev += [x for x in (a, b) if isinstance(x, dict)]
    planned = ((s3.get("methodology") or {}).get("replay_outputs")) if isinstance(s3, dict) else None
    covered = sorted({(o or {}).get("original", {}).get("path") for o in outs if isinstance((o or {}).get("original"), dict)})
    cover_ok = isinstance(planned, list) and bool(planned) and sorted(planned) == covered
    ok = (rp.get("status") == PASS and rp.get("clean_session") is True and rp.get("exit_status") == 0
          and ref_current(root, rp.get("report")) and bool(outs) and not bad and cover_ok)
    return ok, (f"replay status {rp.get('status')!r}, clean_session {rp.get('clean_session')!r}, exit {rp.get('exit_status')!r}; "
                f"{len(outs)} outputs" + ("" if cover_ok else f"; locked replay_outputs {planned} not covered by {covered}")
                + (f"; not byte-identical or not current: {bad[:4]}" if bad else "")), ev


def _metamorphic(root, receipt, mid, path_id):
    rows = [x for x in (receipt.get("metamorphic") or []) if isinstance(x, dict) and x.get("id") == mid and x.get("path_id") == path_id] \
        if isinstance(receipt, dict) and isinstance(receipt.get("metamorphic"), list) else []
    if len(rows) != 1:
        return False, f"{len(rows)} metamorphic rows for {mid}/{path_id} (exactly one required)", []
    r = rows[0]
    ok = r.get("result") == PASS and ref_current(root, r.get("report"))
    return ok, f"metamorphic {mid} {path_id}: result {r.get('result')!r}, report current {ref_current(root, r.get('report'))}", \
        [r.get("report")] if isinstance(r.get("report"), dict) else []


def run_test(root, tid, receipt, s3):
    if tid.startswith("fixtures:"):
        return _fixtures(root, tid.split(":", 1)[1])
    if tid == "reconciliation":
        return _reconciliation(root)
    if tid == "replay":
        return _replay(root, receipt, s3)
    if tid.startswith("metamorphic:"):
        _, mid, p = tid.split(":", 2)
        return _metamorphic(root, receipt, mid, p)
    return False, f"unknown test id {tid}", []


def _utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def produce(root, receipt_rel, out_rel, report_dir=REPORT_DIR):
    s3, err = load_json_strict(os.path.join(root, LOCKED_DESIGN))
    if err or not isinstance(s3, dict):
        raise Refused(f"{LOCKED_DESIGN}: {err}")
    rfull, ofull = safe_rel(root, receipt_rel), safe_rel(root, out_rel)
    if rfull is None or not os.path.isfile(rfull):
        raise Refused(f"receipt {receipt_rel} missing")
    if ofull is None or os.path.exists(ofull):
        raise Refused(f"--out {out_rel} exists or is unsafe; a new receipt is a new file (write-once)")
    receipt, err = load_json_strict(rfull)
    if err or not isinstance(receipt, dict):
        raise Refused(f"receipt {receipt_rel}: {err}")
    comps = components(root, s3)
    tests = []
    for n, tid in enumerate(expected_ids(s3)):
        ok, detail, evidence = run_test(root, tid, receipt, s3)
        unchanged = all(ref_current(root, r) for refs in comps.values() for r in refs)
        if not unchanged:
            ok, detail = False, detail + "; a validation component changed while the test ran"
        at = _utc()
        rep = {"id": tid, "result": PASS if ok else FAIL, "components": comps, "failure": None if ok else detail,
               "detail": detail, "evidence": [e for e in evidence if isinstance(e, dict)], "recorded_at_utc": at,
               "tool": "gates.versioned_reports"}
        slug = re.sub(r"[^A-Za-z0-9]+", "-", tid).strip("-")
        rel = f"{report_dir}/{slug}-{at.replace(':', '').replace('-', '')}-{n:02d}.json"
        k = 0
        while os.path.exists(os.path.join(root, rel)):
            k += 1
            rel = f"{report_dir}/{slug}-{at.replace(':', '').replace('-', '')}-{n:02d}-{k}.json"
        write_once(os.path.join(root, rel), (json.dumps(rep, indent=1) + "\n").encode("utf-8"))
        tests.append({"id": tid, "result": rep["result"], "components": comps, "failure": rep["failure"],
                      "recorded_at_utc": at, "report": ref_of(root, rel)})
    new = dict(receipt)
    new["test_versions"] = {"components": comps, "tests": tests}
    write_once(ofull, (json.dumps(new, indent=1) + "\n").encode("utf-8"))
    checks = M.m_validation(M.m_read(os.path.join(root, LOCKED_DESIGN)), M.m_read(ofull), root)
    names = [re.sub(r"^Methodology ", "", c["check"]) for c in checks]
    vchecks = [c for c, n in zip(checks, names) if n in ("validation component identities", "versioned test coverage")
               or n.startswith("versioned result")]
    ok = all(t["result"] == PASS for t in tests) and bool(vchecks) and all(c["result"] == PASS for c in vchecks)
    return {"result": PASS if ok else FAIL, "receipt": ref_of(root, out_rel), "previous_receipt": ref_of(root, receipt_rel),
            "tests": [{"id": t["id"], "result": t["result"], "report": t["report"]["path"]} for t in tests],
            "m_validation": [{"check": c["check"], "result": c["result"]} for c in checks]}


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) != 5 or not os.path.isdir(a[0]) or a[1] != "--receipt" or a[3] != "--out":
        print(__doc__)
        return 2
    try:
        res = produce(a[0], a[2], a[4])
    except Refused as e:
        print(json.dumps({"result": "REFUSED", "error": str(e)}))
        return 2
    print(json.dumps(res, indent=1))
    return 0 if res["result"] == PASS else 1


if __name__ == "__main__":
    sys.exit(main())
