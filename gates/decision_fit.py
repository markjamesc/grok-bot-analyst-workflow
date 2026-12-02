"""Decision-fit checks (FIX_PLAN_v01 item 6).

Stage 3 (in G3 and the readiness checks, due at first candidate):
  artifacts/stage3_grok_design.json design_choices: [{id, choice, basis, interpretation_sensitive, fixture?}]
    basis {kind: "framing", quote}                       a quote found in the locked framing (artifacts/stage2_framing.json)
       or {kind: "owner_ruling", capture {path, sha256}, quote}   an owner capture (captures/stage<N>_chat or _owner) holding the quote
    interpretation_sensitive true -> fixture names a declared fixture where plausible interpretations give different actions;
    rc2 review M6: shown by content (fixture_row, action_column, interpretations [{reading, action, chosen?}]): the
    worked answer row holds the chosen action and another reading's action differs.
  A consequential choice with no link FAILs readiness.

Stage 4 (in G4c and the Stage 4 readiness checks, due at final review; so a failure blocks the Stage 4 technical lock):
  * no owner hold is suppressed in a reconciled output: for the design's owner_holds.decision_output, no row of any
    implementation's output has a rule action field holding a hold value while the final action field does not;
  * the Risk Reviewer's G4c review carries decision_fit {rule_ids [the design's decision threshold ids], same_rule true,
    holds_exposed [hold ids], triggered_rows <int>} and exposes exactly the triggered holds (counts only, no values).
    rc2 review M5: the triggered hold-id set is computed for every implementation from each hold's trigger {field, value}
    (one hold may omit it); implementations must agree; a configured column missing from an output FAILs.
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
        if x.get("interpretation_sensitive") is True:
            prob = _interpretation_problem(root, x, d) if x.get("fixture") in fids else "no declared fixture"
            if prob:
                nofx.append(f"{x.get('id')}: {prob}")
    g.add("Decision fit: every design choice links to the locked framing or a captured owner ruling", ok and not unlinked,
          f"no link found for: {unlinked}" if unlinked else "every choice quotes the locked framing or a captured owner ruling")
    g.add("Decision fit: interpretation-sensitive choices name a fixture where the actions differ", ok and not nofx,
          f"not shown on a fixture: {nofx}" if nofx else "each sensitive choice's fixture row gives different actions under "
                                                            "its readings and the worked answer holds the chosen one")


def _interpretation_problem(root, x, d):
    """rc2 review M6, rc3: an interpretation-sensitive choice shows, on its fixture, that the readings give different
    actions, and the actions are DERIVED, not declared. x: {fixture, fixture_row {key: value}, action_column,
    interpretations [{reading, rule {column, op, value, then, else}, action?, chosen?}] (two or more, exactly one chosen)}.
    Each reading's action is computed by applying its rule to the fixture's worked-answer row; a declared action must
    equal the derived one; at least two readings must derive different actions, and the worked answer must hold the
    chosen reading's derived action."""
    from gates.check_contract import OPS, _match
    fx = [f for f in d.get("fixtures", []) if isinstance(f, dict) and f.get("id") == x.get("fixture")]
    its = x.get("interpretations")
    row, col = x.get("fixture_row"), x.get("action_column")
    if not (isinstance(its, list) and len(its) >= 2 and all(isinstance(i, dict) and text(i.get("reading")) for i in its)):
        return "interpretations [{reading, rule, chosen?}] (two or more) missing"
    chosen = [i for i in its if i.get("chosen") is True]
    if len(chosen) != 1:
        return "exactly one interpretation must be chosen"
    if not (isinstance(row, dict) and row and text(col)):
        return "fixture_row {key: value} and action_column missing"
    wa = _table(root, fx[0].get("worked_answer")) if fx else None
    if wa is None:
        return "fixture worked answer not readable"
    header, rows = wa
    if col not in header or any(k not in header for k in row):
        return f"column(s) not in the worked answer: {[c for c in [col, *row] if c not in header]}"
    hit = [r for r in rows if all((r.get(k) or "").strip() == str(v).strip() for k, v in row.items())]
    if len(hit) != 1:
        return f"fixture_row matches {len(hit)} worked-answer rows (needs exactly one)"
    derived = []
    for i in its:
        ru = i.get("rule")
        if not (isinstance(ru, dict) and text(ru.get("column")) and ru.get("op") in OPS and text(ru.get("then"))
                and text(ru.get("else")) and ("value" in ru or ru.get("op") == "is_empty")):
            return f"reading {i.get('reading')!r}: rule {{column, op, value, then, else}} missing (the action is derived, not declared)"
        if ru["column"] not in header:
            return f"reading {i.get('reading')!r}: rule column {ru['column']!r} not in the worked answer"
        act = ru["then"] if _match(hit[0].get(ru["column"]), ru["op"], ru.get("value")) else ru["else"]
        if "action" in i and str(i.get("action")).strip() != act:
            return f"reading {i.get('reading')!r}: declared action {i.get('action')!r} but its rule gives {act!r}"
        derived.append((i, act))
    ch = [a for i, a in derived if i.get("chosen") is True][0]
    if not any(a != ch for _, a in derived):
        return "the readings derive the same action on this fixture (not interpretation-sensitive here)"
    if (hit[0].get(col) or "").strip() != ch.strip():
        return "the worked answer does not hold the chosen reading's derived action"
    return None


def _table(root, ref):
    """(header, rows) of a CSV output, or None when it cannot be read."""
    full = safe_rel(root, ref.get("path")) if isinstance(ref, dict) and text(ref.get("path")) else None
    if full is None or not os.path.isfile(full):
        return None
    with open(full, encoding="utf-8", newline="") as fh:
        rd = csv.DictReader(io.StringIO(fh.read()))
        rows = list(rd)
        return list(rd.fieldnames or []), rows


def _rows(root, ref):
    t = _table(root, ref)
    return None if t is None else t[1]


def hold_triggers(oh):
    """{hold id: trigger} from owner_holds. A hold's trigger {field, value} names the output column and value that
    trigger it; one hold without a trigger is triggered by any hold value in a rule action field (rc2 review M5).
    Returns (triggers, problem)."""
    do = oh.get("decision_output") if isinstance(oh.get("decision_output"), dict) else {}
    holds = [h for h in oh.get("holds") or [] if isinstance(h, dict) and text(h.get("id"))]
    out = {}
    for h in holds:
        t = h.get("trigger")
        if t is None:
            if len(holds) > 1:
                return None, f"hold {h['id']} has no trigger {{field, value}}; with more than one hold each must name its trigger"
            out[h["id"]] = None
        elif isinstance(t, dict) and text(t.get("field")) and text(t.get("value")):
            # rc3 NEW-1: a trigger names a configured action column and one of the hold values (never an arbitrary pair)
            cols = {f for f in (do.get("rule_action_fields") or []) if text(f)} | ({do["final_action_field"]} if text(do.get("final_action_field")) else set())
            hv = {v for v in do.get("hold_values") or [] if text(v)}
            if t["field"] not in cols:
                return None, f"hold {h['id']}: trigger field {t['field']!r} is not a configured rule or final action column"
            if t["value"] not in hv:
                return None, f"hold {h['id']}: trigger value {t['value']!r} is not one of the hold_values"
            out[h["id"]] = (t["field"], t["value"])
        else:
            return None, f"hold {h['id']}: trigger must be {{field, value}}"
    if not out:
        return None, "owner_holds.holds is empty"
    return out, None


def stage4_checks(g, d, o):
    """d: Grok design, o: Stage 4 outputs record."""
    root = g.root
    oh = d.get("owner_holds") if isinstance(d.get("owner_holds"), dict) else None
    suppressed, by_impl, sets, missing_cols, unread = 0, {}, {}, {}, []
    unattributed = {}      # rc3 NEW-1: held rows that no hold's trigger accounts for
    trig, tprob = (hold_triggers(oh) if oh else ({}, None))
    if oh:
        do = oh.get("decision_output") if isinstance(oh.get("decision_output"), dict) else {}
        name, fin = do.get("output"), do.get("final_action_field")
        rfs = [f for f in do.get("rule_action_fields") or [] if text(f)]
        hv = {v for v in do.get("hold_values") or [] if text(v)}
        need = [c for c in [fin] + rfs + [t[0] for t in (trig or {}).values() if t] if text(c)]
        for impl, outs in sorted((o.get("outputs") or {}).items()) if isinstance(o.get("outputs"), dict) else []:
            ref = (outs or {}).get(name) if isinstance(outs, dict) else None
            tb = _table(root, ref)
            if tb is None:
                unread.append(impl)
                continue
            header, rows = tb
            gone = [c for c in dict.fromkeys(need) if c not in header]
            if gone:
                missing_cols[impl] = gone        # rc2 review M5: a configured column that is absent is a FAIL, never ""
                continue
            by_impl[impl] = 0
            sets[impl] = set()
            for row in rows:
                rule_hold = any((row.get(f) or "").strip() in hv for f in rfs)
                fin_hold = (row.get(fin) or "").strip() in hv
                by_impl[impl] += 1 if (rule_hold or fin_hold) else 0
                suppressed += 1 if (rule_hold and not fin_hold) else 0
                hit = False
                for hid, t in (trig or {}).items():
                    if (t is None and (rule_hold or fin_hold)) or (t is not None and (row.get(t[0]) or "").strip() == t[1]):
                        sets[impl].add(hid)
                        hit = True
                if (rule_hold or fin_hold) and not hit:
                    unattributed[impl] = unattributed.get(impl, 0) + 1
        read = sorted(by_impl)
        ok = bool(read) and suppressed == 0 and not missing_cols and not unread
        detail = (f"{suppressed} row(s) where a rule action field holds a hold value but the final action does not "
                  f"(implementations read: {read})")
        if missing_cols:
            detail += f"; configured column(s) missing from the output: {missing_cols}"
        if unread:
            detail += f"; decision output not readable for: {unread}"
        g.add("Decision fit: no owner hold suppressed in the reconciled outputs", ok,
              detail if not ok else f"holds kept in every implementation output ({read})")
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
    exp = df.get("holds_exposed") if isinstance(df, dict) else None
    tr = df.get("triggered_rows") if isinstance(df, dict) else None
    # rc2 review M5: the exact set of triggered hold ids, computed independently for every implementation; they must
    # agree, and the review must expose exactly that set (a subset no longer passes).
    distinct = {frozenset(v) for v in sets.values()}
    want = set(next(iter(distinct))) if len(distinct) == 1 else None
    problems = []
    if oh and tprob:
        problems.append(tprob)
    if oh and (missing_cols or unread):
        problems.append("the decision output could not be read with every configured column")
    if len(distinct) > 1:
        problems.append(f"implementations trigger different holds: { {k: sorted(v) for k, v in sorted(sets.items())} }")
    if not (isinstance(exp, list) and all(isinstance(x, str) for x in exp) and isinstance(tr, int) and not isinstance(tr, bool)):
        problems.append("decision_fit {holds_exposed [ids], triggered_rows <int>} missing or malformed")
    else:
        if tr != triggered:
            problems.append(f"triggered_rows {tr} != {triggered} counted in the outputs")
        if want is not None and set(exp) != want:
            problems.append(f"holds_exposed {sorted(exp)} != triggered holds {sorted(want)}")
        if not oh and exp:
            problems.append("holds exposed but the design has no owner hold")
        if triggered > 0 and not exp:
            problems.append(f"{triggered} row(s) hold a hold value but no hold is exposed")   # rc3 NEW-1 (rc1 rule restored)
    if unattributed:
        problems.append(f"held row(s) that no hold trigger accounts for: {dict(sorted(unattributed.items()))}")
    g.add("Decision fit: Risk Reviewer exposes every triggered owner hold", not problems,
          "; ".join(problems) if problems else
          f"exactly the triggered hold ids exposed ({sorted(want or [])}); {triggered} triggered row(s)")
