"""Decision-fit checks (FIX_PLAN_v01 item 6).

Stage 3 (in G3 and the readiness checks, due at first candidate):
  artifacts/stage3_grok_design.json design_choices: [{id, choice, basis, interpretation_sensitive, fixture?}]
    basis {kind: "framing", quote}                       a quote found in the locked framing (artifacts/stage2_framing.json)
       or {kind: "owner_ruling", capture {path, sha256}, quote}   an owner capture (captures/stage<N>_chat or _owner) holding the quote
    interpretation_sensitive true -> fixture names a declared fixture where plausible interpretations give different actions.
  A consequential choice with no link FAILs readiness.

Stage 4 (in G4c and the Stage 4 readiness checks, due at final review; so a failure blocks the Stage 4 technical lock):
  * no owner hold is suppressed in a reconciled output: for the design's owner_holds.decision_output, no row of any
    implementation's output has a rule action field holding a hold value while the final action field does not;
  * the Risk Reviewer's G4c review carries decision_fit {rule_ids [the design's decision threshold ids], same_rule true,
    holds_exposed [hold ids], triggered_rows <int>} and exposes every triggered hold (counts only, no values).
"""
from __future__ import annotations

import csv
import io
import os

from gates import stakeholder as SH
from gates.common import load_json_strict, ref_current, safe_rel, text

FRAMING = "artifacts/stage2_framing.json"
G4C_REVIEW = "artifacts/stage4/reviews/risk_reviewer_g4c.json"


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def _in_framing(root, quote):
    fr, err = load_json_strict(os.path.join(root, FRAMING))
    if err or not isinstance(fr, dict) or not text(quote):
        return False
    q = SH.norm(quote).lower()
    return any(q in SH.norm(s).lower() for s in _strings(fr))


def _owner_capture_has(root, cap, quote):
    if not (isinstance(cap, dict) and text(cap.get("path")) and ref_current(root, cap)):
        return False
    p = str(cap["path"])
    if not (p.startswith("captures/stage") and ("_chat/" in p or "_owner/" in p)):
        return False
    with open(safe_rel(root, p), "rb") as fh:
        h, body = SH.parse_capture(fh.read())
    return isinstance(h, dict) and h.get("SPEAKER") == "owner" and SH._in(quote, body)


def stage3_checks(g, d):
    root = g.root
    dc = d.get("design_choices")
    fids = {f.get("id") for f in d.get("fixtures", []) if isinstance(f, dict)} if isinstance(d.get("fixtures"), list) else set()
    ok = isinstance(dc, list) and bool(dc) and all(isinstance(x, dict) and text(x.get("id")) and text(x.get("choice"))
                                                  and isinstance(x.get("interpretation_sensitive"), bool) for x in dc)
    g.add("Decision fit: design choices declared", ok,
          "design_choices: [{id, choice, basis, interpretation_sensitive true|false, fixture?}] for every consequential choice")
    g.use(FRAMING)
    unlinked, nofx = [], []
    for x in dc if isinstance(dc, list) else []:
        x = x if isinstance(x, dict) else {}
        b = x.get("basis") if isinstance(x.get("basis"), dict) else {}
        if b.get("kind") == "framing":
            linked = _in_framing(root, b.get("quote"))
        elif b.get("kind") == "owner_ruling":
            linked = _owner_capture_has(root, b.get("capture"), b.get("quote"))
            if linked:
                g.use(b["capture"]["path"])
        else:
            linked = False
        if not linked:
            unlinked.append(x.get("id"))
        if x.get("interpretation_sensitive") is True and x.get("fixture") not in fids:
            nofx.append(x.get("id"))
    g.add("Decision fit: every design choice links to the locked framing or a captured owner ruling", ok and not unlinked,
          f"no link found for: {unlinked}" if unlinked else "every choice quotes the locked framing or a captured owner ruling")
    g.add("Decision fit: interpretation-sensitive choices name a fixture where the actions differ", ok and not nofx,
          f"no declared fixture for: {nofx}" if nofx else "ok")


def _rows(root, ref):
    full = safe_rel(root, ref.get("path")) if isinstance(ref, dict) and text(ref.get("path")) else None
    if full is None or not os.path.isfile(full):
        return None
    with open(full, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(io.StringIO(fh.read())))


def stage4_checks(g, d, o):
    """d: Grok design, o: Stage 4 outputs record."""
    root = g.root
    oh = d.get("owner_holds") if isinstance(d.get("owner_holds"), dict) else None
    suppressed, by_impl = 0, {}
    if oh:
        do = oh.get("decision_output") if isinstance(oh.get("decision_output"), dict) else {}
        name, fin = do.get("output"), do.get("final_action_field")
        rfs = [f for f in do.get("rule_action_fields") or [] if text(f)]
        hv = {v for v in do.get("hold_values") or [] if text(v)}
        for impl, outs in sorted((o.get("outputs") or {}).items()) if isinstance(o.get("outputs"), dict) else []:
            ref = (outs or {}).get(name) if isinstance(outs, dict) else None
            rows = _rows(root, ref)
            if rows is None:
                continue
            by_impl[impl] = 0
            for row in rows:
                rule_hold = any((row.get(f) or "").strip() in hv for f in rfs)
                fin_hold = (row.get(fin) or "").strip() in hv
                by_impl[impl] += 1 if (rule_hold or fin_hold) else 0
                suppressed += 1 if (rule_hold and not fin_hold) else 0
        read = sorted(by_impl)
        g.add("Decision fit: no owner hold suppressed in the reconciled outputs", bool(read) and suppressed == 0,
              f"{suppressed} row(s) where a rule action field holds a hold value but the final action does not (implementations read: {read})"
              if suppressed or not read else f"holds kept in every implementation output ({read})")
    else:
        g.add("Decision fit: no owner hold suppressed in the reconciled outputs", True, "no owner hold in the design")
    triggered = max(by_impl.values(), default=0)
    rv, err = load_json_strict(os.path.join(root, G4C_REVIEW))
    df = rv.get("decision_fit") if isinstance(rv, dict) else None
    th = sorted(t.get("id") for t in d.get("decision_thresholds", []) if isinstance(t, dict)) \
        if isinstance(d.get("decision_thresholds"), list) else []
    same = isinstance(df, dict) and df.get("same_rule") is True and sorted(df.get("rule_ids") or []) == th and bool(th)
    g.add("Decision fit: Risk Reviewer confirms the reconciled decision applies the locked rule", same,
          f"{G4C_REVIEW} decision_fit {{rule_ids {th}, same_rule true}}")
    hold_ids = {h.get("id") for h in (oh or {}).get("holds", []) if isinstance(h, dict)}
    exp = df.get("holds_exposed") if isinstance(df, dict) else None
    tr = df.get("triggered_rows") if isinstance(df, dict) else None
    ok = (isinstance(exp, list) and set(exp) <= hold_ids and isinstance(tr, int) and not isinstance(tr, bool)
          and tr == triggered and (bool(exp) if triggered else not exp))
    g.add("Decision fit: Risk Reviewer exposes every triggered owner hold", ok,
          f"decision_fit holds_exposed (ids from owner_holds) and triggered_rows must match the outputs: {triggered} triggered row(s)")
