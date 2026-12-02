"""Stage package manifest and reference lint (FIX_PLAN_v01 item 4; Stage 3 review problem 1, "repair loops and
version churn").

The manifest is generated, never typed: every operative file of the stage package (the design receipts, every file they
bind by {path, sha256}, every file named in their text, the G3S manifest and its SQL, fixtures, receipt views), with its
hash, kind, logical name (the path without its _vNN), version and the files it depends on. From it:
  - the reference lint walks the whole dependency closure (an indirect reference two files deep is checked like a
    direct one) and FAILs any reference to another version of an operative file, or to a file (versioned or not) that
    does not exist. rc2 review M8: the closure starts from every operative root (receipts, G3S manifest, the review
    conclusions, the check contract, repair matrices); only a token with an explicit marker right before it
    ("historical: <path>", "superseded: <path>", "[historical] <path>") and the leading SQL authorship/history header
    comment block may name an older version (historical labels never trigger a round);
  - decision outputs (fixture worked answers and the design's decision_outputs) must carry no display or provenance
    labels (versioned file names, project paths);
  - changed operative SQL must have a G3S rerun on its current bytes;
  - dependents(): what a change touches (rules -> SQL -> fixtures -> receipts and views -> review conclusions), so a
    recheck covers exactly the changed files and their dependents.

CLI: python3 -m gates.package build <root> [--stage 3]   writes artifacts/stage3/package_manifest.json (atomic) and prints it
     python3 -m gates.package lint <root> [--stage 3]    prints the lint findings (exit 1 when any)
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import sys

from gates.common import FAIL, PASS, load_json_strict, now_utc, ref_of, safe_rel, sha256_file, text, write_json_atomic

MANIFEST = {"3": "artifacts/stage3/package_manifest.json"}
REPAIRS = "artifacts/stage3/repairs"
CONTRACT = "artifacts/stage3/check_contract.json"
ROOTS3 = ("artifacts/stage3_locked_design.json", "artifacts/stage3_grok_design.json", "artifacts/stage3/source_gates/manifest.json")
REVIEWS3 = ("artifacts/stage3/reviews/second_designer_compare.json", "artifacts/stage3/reviews/risk_reviewer_red_team.json",
            "artifacts/stage3/reviews/risk_reviewer_source_gates.json")
SKIP_PREFIXES = ("artifacts/operations/", "artifacts/gates/", "artifacts/handoff/", "transcripts/", "captures/", "control/",
                 "artifacts/stage3/lockprecheck")
TOKEN = re.compile(r"(?<![\w/.-])((?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]+?_v(\d+)\.[A-Za-z0-9]+)(?![\w/])")
PATHISH = re.compile(r"(?<![\w/.-])((?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+\.[A-Za-z0-9]+)(?![\w/])")
# rc2 review M8: a reference is historical only when an explicit marker stands right before the token on the same line
# ("history: <path>", "historical: <path>", "superseded: <path>", "[historical] <path>", "[superseded] <path>"); a word
# such as "history"
# anywhere on the line no longer exempts the whole line.
HISTORICAL_MARK = re.compile(r"(?:\[(?:historical|superseded)\]|\b(?:history|historical|superseded):)\s*[`'\"(]?$", re.IGNORECASE)
SQL_HEADER = re.compile(r"^\s*--.*\b(author|authored|written|history|historical|previous|origin|originally|changelog|revision)\b",
                        re.IGNORECASE)
LABEL_IN_OUTPUT = re.compile(r"(?:[A-Za-z0-9_.-]+_v\d+\.[A-Za-z0-9]+)|(?:\b(?:docs|work|artifacts|sql|fixtures|packets)/)")
KIND_ORDER = ("rule", "sql", "fixture", "receipt", "view", "review")


def logical(path):
    return re.sub(r"_v\d+(?=\.[A-Za-z0-9]+$)", "", path)


def version(path):
    m = re.search(r"_v(\d+)\.[A-Za-z0-9]+$", path)
    return int(m.group(1)) if m else None


def kind_of(path):
    if path.endswith(".sql"):
        return "sql"
    if "fixture" in path.lower():
        return "fixture"
    if path.startswith("docs/receipts/"):
        return "view"
    if "/reviews/" in path:
        return "review"
    if path in ROOTS3:
        return "receipt"
    return "rule"


def _json_refs(obj):
    out = []
    if isinstance(obj, dict):
        if isinstance(obj.get("path"), str) and ("sha256" in obj):
            out.append(obj["path"])
        for v in obj.values():
            out += _json_refs(v)
    elif isinstance(obj, list):
        for v in obj:
            out += _json_refs(v)
    return out


def _read_text(root, rel):
    full = safe_rel(root, rel)
    if full is None or not os.path.isfile(full):
        return None
    try:
        with open(full, "r", encoding="utf-8") as fh:
            return fh.read()
    except (UnicodeDecodeError, OSError):
        return None


def _skip(rel):
    return any(rel.startswith(p) for p in SKIP_PREFIXES)


def _historical(rel, line, lineno, body_lines):
    """Whole-line exemption: only the plan-allowed historical SQL authorship header (the leading comment block)."""
    if rel.endswith(".sql") and SQL_HEADER.match(line):
        # only the leading comment block counts as the authorship header
        return all(x.strip() == "" or x.lstrip().startswith("--") for x in body_lines[:lineno])
    return False


def _marked_historical(line, start):
    """True when an explicit historical marker stands right before the token that starts at `start` (rc2 review M8)."""
    return bool(HISTORICAL_MARK.search(line[:start]))


_TOOL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tool_file(p):
    """A reference to this tool's own source (e.g. a view's "rendered by gates/receipt.py"), resolved in the tool repo."""
    return p.startswith("gates/") and os.path.isfile(os.path.join(_TOOL_ROOT, p))


def roots(root, stage="3"):
    """Every operative root of the Stage 3 package: the receipts and G3S manifest, the review conclusions, the check
    contract and the repair matrices (rc2 review M8: closure starts from all operative files, reviews included)."""
    rs = list(ROOTS3) + list(REVIEWS3) + [CONTRACT]
    rdir = os.path.join(root, REPAIRS)
    if os.path.isdir(rdir):
        rs += sorted(f"{REPAIRS}/{n}" for n in os.listdir(rdir) if n.endswith(".json"))
    return [r for r in rs if safe_rel(root, r) and os.path.isfile(os.path.join(root, r))]


def closure(root, stage="3"):
    """{path: {"deps": [...], "bound": bool}} for every file reachable from the stage roots (JSON refs + text names)."""
    todo = [(r, True) for r in roots(root, stage)]
    seen = {}
    while todo:
        rel, bound = todo.pop(0)
        if rel in seen:
            seen[rel]["bound"] = seen[rel]["bound"] or bound
            continue
        if _skip(rel):
            continue
        deps, body = [], _read_text(root, rel)
        if rel.endswith(".json") and body is not None:
            obj, err = load_json_strict(os.path.join(root, rel))
            for p in _json_refs(obj) if not err else []:
                deps.append((p, True))
        if body is not None and not rel.endswith((".csv", ".tsv", ".sqlite", ".db")):
            lines = body.splitlines()
            for i, line in enumerate(lines):
                if _historical(rel, line, i, lines):
                    continue
                for m in PATHISH.finditer(line):
                    p = m.group(1)
                    if _marked_historical(line, m.start(1)):
                        continue
                    if safe_rel(root, p) and os.path.isfile(os.path.join(root, p)):
                        deps.append((p, False))
        seen[rel] = {"deps": sorted({d for d, _ in deps}), "bound": bound}
        for d, b in deps:
            if safe_rel(root, d) and os.path.isfile(os.path.join(root, d)) and not _skip(d):
                todo.append((d, b))
    # receipt views are part of the package
    for r in ROOTS3[:2]:
        v = f"docs/receipts/{os.path.basename(r)[:-5]}.md"
        if os.path.isfile(os.path.join(root, v)):
            seen.setdefault(v, {"deps": [r], "bound": True})
    return seen


def build_manifest(root, stage="3"):
    cl = closure(root, stage)
    files = []
    for rel in sorted(cl):
        r = ref_of(root, rel)
        files.append({"path": rel, "sha256": r["sha256"], "kind": kind_of(rel), "logical": logical(rel), "version": version(rel),
                      "depends_on": cl[rel]["deps"], "hash_bound": cl[rel]["bound"]})
    current = {}
    for f in files:
        if f["version"] is not None and (f["hash_bound"] or f["logical"] not in current):
            prev = current.get(f["logical"])
            if prev is None or f["hash_bound"]:
                current[f["logical"]] = f["path"]
    return {"tool": "gates.package", "stage": stage, "generated_at_utc": now_utc(), "files": files, "current": current}


def lint(root, stage="3", manifest=None):
    """List of findings {file, line, names, current, problem} over the dependency closure (no data values)."""
    man = manifest or build_manifest(root, stage)
    current = man["current"]
    out = []
    for f in man["files"]:
        rel = f["path"]
        if f["kind"] in ("fixture",) and rel.endswith((".csv", ".tsv")):
            continue
        body = _read_text(root, rel)
        if body is None:
            continue
        lines = body.splitlines()
        for i, line in enumerate(lines):
            if _historical(rel, line, i, lines):
                continue
            seen_tok = set()
            for m in TOKEN.finditer(line):
                p = m.group(1)
                seen_tok.add(m.start(1))
                if p == rel or _marked_historical(line, m.start(1)):
                    continue
                lg = logical(p)
                cur = current.get(lg)
                exists = safe_rel(root, p) is not None and os.path.isfile(os.path.join(root, p))
                if cur is not None and cur != p:
                    out.append({"file": rel, "line": i + 1, "names": p, "current": cur, "problem": "stale reference to another version"})
                elif cur is None and not exists and "/" in p:
                    out.append({"file": rel, "line": i + 1, "names": p, "current": None, "problem": "versioned file does not exist"})
            # rc2 review M8: every operative dependency is validated, versioned or not; a dangling path FAILs
            for m in PATHISH.finditer(line):
                p = m.group(1)
                if m.start(1) in seen_tok or p == rel or _marked_historical(line, m.start(1)) or version(p) is not None:
                    continue
                full = safe_rel(root, p)
                if (full is None or not os.path.exists(full)) and not _tool_file(p):
                    out.append({"file": rel, "line": i + 1, "names": p, "current": None, "problem": "referenced file does not exist"})
    return out


def decision_label_findings(root, d):
    """Decision outputs (fixture worked answers and design decision_outputs) holding labels: [(path, column, rows)]."""
    rels = []
    for f in d.get("fixtures", []) if isinstance(d.get("fixtures"), list) else []:
        wa = f.get("worked_answer") if isinstance(f, dict) else None
        if isinstance(wa, dict) and text(wa.get("path")):
            rels.append(wa["path"])
    for x in d.get("decision_outputs", []) if isinstance(d.get("decision_outputs"), list) else []:
        p = x.get("path") if isinstance(x, dict) else x
        if text(p):
            rels.append(p)
    bad = []
    for rel in dict.fromkeys(rels):
        body = _read_text(root, rel)
        if body is None or not rel.endswith((".csv", ".tsv")):
            continue
        rows = list(csv.reader(io.StringIO(body), delimiter="\t" if rel.endswith(".tsv") else ","))
        if not rows:
            continue
        head = rows[0]
        for j, col in enumerate(head):
            n = sum(1 for r in rows[1:] if j < len(r) and LABEL_IN_OUTPUT.search(r[j] or ""))
            if n or LABEL_IN_OUTPUT.search(col or ""):
                bad.append((rel, col, n))
    return bad


def g3s_rerun_findings(root):
    """Operative SQL named by the G3S manifest whose current bytes differ from what the current G3S record checked."""
    m, err = load_json_strict(os.path.join(root, ROOTS3[2]))
    sqls = [x["sql"]["path"] for x in (m.get("gates") or []) if isinstance(x, dict) and isinstance(x.get("sql"), dict)
            and text(x["sql"].get("path"))] if isinstance(m, dict) and not err else []
    rec, err2 = load_json_strict(os.path.join(root, "artifacts/gates/G3S.json"))
    seen = {i.get("path"): i.get("sha256") for i in (rec.get("inputs") or []) if isinstance(i, dict)} if isinstance(rec, dict) else {}
    out = []
    for p in sqls:
        cur = ref_of(root, p)["sha256"]
        if cur is None or seen.get(p) != cur:
            out.append(p)
    return out, bool(sqls)


def package_checks(g):
    """Checks added to G3 / readiness (item 4). Names are stable check ids."""
    root = g.root
    from gates.stage_gates import GROK_DESIGN, _plain
    d = _plain(GROK_DESIGN, g) or {}
    man = build_manifest(root, "3")
    for f in man["files"]:
        g.use(f["path"])
    fl = lint(root, "3", man)
    g.add("Reference lint: no stale or dangling operative reference in the dependency closure", not fl,
          f"{len(man['files'])} operative files walked" + (f"; findings: {[f'{x['file']}:{x['line']} names {x['names']} ({x['problem']}; current {x['current']})' for x in fl[:5]]}" if fl else ""))
    lab = decision_label_findings(root, d)
    g.add("Decision outputs carry no display or provenance labels", not lab,
          "worked answers and decision outputs hold no versioned file names or project paths"
          + (f"; labels in: {[f'{p} column {c!r} ({n} rows)' for p, c, n in lab[:5]]}" if lab else ""))
    stale, any_sql = g3s_rerun_findings(root)
    g.add("Changed operative SQL has a G3S rerun", any_sql and not stale,
          ("every operative SQL file is at the bytes the current G3S record checked" if any_sql and not stale else
           f"G3S must rerun on: {stale[:5]}" if stale else "no operative SQL named by the G3S manifest"))
    # rc2 review M7: the repair matrices are part of G3 and the readiness checks, not a separate CLI only.
    from gates import severity as SV
    rdir = os.path.join(root, REPAIRS)
    mats = sorted(f"{REPAIRS}/{n}" for n in os.listdir(rdir) if n.endswith(".json")) if os.path.isdir(rdir) else []
    bad = []
    for rel in mats:
        g.use(rel)
        for c in SV.matrix_checks(root, rel):
            if c["result"] != PASS:
                bad.append(f"{rel}: {c['check']} ({c['detail'][:160]})")
    g.add("Repair matrices: every repair batch passes", not bad,
          f"{len(mats)} batch(es)" + (f"; {bad[:4]}" if bad else ("" if mats else "; no repair batch")))
    # rc2 review M7 / plan item 4: the stage package manifest is generated (gates.assembly.package) and must equal a
    # rebuild from the current files.
    man_rel = MANIFEST["3"]
    rec, err = load_json_strict(os.path.join(root, man_rel)) if os.path.exists(os.path.join(root, man_rel)) else (None, "missing")
    if err is None:
        g.use(man_rel)
    same = err is None and isinstance(rec, dict) and _comparable(rec) == _comparable(man)
    g.add("Package manifest generated and current", same,
          f"{man_rel}: " + ("equals a rebuild from the current files" if same else
                           (err or "differs from a rebuild (regenerate it with python3 -m gates.assembly package <root>)")))


def _comparable(man):
    return {"stage": man.get("stage"), "current": man.get("current"),
            "files": [{k: f.get(k) for k in ("path", "sha256", "kind", "logical", "version", "depends_on", "hash_bound")}
                      for f in man.get("files") or [] if isinstance(f, dict)]}


def dependents(root, changed, stage="3"):
    """Every file of the package that depends (directly or not) on any changed file, plus the reviews of the stage."""
    man = build_manifest(root, stage)
    rev = {}
    for f in man["files"]:
        for dep in f["depends_on"]:
            rev.setdefault(dep, set()).add(f["path"])
    out, todo = set(), list(changed)
    while todo:
        x = todo.pop()
        for y in rev.get(x, ()):
            if y.startswith(REPAIRS + "/"):
                continue        # the repair matrices and recheck records are the repair's own records, not dependents
            if y not in out and y not in changed:
                out.add(y)
                todo.append(y)
    if changed:
        out |= {r for r in REVIEWS3 if os.path.isfile(os.path.join(root, r))}
    return sorted(out)


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) < 2 or a[0] not in ("build", "lint") or not os.path.isdir(a[1]):
        print(__doc__)
        return 2
    stage = a[a.index("--stage") + 1] if "--stage" in a else "3"
    if stage != "3":
        print(json.dumps({"result": "USAGE", "error": "stage 3 only"}))
        return 2
    if a[0] == "build":
        man = build_manifest(a[1], stage)
        write_json_atomic(man, os.path.join(a[1], MANIFEST[stage]))
        print(json.dumps({"result": "OK", "manifest": ref_of(a[1], MANIFEST[stage]), "files": len(man["files"])}, indent=1))
        return 0
    fl = lint(a[1], stage)
    print(json.dumps({"result": PASS if not fl else FAIL, "findings": fl}, indent=1))
    return 0 if not fl else 1


if __name__ == "__main__":
    sys.exit(main())
