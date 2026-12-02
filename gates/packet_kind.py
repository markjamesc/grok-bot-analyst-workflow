"""Packet-kind completeness before send (slimming review change 15b; ACC002 Stage 4: 12 execution packets lacked the locked
output_rules / checkpoints / dependencies, and the stage could not honestly complete).

Every Stage 4 packet is checked for its kind. The kind is the `KIND:` line when given, else it follows from the role:
  build  - SQL Analyst, Analyst R-A, Analyst R-B. The packet carries each section the locked design lists in
           methodology.operational.packet_requirements (default: output_rules, checkpoint_output_rules, checkpoints,
           receipt_dependencies, accepted_code) as a field `<SECTION>:` (upper case). A contract section holds one fenced
           JSON block equal to the locked value (authoritative sections, not summaries):
             OUTPUT_RULES             = methodology.operational.output_rules
             CHECKPOINT_OUTPUT_RULES  = methodology.operational.checkpoint_output_rules
             CHECKPOINTS              = methodology.checkpoints
             RECEIPT_DEPENDENCIES     = methodology.receipt_dependencies
           ACCEPTED_CODE lists `- <path> sha256=<64 hex>` lines, all current, including the locked validation component
           paths of the builder's path (R-A or R-B). A build packet lists no peer build output and no comparison record
           (outputs of another implementation, artifacts/stage4/outputs.json, G4a/G4b records).
  review - Risk Reviewer, Second Designer. TASK asks for findings classed must fix or advisory.
  other  - any other Stage 4 packet (no extra requirement).
G0 applies these checks to every Stage 4 packet in the index, so `packet promote` refuses an incomplete one.

usage (before send): python3 -m gates.packet_kind check <root> <packet path>
"""
from __future__ import annotations

import json
import os
import re
import sys

from gates.common import load_json_strict, ref_current, safe_rel, text

SECTIONS = ["output_rules", "checkpoint_output_rules", "checkpoints", "receipt_dependencies", "accepted_code"]
FIELD_NAMES = ["KIND"] + [x.upper() for x in SECTIONS]
LOCKED_AT = {"output_rules": ("methodology", "operational", "output_rules"),
             "checkpoint_output_rules": ("methodology", "operational", "checkpoint_output_rules"),
             "checkpoints": ("methodology", "checkpoints"),
             "receipt_dependencies": ("methodology", "receipt_dependencies")}
BUILDERS = {"sql-analyst": "sql", "analyst-r-a": "ra", "analyst-r-b": "rb"}
BUILDER_PATH = {"analyst-r-a": "R-A", "analyst-r-b": "R-B"}
REVIEWERS = {"risk-reviewer", "second-designer"}
KINDS = ("build", "review", "other")
CODE_RE = re.compile(r"^\s*-\s+(?P<path>\S+)\s+sha256=(?P<sha>[0-9A-Fa-f]{64})\s*$")
LOCKED_DESIGN = "artifacts/stage3_locked_design.json"


def _norm_role(r):
    return re.sub(r"[\s_]+", "-", (r or "").strip().lower())


def _get(obj, path):
    for k in path:
        if not isinstance(obj, dict) or k not in obj:
            return None
        obj = obj[k]
    return obj


def _fenced_json(lines):
    """The single fenced JSON block of a field's lines, parsed; (value, error)."""
    body = "\n".join(lines)
    blocks = re.findall(r"```(?:json)?[ \t]*\n(.*?)\n[ \t]*```", body, re.S)
    if len(blocks) != 1:
        return None, f"{len(blocks)} fenced JSON blocks (exactly one required)"
    try:
        return json.loads(blocks[0]), None
    except ValueError as e:
        return None, f"not JSON: {e}"


def kind_of(fields):
    k = (fields.get("KIND") or [""])[0].strip().lower()
    if k:
        return k
    role = _norm_role((fields.get("ROLE") or [""])[0])
    return "build" if role in BUILDERS else "review" if role in REVIEWERS else "other"


def kind_checks(root, fields, lab):
    """[(check name, ok, detail)] for one Stage 4 packet (fields from gates.packet.parse_packet)."""
    out = []
    kind = kind_of(fields)
    role = _norm_role((fields.get("ROLE") or [""])[0])
    out.append((f"{lab} packet kind known", kind in KINDS, f"KIND {kind!r} in {KINDS}"))
    if kind == "review":
        task = " ".join(fields.get("TASK") or []).lower()
        out.append((f"{lab} review packet complete", "must fix" in task and "advisory" in task,
                    "review kind: TASK asks for findings classed must fix or advisory"))
    if kind != "build":
        return out
    s3, err = load_json_strict(os.path.join(root, LOCKED_DESIGN))
    s3 = s3 if isinstance(s3, dict) and not err else None
    req = _get(s3, ("methodology", "operational", "packet_requirements")) if s3 else None
    req = [x for x in req if isinstance(x, str)] if isinstance(req, list) and req else list(SECTIONS)
    missing, wrong = [], []
    for sec in req:
        lines = fields.get(sec.upper()) or []
        if not lines:
            missing.append(sec.upper())
            continue
        if sec == "accepted_code":
            refs = [m for m in (CODE_RE.match(x) for x in lines) if m]
            stale = [m.group("path") for m in refs if not ref_current(root, {"path": m.group("path"), "sha256": m.group("sha").lower()})]
            need = _get(s3, ("methodology", "operational", "validation_components", BUILDER_PATH.get(role, ""))) if s3 else None
            need = [x for x in need if isinstance(x, str)] if isinstance(need, list) else []
            absent = [p for p in need if p not in {m.group("path") for m in refs}]
            if not refs or stale or absent:
                wrong.append(f"ACCEPTED_CODE: {'no `- <path> sha256=<hash>` lines' if not refs else ''}"
                             f"{' not current ' + str(stale[:3]) if stale else ''}{' missing locked component ' + str(absent[:3]) if absent else ''}")
            continue
        if sec not in LOCKED_AT:
            continue
        val, perr = _fenced_json(lines)
        locked = _get(s3, LOCKED_AT[sec]) if s3 else None
        if perr:
            wrong.append(f"{sec.upper()}: {perr}")
        elif s3 is None or locked is None:
            wrong.append(f"{sec.upper()}: no locked value in {LOCKED_DESIGN}")
        elif val != locked:
            wrong.append(f"{sec.upper()}: differs from the locked design (a summary or an old version)")
    out.append((f"{lab} build packet carries the locked contract sections", s3 is not None and not missing and not wrong,
                f"sections {[x.upper() for x in req]} equal to {LOCKED_DESIGN}"
                + (f"; missing: {missing}" if missing else "") + (f"; wrong: {wrong[:4]}" if wrong else "")
                + ("" if s3 is not None else f"; {LOCKED_DESIGN} unreadable")))
    impl = BUILDERS.get(role)
    peer = []
    for line in fields.get("INPUTS") or []:
        m = re.match(r"^\s*-\s+(\S+)", line)
        p = m.group(1) if m else ""
        if p in ("artifacts/stage4/outputs.json", "artifacts/gates/G4a.json", "artifacts/gates/G4b.json") \
                or any(p.startswith(f"outputs/{o}/") for o in BUILDERS.values() if o != impl):
            peer.append(p)
    out.append((f"{lab} build packet shows no peer or comparison output", impl is not None and not peer,
                ("build kind needs a builder role (SQL Analyst, Analyst R-A, Analyst R-B)" if impl is None else "independent build")
                + (f"; peer/comparison inputs: {peer[:4]}" if peer else "")))
    return out


def check_file(root, rel):
    from gates.packet import parse_packet
    full = safe_rel(root, rel)
    if full is None or not os.path.isfile(full):
        return [(f"{rel} present", False, "packet file missing")]
    with open(full, "r", encoding="utf-8") as fh:
        f = parse_packet(fh.read())
    pid = (f.get("PACKET_ID") or [rel])[0].strip()
    stage = (f.get("STAGE") or [""])[0].strip().upper()
    if stage != "4":
        return [(f"Packet {pid} is a Stage 4 packet", True, f"STAGE {stage}: no kind requirement outside Stage 4")]
    return kind_checks(root, f, f"Packet {pid}")


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) != 3 or a[0] != "check" or not os.path.isdir(a[1]):
        print(__doc__)
        return 2
    rows = check_file(a[1], a[2])
    ok = all(r[1] for r in rows)
    print(json.dumps({"result": "PASS" if ok else "FAIL", "checks": [{"check": n, "result": "PASS" if o else "FAIL", "detail": d}
                                                                      for n, o, d in rows]}, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
