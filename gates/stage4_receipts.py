"""Stale Stage 4 receipts (slimming review change 15c; ACC002 Stage 4: FAIL lineage/structural receipts stayed current
after later PASS outputs, a recorded close defect).

A FAIL receipt is a JSON object with "status": "FAIL" (or "result": "FAIL") in a Stage 4 receipt directory: the folder of
each evidence receipt named in artifacts/stage4_validation_status.json (evidence_receipts), every sibling folder whose
name differs only in its version number (evidence-v1 beside evidence-v2), and the artifacts/stage4_validation_status*.json
versions beside the current receipt. A FAIL receipt that the current Stage 4 receipt does not cite is stale unless the
supersession ledger artifacts/stage4/receipt_supersessions.json records it as superseded by a current PASS receipt that
the Stage 4 receipt cites (same file name, so the same role). G4d FAILs while any stale FAIL receipt is left current.

usage:
  python3 -m gates.stage4_receipts list <root>
  python3 -m gates.stage4_receipts supersede <root> --old <FAIL receipt> --new <PASS receipt> --reason "<why>"
The old file is kept (history is not rewritten); the ledger entry binds both files by sha256.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys

from gates.common import PLACEHOLDER_RE, load_json_strict, ref_current, ref_of, safe_rel, text, write_json_atomic

S4 = "artifacts/stage4_validation_status.json"
LEDGER = "artifacts/stage4/receipt_supersessions.json"


def _s4_refs(root):
    s4, err = load_json_strict(os.path.join(root, S4))
    er = s4.get("evidence_receipts") if isinstance(s4, dict) and isinstance(s4.get("evidence_receipts"), dict) else {}
    return {r.get("path"): r for r in er.values() if isinstance(r, dict) and text(r.get("path"))}


def _is_fail(root, rel):
    obj, err = load_json_strict(os.path.join(root, rel))
    return isinstance(obj, dict) and not err and (obj.get("status") == "FAIL" or obj.get("result") == "FAIL")


def _is_pass(root, rel):
    obj, err = load_json_strict(os.path.join(root, rel))
    return isinstance(obj, dict) and not err and (obj.get("status") == "PASS" or obj.get("result") == "PASS")


def receipt_dirs(root):
    dirs = set()
    for p in _s4_refs(root):
        d = os.path.dirname(p)
        if not d or safe_rel(root, d) is None:
            continue
        dirs.add(d)
        parent, base = os.path.dirname(d), os.path.basename(d)
        if re.search(r"v\d+", base):
            pat = re.compile("^" + re.sub(r"v\\?\d+", lambda m: r"v\d+", re.escape(base)) + "$")
            pfull = os.path.join(root, parent) if parent else root
            for name in os.listdir(pfull) if os.path.isdir(pfull) else []:
                if pat.match(name) and os.path.isdir(os.path.join(pfull, name)):
                    dirs.add(f"{parent}/{name}" if parent else name)
    return sorted(dirs)


def candidates(root):
    out = []
    for d in receipt_dirs(root):
        for name in sorted(os.listdir(os.path.join(root, d))):
            if name.endswith(".json") and os.path.isfile(os.path.join(root, d, name)):
                out.append(f"{d}/{name}")
    adir = os.path.join(root, "artifacts")
    for name in sorted(os.listdir(adir)) if os.path.isdir(adir) else []:
        if re.fullmatch(r"stage4_validation_status.+\.json", name):
            out.append(f"artifacts/{name}")
    return out


def _ledger(root):
    full = os.path.join(root, LEDGER)
    if not os.path.exists(full):
        return {"supersessions": []}, None
    obj, err = load_json_strict(full)
    if err or not isinstance(obj, dict) or not isinstance(obj.get("supersessions"), list):
        return None, err or "supersessions: list required"
    return obj, None


def _entry_ok(root, e, cited):
    if not isinstance(e, dict):
        return False
    old, new = e.get("old"), e.get("new")
    return (isinstance(old, dict) and isinstance(new, dict) and ref_current(root, old) and ref_current(root, new)
            and _is_fail(root, old["path"]) and _is_pass(root, new["path"])
            and os.path.basename(old["path"]) == os.path.basename(new["path"])
            and new["path"] in cited and str(cited[new["path"]].get("sha256", "")).lower() == str(new["sha256"]).lower()
            and text(e.get("reason")) and not PLACEHOLDER_RE.search(e["reason"]) and text(e.get("superseded_at")))


def stale(root):
    """(stale paths, ledger problem or None)."""
    cited = _s4_refs(root)
    led, err = _ledger(root)
    done = {e["old"]["path"] for e in (led or {}).get("supersessions", []) if _entry_ok(root, e, cited)}
    out = [p for p in candidates(root) if p not in cited and p != S4 and _is_fail(root, p) and p not in done]
    bad = [i for i, e in enumerate((led or {}).get("supersessions", [])) if not _entry_ok(root, e, cited)]
    return out, (err or (f"entries not valid against the current files: {bad}" if bad else None))


def checks(g):
    """Adds the G4d check."""
    st, problem = stale(g.root)
    if os.path.exists(os.path.join(g.root, LEDGER)):
        g.use(LEDGER)
    g.add("No stale FAIL Stage 4 receipt left current", not st and problem is None,
          "every FAIL receipt in the Stage 4 receipt folders is cited by the Stage 4 receipt or superseded in "
          f"{LEDGER} by the cited PASS receipt" + (f"; stale: {st[:6]}" if st else "") + (f"; ledger: {problem}" if problem else ""))


def supersede(root, old, new, reason):
    cited = _s4_refs(root)
    if not (text(reason) and not PLACEHOLDER_RE.search(reason)):
        raise ValueError("--reason must be real text")
    for p in (old, new):
        if safe_rel(root, p) is None or not os.path.isfile(os.path.join(root, p)):
            raise ValueError(f"{p} missing or unsafe")
    if not _is_fail(root, old):
        raise ValueError(f"{old} is not a FAIL receipt")
    if not _is_pass(root, new) or new not in cited or cited[new].get("sha256") != ref_of(root, new)["sha256"]:
        raise ValueError(f"{new} must be a PASS receipt cited (at its current hash) by {S4}")
    if os.path.basename(old) != os.path.basename(new):
        raise ValueError("old and new must be the same receipt (same file name, different version folder)")
    led, err = _ledger(root)
    if led is None:
        raise ValueError(f"{LEDGER}: {err}")
    if any(isinstance(e, dict) and (e.get("old") or {}).get("path") == old for e in led["supersessions"]):
        raise ValueError(f"{old} already superseded")
    e = {"old": ref_of(root, old), "new": ref_of(root, new), "reason": reason,
         "superseded_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    led["supersessions"].append(e)
    full = os.path.join(root, LEDGER)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    write_json_atomic(led, full)
    return e


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) >= 2 and a[0] == "list" and os.path.isdir(a[1]):
        st, problem = stale(a[1])
        print(json.dumps({"result": "PASS" if not st and problem is None else "FAIL", "stale": st, "ledger_problem": problem}, indent=1))
        return 0 if not st and problem is None else 1
    if len(a) == 8 and a[0] == "supersede" and os.path.isdir(a[1]) and a[2] == "--old" and a[4] == "--new" and a[6] == "--reason":
        try:
            e = supersede(a[1], a[3], a[5], a[7])
        except ValueError as err:
            print(json.dumps({"result": "REFUSED", "error": str(err)}))
            return 1
        print(json.dumps({"result": "OK", "entry": e}, indent=1))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
