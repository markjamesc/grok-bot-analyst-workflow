"""Severity threshold for opening a review round, and the one consolidated repair matrix per batch (FIX_PLAN_v01 item 4;
Stage 3 review section 3, adopted with one change: R1 stays substantive, R2 should not arise once the candidate template
carries schema_placeholder_disclosure).

Classes (the finding's `kind` decides the class; an author cannot downgrade it):
  script_fix   - fixed by script and lint, no new review round: stale premise citation, historical SQL header, stale
                 reference, duplicated label, packet label, wording, version label;
  disposition  - recorded disposition only: limits-label lag, other recorded-only items;
  substantive  - repair plus an independent recheck: view omits current rules/fixtures/contracts, misleading approval
                 values, missing producer / class counts, near-miss branches, overbroad stop scope, judged-rule coverage.
A round opens only for substantive findings, all in one batch with one Parent ruling. The recheck covers the changed
files and every dependent (gates.package.dependents); unchanged conclusions carry forward with their hashes. Changed SQL
still needs a G3S rerun (gates.package).

Repair matrix: artifacts/stage3/repairs/<batch id>.json
  {"batch": id, "ruling": {path, sha256}, "findings": [{"id", "kind", "class", "changed_files": [paths],
    "evidence": text, "reviewer": role (substantive only)}], "recheck": [{path, sha256}] }
rc2 review M7: each recheck entry is a recheck RESULT record (not a file hash plus a name), at its current hash:
  {"batch": id, "reviewer": role, "ruling": {path, sha256} (this batch's ruling), "verdict": "PASS",
   "checked": [{path, sha256}]}
  and it is authenticated: an answered packet whose ROLE is that reviewer lists the record in its reply's PRODUCED FILES.
  The changed files and every dependent must be in a valid record's `checked` at their current hash; each substantive
  finding's reviewer must have such a record. Changed SQL needs a G3S rerun on its current bytes.
G3 and the readiness checks run matrix_checks on every artifacts/stage3/repairs/*.json (gates.package.package_checks).
CLI: python3 -m gates.severity check <root> <matrix rel path>   (exit 0 PASS, 1 FAIL)
"""
from __future__ import annotations

import json
import os
import sys

from gates.common import FAIL, PASS, load_json_strict, ref_current, text

KINDS = {
    "stale_citation": "script_fix", "historical_sql_header": "script_fix", "stale_reference": "script_fix",
    "duplicated_label": "script_fix", "packet_label": "script_fix", "wording": "script_fix", "version_label": "script_fix",
    "label_lag": "disposition", "recorded_only": "disposition",
    "view_omission": "substantive", "misleading_approval_values": "substantive", "missing_producer": "substantive",
    "class_counts": "substantive", "near_miss_branches": "substantive", "stop_scope": "substantive",
    "judged_rule_coverage": "substantive",
}
CLASSES = ("script_fix", "disposition", "substantive")
REVIEWERS = ("second_designer", "risk_reviewer", "lead_designer", "sql_analyst")


def classify(kind):
    return KINDS.get(kind)


def round_needed(findings):
    return any(classify(f.get("kind")) == "substantive" for f in findings if isinstance(f, dict))


def matrix_checks(root, rel):
    """[{check, result, detail}] for one repair matrix."""
    from gates import package as PKG
    out = []

    def add(n, ok, det=""):
        out.append({"check": n, "result": PASS if ok else FAIL, "detail": det})
    m, err = load_json_strict(os.path.join(root, rel))
    add("Repair matrix parses", err is None and isinstance(m, dict), err or rel)
    if err or not isinstance(m, dict):
        return out
    fs = m.get("findings") if isinstance(m.get("findings"), list) else []
    add("Repair matrix lists findings", bool(fs) and all(isinstance(f, dict) and text(f.get("id")) for f in fs), "findings[{id, kind, ...}]")
    unknown = [f.get("id") for f in fs if isinstance(f, dict) and classify(f.get("kind")) is None]
    add("Every finding has a known kind", not unknown, f"unknown kind: {unknown}" if unknown else f"kinds {sorted(KINDS)}")
    down = [f.get("id") for f in fs if isinstance(f, dict) and classify(f.get("kind")) and f.get("class") not in (None, classify(f.get("kind")))]
    add("No finding re-classed against its kind", not down, f"class differs from the kind's class: {down}" if down else "ok")
    subst = [f for f in fs if isinstance(f, dict) and classify(f.get("kind")) == "substantive"]
    norev = [f.get("id") for f in subst if f.get("reviewer") not in REVIEWERS or not text(f.get("evidence"))]
    add("Substantive findings have evidence and an independent reviewer", not norev, f"missing: {norev}" if norev else "ok")
    add("One Parent ruling for the batch", isinstance(m.get("ruling"), dict) and ref_current(root, m["ruling"]),
        "ruling {path, sha256} current")
    script_round = [f.get("id") for f in fs if isinstance(f, dict) and classify(f.get("kind")) != "substantive" and f.get("opens_round")]
    add("No review round for script fixes or dispositions", not script_round, f"round asked for: {script_round}" if script_round else "ok")
    changed = sorted({p for f in fs if isinstance(f, dict) for p in (f.get("changed_files") or []) if text(p)})
    need = set(changed) | set(PKG.dependents(root, changed)) if subst else set()
    got, by_role, bad = set(), set(), []
    for r in m.get("recheck") or []:
        prob, rec = recheck_record_problem(root, r, m)
        if prob:
            bad.append(prob)
            continue
        by_role.add(rec["reviewer"])
        got |= {c["path"] for c in rec["checked"] if isinstance(c, dict) and ref_current(root, c)}
    add("Recheck results are authenticated records bound to this batch's ruling", not bad,
        f"invalid recheck records: {bad[:4]}" if bad else "every recheck entry is a current PASS record produced by an answered packet")
    norole = sorted({f.get("reviewer") for f in subst} - by_role)
    miss = sorted(need - got)
    add("Recheck covers every changed file and dependent", not miss and not norole,
        f"{len(need)} files to recheck" + (f"; not rechecked at the current hash: {miss[:6]}" if miss else "")
        + (f"; no recheck result from: {norole}" if norole else ""))
    sql = [p for p in changed if p.endswith(".sql")]
    stale, _any = PKG.g3s_rerun_findings(root)
    rerun = [p for p in sql if p in stale]
    add("Changed SQL in the batch has a G3S rerun", not rerun, f"G3S must rerun on: {rerun}" if rerun else f"{len(sql)} changed SQL file(s)")
    return out


def _role_id(role):
    return (role or "").strip().lower().replace("-", "_").replace(" ", "_")


def recheck_record_problem(root, ref, m):
    """(problem or None, record). A recheck entry must be a current recheck result record (rc2 review M7)."""
    from gates import handoff as H
    from gates.packet import parse_packet, parse_reply, produced_hashes
    if not (isinstance(ref, dict) and text(ref.get("path")) and ref_current(root, ref)):
        return f"{ref!r}: not a current {{path, sha256}}", None
    rec, err = load_json_strict(os.path.join(root, ref["path"]))
    if err or not isinstance(rec, dict):
        return f"{ref['path']}: {err or 'not an object'}", None
    if rec.get("batch") != m.get("batch"):
        return f"{ref['path']}: batch {rec.get('batch')!r} is not {m.get('batch')!r}", None
    if rec.get("reviewer") not in REVIEWERS:
        return f"{ref['path']}: reviewer {rec.get('reviewer')!r}", None
    ru, mr = rec.get("ruling"), m.get("ruling")
    if not (isinstance(ru, dict) and isinstance(mr, dict) and ru.get("path") == mr.get("path")
            and str(ru.get("sha256", "")).lower() == str(mr.get("sha256", "")).lower()):
        return f"{ref['path']}: not bound to this batch's ruling", None
    if rec.get("verdict") != PASS:
        return f"{ref['path']}: verdict {rec.get('verdict')!r}", None
    if not (isinstance(rec.get("checked"), list) and rec["checked"]):
        return f"{ref['path']}: checked [] empty", None
    idx, ierr = load_json_strict(os.path.join(root, H.INDEX))
    unbound = None
    for row in (idx.get("packets") or []) if isinstance(idx, dict) else []:
        if not (isinstance(row, dict) and row.get("status") == "answered" and isinstance(row.get("reply"), dict)
                and ref_current(root, row["reply"]) and text(row.get("path"))):
            continue
        try:
            with open(os.path.join(root, row["path"]), encoding="utf-8") as fh:
                pf = parse_packet(fh.read())
            with open(os.path.join(root, row["reply"]["path"]), encoding="utf-8") as fh:
                rbody = fh.read()
            produced, hashes = parse_reply(rbody)[1], produced_hashes(rbody)
        except (OSError, UnicodeDecodeError, ValueError, TypeError):
            continue
        if ref["path"] in produced and _role_id((pf.get("ROLE") or [""])[0]) == rec["reviewer"]:
            # rc3 review M7: bound by hash: the reviewer's produced-files entry states the record's sha256, and it is the
            # record cited here (a record replaced after the reply no longer matches)
            if hashes.get(ref["path"]) == str(ref.get("sha256", "")).lower():
                return None, rec
            bound = hashes.get(ref["path"])
            unbound = (f"{ref['path']}: the {rec['reviewer']} reply's produced-files entry " +
                       (f"states sha256 {bound[:12]}..., not the cited record" if bound else "states no sha256 for it"))
    return unbound or f"{ref['path']}: no answered {rec['reviewer']} packet produced it", None


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) != 3 or a[0] != "check" or not os.path.isdir(a[1]):
        print(__doc__)
        return 2
    cs = matrix_checks(a[1], a[2])
    ok = all(c["result"] == PASS for c in cs)
    print(json.dumps({"result": PASS if ok else FAIL, "checks": cs}, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
