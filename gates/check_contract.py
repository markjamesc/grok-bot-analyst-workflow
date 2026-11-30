"""Check contract before the first candidate (FIX_PLAN_v01 items 4 and 7; Stage 3 review section 3 fix 5).

artifacts/stage3/check_contract.json
  {"checks": [{"id", "rule", "producer": {"path"} , "columns": [..], "consumer", "stage",
               "scope": "snapshot" | "fixtures" | "both", "failing_example", "kind": "check" | "stop",
               "hits_fixtures": [fixture ids the stop fires on] (stop only)}],
   "negatives": [{"category", "fixture"} | {"category", "not_applicable"}]}
Each check names its rule, producer, columns, consumer, stage, dataset scope and a failing example. A producer that does
not exist FAILs (the E7 lesson: a count with no producer). A stop rule whose scope reaches the fixtures and fires on a
fixture the design expects to complete is overbroad and FAILs (the C17 lesson); an unstated scope FAILs.
Required fixture-only negatives (item 7): NULL/empty/spaces-only names; case and edge-space near-misses; lost or
duplicated rows; class counts; stop-rule scope.
"""
from __future__ import annotations

import os

from gates.common import PLACEHOLDER_RE, load_json_strict, safe_rel, text

CONTRACT = "artifacts/stage3/check_contract.json"
SCOPES = ("snapshot", "fixtures", "both")
FIELDS = ("id", "rule", "producer", "columns", "consumer", "stage", "scope", "failing_example", "kind")
NEGATIVES = ("null_empty_spaces_names", "case_edge_space_near_miss", "lost_or_duplicated_rows", "class_counts", "stop_rule_scope")


def _t(x):
    return text(x) and not PLACEHOLDER_RE.search(x)


def contract_checks(g, d):
    root = g.root
    c = g.load(CONTRACT, "Check contract")
    if c is None:
        return
    checks = c.get("checks") if isinstance(c.get("checks"), list) else []
    fx = {f.get("id"): f for f in d.get("fixtures", []) if isinstance(f, dict)} if isinstance(d.get("fixtures"), list) else {}
    incomplete, noprod, scope_bad, overbroad = [], [], [], []
    for x in checks:
        x = x if isinstance(x, dict) else {}
        cid = x.get("id")
        miss = [k for k in FIELDS if k not in x or x.get(k) in (None, "", [], {})]
        if miss or not all(_t(x.get(k)) for k in ("id", "rule", "consumer", "stage", "failing_example")) \
                or not (isinstance(x.get("columns"), list) and all(_t(v) for v in x["columns"])) or x.get("kind") not in ("check", "stop"):
            incomplete.append(f"{cid}: {miss or 'malformed'}")
        prod = x.get("producer")
        p = prod.get("path") if isinstance(prod, dict) else None
        full = safe_rel(root, p) if text(p) else None
        if full is None or not os.path.isfile(full) or os.path.getsize(full) == 0:
            noprod.append(f"{cid}: {p!r}")
        else:
            g.use(p)
        if x.get("scope") not in SCOPES:
            scope_bad.append(f"{cid}: scope {x.get('scope')!r}")
        if x.get("kind") == "stop" and x.get("scope") in ("fixtures", "both"):
            hits = x.get("hits_fixtures")
            if not isinstance(hits, list):
                overbroad.append(f"{cid}: fixture scope without hits_fixtures")
            else:
                bad = [h for h in hits if (fx.get(h) or {}).get("expected_outcome") == "complete" or h not in fx]
                if bad:
                    overbroad.append(f"{cid}: fires on {bad} (expected to complete or not a declared fixture)")
    g.add("Check contract: every check states rule, producer, columns, consumer, stage, scope and a failing example",
          bool(checks) and not incomplete, f"{len(checks)} checks" + (f"; incomplete: {incomplete[:5]}" if incomplete else ""))
    g.add("Check contract: every producer exists", bool(checks) and not noprod, f"missing producer: {noprod[:5]}" if noprod else "ok")
    g.add("Check contract: every scope stated", bool(checks) and not scope_bad, f"{scope_bad[:5]}" if scope_bad else f"scopes in {SCOPES}")
    g.add("Check contract: no stop rule reaches a fixture expected to complete", not overbroad,
          f"overbroad stop: {overbroad[:5]}" if overbroad else "ok")
    # FIX_PLAN_v01 item 7: fixture-only negatives, one per required category (a declared fixture, or a stated reason why the
    # category cannot arise).
    neg = c.get("negatives") if isinstance(c.get("negatives"), list) else []
    covered = {}
    for n in neg:
        n = n if isinstance(n, dict) else {}
        if n.get("category") in NEGATIVES and ((n.get("fixture") in fx) or _t(n.get("not_applicable"))):
            covered[n["category"]] = True
    miss = [k for k in NEGATIVES if k not in covered]
    g.add("Check contract: fixture-only negatives cover every required category", not miss,
          f"missing (a declared fixture or not_applicable reason): {miss}" if miss else f"categories {list(NEGATIVES)}")
