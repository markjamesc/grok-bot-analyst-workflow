"""Conditional Stage 2F feasibility ruling, captured at the Stage 2 lock (FIX_PLAN_v01 items 5 and 7; built to the handling
relayed as owner-confirmed: limits within the owner's stated conditions proceed without pause; anything outside them
escalates to the owner).

artifacts/stage2_feasibility_ruling.json
  {"capture": "<id of an owner capture in the Stage 2 conversation, made at or before the Stage 2 lock capture>",
   "quote": "<the owner's words, found in that capture>",
   "conditions": [{"term": "<term name as G2F records it>", "accept": ["partly"] | ["no"] | ["partly", "no"],
                   "limit": "<the owner's words for the limit, found in the capture>",
                   "bound": {"measure": "<name>", "max" | "max_exclusive" | "min" | "min_exclusive": <number>}
                            (optional; exactly one bound key)}]}

Validity (rc2, review B1): the Stage 2 lock exists; the capture is the owner's, in the Stage 2 record, not later than the
lock capture; the quote is in it; every condition names a term that appears in the quote, accepts only partly/no, and
  * each accepted level is authorized by the owner's words (LEVEL_WORDS: "partly" needs partly/partial/incomplete words,
    "no" needs not-available/missing/absent/unavailable words in the quote), so accept ["no"] cannot ride on words that
    only allow a partial limit;
  * the limit is the owner's own words (found in the capture), and a bound's number is one the limit states.
  rc3: the level word must be in the clause of the quote that names the term (term_clauses), and the bound's direction
  must be the one the owner's words state next to the number ("at most 10" -> max, "at least 10" -> min; none or both
  -> invalid).
  rc4: the phrase right before (or after) the number decides the bound key, longest phrase first, so "no more than 10"
  and "not more than 10" are max, "no less than 10" and "not less than 10" are min; "less than / fewer than / under /
  below 10" are max_exclusive (10 itself is outside), "more than / over / above / greater than 10" are min_exclusive.
  The bound's measure must be named in the owner's words: every distinctive word of the measure name (split on _ - and
  spaces; generic words such as share, rate, pct, count are ignored) appears in the limit or in the term's clause.
Within (checked against the stated limit): a term confirmed partly/no is within only when a condition for that term
accepts that level AND the term records the limit: with a bound, `measured: {<measure>: number}` inside the bound; without
one, `limit` equal to the owner's stated limit. A question answered partly/no is within only when its answer equals its
weakest term and every weak term is within. An explicit owner_decision "stop" is always honoured (G2F FAILs).
Anything else escalates: G2F then requires the owner's own decision captured in his words (owner_decision_checks).
A ruling that is present but not valid FAILs G2F (never ignored). The weakest-term rule is unchanged.
"""
from __future__ import annotations

import datetime
import os
import re

from gates import stakeholder as SH
from gates.common import load_json_strict, ref_current, safe_rel, text

RULING = "artifacts/stage2_feasibility_ruling.json"
RANK = {"yes": 2, "partly": 1, "no": 0}
LEVEL_WORDS = {"partly": re.compile(r"\b(partly|partially|partial|incomplete(ly)?|in part)\b", re.IGNORECASE),
               "no": re.compile(r"\b(not (be )?(available|confirmed|present|recorded|possible)|unavailable|missing|absent|"
                                r"cannot be (confirmed|answered)|not at all)\b", re.IGNORECASE)}
DECISION_DIR = "captures/stage2F_owner"
PROCEED_RE = re.compile(r"\b(proceed|go ahead|continue|approve[ds]?|accept(ed)?)\b", re.IGNORECASE)
STOP_RE = re.compile(r"\b(stop|halt|do not proceed|don'?t proceed|hold off)\b", re.IGNORECASE)


def _n(s):
    return SH.norm(s).lower()


# rc3 review B1: a level word counts only in the clause that names the term (never anywhere in the whole quote), and a
# bound's direction (max vs min) must be the one the owner's words state next to the number.
CLAUSE_SPLIT = re.compile(r"[.;:!?,\n]|\b(?:but|whereas|while|however)\b", re.IGNORECASE)
# rc4: phrase -> bound key. Matched longest first against the words right before the number (PRE) or right after it
# (POST), so "no more than" never also reads as "more than".
PRE_PHRASES = {
    "max": ("at most", "no more than", "not more than", "no greater than", "not greater than", "not above", "not over",
            "not exceeding", "up to", "maximum of", "maximum", "max.", "max", "<=", "\u2264"),
    "max_exclusive": ("less than", "fewer than", "under", "below", "<"),
    "min": ("at least", "no less than", "not less than", "no fewer than", "not fewer than", "not below", "not under",
            "minimum of", "minimum", "min.", "min", ">=", "\u2265"),
    "min_exclusive": ("more than", "greater than", "over", "above", ">"),
}
POST_PHRASES = {
    "max": ("or less", "or fewer", "or below", "at most", "at the most", "maximum"),
    "min": ("or more", "or above", "or greater", "at least", "minimum"),
}
BOUND_KEYS = ("max", "max_exclusive", "min", "min_exclusive")
MEASURE_GENERIC = {"share", "rate", "ratio", "pct", "percent", "percentage", "proportion", "fraction", "count", "number",
                   "num", "n", "total", "value", "amount_of", "of", "the", "a", "an", "in", "per", "and", "or", "level"}


def _phrase_re(ph, at_end):
    body = re.escape(ph)
    left = r"(?:^|(?<=[^a-z0-9]))" if ph[0].isalnum() else ""
    right = r"(?=[^a-z0-9]|$)" if ph[-1].isalnum() else ""
    return re.compile(left + body + (r"\s*$" if at_end else right))


_PRE = sorted(((k, ph, _phrase_re(ph, True)) for k, v in PRE_PHRASES.items() for ph in v), key=lambda x: -len(x[1]))
_POST = sorted(((k, ph, re.compile(r"^\s*%?\s*(?:of [a-z ]+? )?" + re.escape(ph) + r"(?=[^a-z0-9]|$)"))
                for k, v in POST_PHRASES.items() for ph in v), key=lambda x: -len(x[1]))


def term_clauses(quote, term):
    """The clauses of the quote that name the term."""
    t = _n(term)
    return [c for c in CLAUSE_SPLIT.split(_n(quote)) if c and t in c]


def bound_direction(limit, value):
    """The bound key(s) the owner's words state next to this number: {'max'}, {'max_exclusive'}, {'min'},
    {'min_exclusive'}, set() (no direction) or several (contradictory). The longest matching phrase wins on each side."""
    s = SH.norm(limit or "").lower()
    out = set()
    for m in SH.NUM_RE.finditer(s):
        tok = m.group(0).replace(",", "").rstrip("%").lstrip("+")
        try:
            if abs(float(tok) - float(value)) > 1e-12:
                continue
        except ValueError:
            continue
        pre, post = s[max(0, m.start() - 30):m.start()], s[m.end():m.end() + 40]
        hit = next((k for k, _, rx in _PRE if rx.search(pre)), None)
        if hit:
            out.add(hit)
        hit = next((k for k, _, rx in _POST if rx.search(post)), None)
        if hit:
            out.add(hit)
    return out


def _word_re(t):
    """rc5: one measure word, with its ordinary plural or singular (row/rows, category/categories)."""
    forms = {t, t + "s", t + "es"}
    if t.endswith("ies"):
        forms.add(t[:-3] + "y")
    elif t.endswith("y"):
        forms.add(t[:-1] + "ies")
    if t.endswith("es"):
        forms.add(t[:-2])
    if t.endswith("s"):
        forms.add(t[:-1])
    return r"(?<![a-z0-9])(?:" + "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True)) + r")(?![a-z0-9])"


def measure_named(measure, words):
    """(ok, missing): every distinctive word of the measure name appears in the owner's words (rc5: plural or singular)."""
    toks = [t for t in re.split(r"[_\-\s]+", str(measure or "").lower()) if t]
    need = [t for t in toks if t not in MEASURE_GENERIC and len(t) > 1]
    w = _n(words or "")
    missing = [t for t in need if not re.search(_word_re(t), w)]
    return bool(need) and not missing, (missing if need else ["(no distinctive word in the measure name)"])


# rc5 (review recheck v04, B1): the measure's kind must match how the owner states the number. A share/rate measure needs a
# number stated as a percentage (or the owner's own share/rate word); a count measure needs a number not stated as one. So
# "no more than 10 missing customers" can never be checked against missing_share (a count limit read as a share).
PCT_WORDS = {"share", "rate", "ratio", "pct", "percent", "percentage", "proportion", "fraction"}


def number_is_percent(limit, value):
    """True when the owner's words state this number as a percentage (10%, 10 percent, 10 per cent, 10 pct)."""
    s = SH.norm(limit or "").lower()
    for m in SH.NUM_RE.finditer(s):
        raw = m.group(0)
        tok = raw.replace(",", "").rstrip("%").lstrip("+")
        try:
            if abs(float(tok) - float(value)) > 1e-12:
                continue
        except ValueError:
            continue
        if raw.endswith("%") or re.match(r"\s*(?:%|percent\b|per cent\b|pct\b)", s[m.end():]):
            return True
    return False


def owner_states(limit, value, words):
    """rc6 (review recheck v05): how the owner's words state this number: 'share', 'count' or 'ambiguous'.
    share: a percentage (10%, 10 percent), 'X out of Y' / 'X of every Y' / 'X in every Y' / 'X per Y', or a decimal
    under 1 with a share word (share, rate, percent, proportion, fraction, ratio) in his words. count: a plain number and
    no share word. ambiguous: a share word but a number that is neither a percentage, a ratio nor a fraction."""
    if number_is_percent(limit, value):
        return "share"
    s = SH.norm(limit or "").lower()
    for m in SH.NUM_RE.finditer(s):
        tok = m.group(0).replace(",", "").rstrip("%").lstrip("+")
        try:
            if abs(float(tok) - float(value)) > 1e-12:
                continue
        except ValueError:
            continue
        if re.match(r"\s*(?:out of|of every|in every|per)\s+(?:\d|a |one |hundred|thousand)", s[m.end():]):
            return "share"
    w = _n(words or "")
    share_word = any(re.search(_word_re(t), w) for t in PCT_WORDS)
    try:
        frac = 0 < abs(float(value)) < 1
    except (TypeError, ValueError):
        frac = False
    if share_word and frac:
        return "share"
    return "ambiguous" if share_word else "count"


_SCALE_WORDS = {"hundred": 100, "a hundred": 100, "one hundred": 100, "thousand": 1000, "a thousand": 1000,
                "one thousand": 1000}


def owner_fraction(limit, value, words):
    """rc7 (review recheck v06, B1 scale): the owner's share as a fraction of 1, or None when he does not state a share.
    10% -> 0.10; '3 out of 100' (of every / in every / per) -> 0.03; a decimal under 1 with a share word -> itself."""
    if owner_states(limit, value, words) != "share":
        return None
    if number_is_percent(limit, value):
        return float(value) / 100.0
    s = SH.norm(limit or "").lower()
    for m in SH.NUM_RE.finditer(s):
        tok = m.group(0).replace(",", "").rstrip("%").lstrip("+")
        try:
            if abs(float(tok) - float(value)) > 1e-12:
                continue
        except ValueError:
            continue
        r = re.match(r"\s*(?:out of|of every|in every|per)\s+(?:([0-9][0-9,]*(?:\.[0-9]+)?)|(a hundred|one hundred|hundred|"
                     r"a thousand|one thousand|thousand))\b", s[m.end():])
        if r:
            d = float(r.group(1).replace(",", "")) if r.group(1) else float(_SCALE_WORDS[r.group(2)])
            return float(value) / d if d > 0 else None
    return float(value)


def measured_share(v):
    """rc7: a share measurement is recorded as {"count": n, "of": d} (the counted rows and the rows they are out of), so
    its scale is never guessed. Returns (fraction, None) or (None, why)."""
    if not isinstance(v, dict):
        return None, ("a share/rate is recorded as {\"count\": n, \"of\": d} (counted rows and the rows they are out of), "
                      "not a bare number, so its scale (fraction or percent) cannot be misread")
    n, d = v.get("count"), v.get("of")
    if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (n, d)) or d <= 0 or n < 0 or n > d:
        return None, "a share/rate measurement needs numbers count >= 0 and of > 0 with count <= of"
    return n / d, None


def measure_kind_problem(measure, value, limit, words):
    """None, or why the measure's kind (share/rate vs count) does not match how the owner states the number (rc6: checked
    both ways; a share stated in words refuses a count measure, a count refuses a share measure)."""
    toks = set(t for t in re.split(r"[_\-\s]+", str(measure or "").lower()) if t)
    pct_measure = bool(toks & PCT_WORDS)
    how = owner_states(limit, value, words)
    if how == "ambiguous":
        return (f"the owner's words name a share/rate but state {value} neither as a percentage, a ratio ('X out of Y') nor "
                f"a fraction under 1; the measure kind cannot be checked")
    if how == "share" and not pct_measure:
        return f"measure {measure!r} is a count but the owner states {value} as a share/rate"
    if how == "count" and pct_measure:
        return f"measure {measure!r} is a share/rate but the owner states {value} as a count (no % and no share/rate word)"
    return None


def load(g):
    """(present, valid, conditions, detail)."""
    root = g.root
    if not os.path.exists(os.path.join(root, RULING)):
        return False, False, [], "no conditional ruling captured"
    r = g.load(RULING, "Conditional 2F ruling") or {}
    probs = []
    lk, err = load_json_strict(os.path.join(root, SH.lock_rel("2")))
    rec, err2 = load_json_strict(os.path.join(root, SH.record_rel("2")))
    if err or err2 or not isinstance(lk, dict) or not isinstance(rec, dict):
        return True, False, [], "Stage 2 owner lock or conversation record missing"
    g.use(SH.lock_rel("2"))
    g.use(SH.record_rel("2"))
    caps = {c.get("id"): c for c in rec.get("captures", []) if isinstance(c, dict)}
    c = caps.get(r.get("capture"))
    lc = caps.get(lk.get("capture"))
    body = None
    if c is None:
        probs.append(f"capture {r.get('capture')!r} is not in the Stage 2 conversation")
    else:
        _, body = SH._capture_body(root, rec, r.get("capture"))
        if c.get("speaker") != "owner":
            probs.append("the ruling capture is not the owner's")
        t, tl = SH.parse_ts(c.get("timestamp")), SH.parse_ts((lc or {}).get("timestamp"))
        if t is None or tl is None or t > tl:
            probs.append("the ruling is not captured at the Stage 2 lock (later than the lock capture, or no time)")
    q = r.get("quote")
    if not (text(q) and body is not None and SH._in(q, body)):
        probs.append("the quote is not in the owner capture")
    conds = r.get("conditions") if isinstance(r.get("conditions"), list) else []
    if not conds:
        probs.append("no conditions stated")
    for x in conds:
        x = x if isinstance(x, dict) else {}
        acc = x.get("accept")
        if not (text(x.get("term")) and isinstance(acc, list) and acc and set(acc) <= {"partly", "no"} and text(x.get("limit"))):
            probs.append(f"condition {x.get('term')!r} malformed (term, accept partly|no, limit)")
        elif not (text(q) and _n(x["term"]) in _n(q)):
            probs.append(f"condition term {x.get('term')!r} is not in the owner's words")
        else:
            cl = term_clauses(q, x["term"])
            lv = [a for a in acc if not any(LEVEL_WORDS[a].search(c) for c in cl)]
            if lv:
                probs.append(f"condition {x['term']!r} accepts {lv} but the owner's clause for that term does not allow that level")
            if not (body is not None and SH._in(x["limit"], body)):
                probs.append(f"condition {x['term']!r} limit is not the owner's words (not found in the capture)")
            b = x.get("bound")
            if b is not None:
                keys = [k for k in BOUND_KEYS if k in b] if isinstance(b, dict) else []
                v = b.get(keys[0]) if len(keys) == 1 else None
                ok_b = (isinstance(b, dict) and text(b.get("measure")) and len(keys) == 1
                        and isinstance(v, (int, float)) and not isinstance(v, bool))
                nums = SH.numbers(x["limit"]) if ok_b else []
                if not ok_b:
                    probs.append(f"condition {x['term']!r} bound malformed ({{measure, exactly one of {list(BOUND_KEYS)}: number}})")
                elif not any(abs(float(n) - float(v)) < 1e-12 for n in nums):
                    probs.append(f"condition {x['term']!r} bound {v} is not a number the owner's limit states")
                else:
                    key = keys[0]
                    dirs = bound_direction(x["limit"], v)
                    if dirs != {key}:
                        probs.append(f"condition {x['term']!r} bound {key} {v}: the owner's words state "
                                     f"{sorted(dirs) or 'no direction'} for that number (at most / no more than -> max, "
                                     f"less than / under -> max_exclusive, at least / no less than -> min, more than / "
                                     f"over -> min_exclusive)")
                    okm, miss = measure_named(b.get("measure"), " ".join([x["limit"]] + cl))
                    if not okm:
                        probs.append(f"condition {x['term']!r} bound measure {b.get('measure')!r} is not named in the "
                                     f"owner's words (missing {miss})")
                    kp = measure_kind_problem(b.get("measure"), v, x["limit"], " ".join([x["limit"]] + cl))
                    if kp:
                        probs.append(f"condition {x['term']!r} bound: {kp}")
                    else:
                        fr = owner_fraction(x["limit"], v, " ".join([x["limit"]] + cl))
                        x.pop("_fraction", None)
                        if fr is not None:
                            x["_fraction"] = fr      # rc7: the owner's share on the scale of 1 (in memory only)
    return True, not probs, (conds if not probs else []), ("valid: " + ", ".join(f"{x['term']} {x['accept']}" for x in conds)
                                                        if not probs else "; ".join(probs))


def _term_within(t, cond):
    """(ok, why) for one weak term against its condition: the level is accepted and the recorded limit is the stated one."""
    if cond is None:
        return False, "no stated condition for this term"
    if t.get("confirmed") not in cond["accept"]:
        return False, f"confirmed {t.get('confirmed')} (the owner accepts {cond['accept']})"
    b = cond.get("bound")
    if isinstance(b, dict):
        m = t.get("measured") if isinstance(t.get("measured"), dict) else {}
        v = m.get(b.get("measure"))
        fr = cond.get("_fraction")
        if fr is not None:
            # rc7 (review recheck v06, B1 scale): a share is compared as a fraction of 1 on both sides: the owner's stated
            # share (10% -> 0.10, 3 out of 100 -> 0.03) and the measured {count, of}
            got, why = measured_share(v)
            if why:
                return False, f"measured {b.get('measure')!r}: {why}"
            key = [k for k in BOUND_KEYS if k in b][0]
            bad = {"max": got > fr + 1e-12, "max_exclusive": got >= fr - 1e-12, "min": got < fr - 1e-12,
                   "min_exclusive": got <= fr + 1e-12}[key]
            if bad:
                return False, (f"measured {b.get('measure')} {v.get('count')} of {v.get('of')} ({got:.6g}) is outside the "
                               f"owner's share {b[key]} as stated ({fr:.6g} of 1, {key})")
            return True, "within the bound"
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            return False, f"no measured {b.get('measure')!r} recorded to check against the owner's bound"
        if "max" in b and v > b["max"]:
            return False, f"measured {b.get('measure')} {v} is above the owner's limit {b['max']}"
        if "max_exclusive" in b and v >= b["max_exclusive"]:
            return False, f"measured {b.get('measure')} {v} is not below the owner's limit {b['max_exclusive']} (less than)"
        if "min" in b and v < b["min"]:
            return False, f"measured {b.get('measure')} {v} is below the owner's limit {b['min']}"
        if "min_exclusive" in b and v <= b["min_exclusive"]:
            return False, f"measured {b.get('measure')} {v} is not above the owner's limit {b['min_exclusive']} (more than)"
        return True, "within the bound"
    if not (text(t.get("limit")) and _n(t["limit"]) == _n(cond["limit"])):
        return False, f"recorded limit {t.get('limit')!r} is not the owner's stated limit {cond['limit']!r}"
    return True, "the owner's stated limit"


def outside(qs, conds):
    """Limits outside the stated conditions: ['question-1: term X confirmed no ...', 'question-1: answered partly ...']."""
    by = {_n(x["term"]): x for x in conds}
    out = []
    for q in qs:
        q = q if isinstance(q, dict) else {}
        qid = q.get("question_id")
        terms = [t for t in q.get("terms", []) if isinstance(t, dict)] if isinstance(q.get("terms"), list) else []
        weak = [t for t in terms if t.get("confirmed") in ("partly", "no")]
        for t in weak:
            ok, why = _term_within(t, by.get(_n(t.get("term"))))
            if not ok:
                out.append(f"{qid}: term {t.get('term')!r} {why}")
        if q.get("feasibility") in ("partly", "no"):
            lowest = min((RANK.get(t.get("confirmed"), 0) for t in terms), default=2)
            if not weak or RANK.get(q.get("feasibility"), 0) != lowest:
                out.append(f"{qid}: answered {q.get('feasibility')} beyond any stated term limit")
    return out


def _ts(s):
    from gates.approval import _ts as ats
    return ats(s)


def owner_decision_checks(root, od):
    """(ok, detail) for an escalated 2F decision: the owner's own words, captured (rc2, review B1; an uncaptured
    approval_text plus a timestamp never counts).
    owner_decision {decision proceed|stop, approval_text, approval_timestamp, capture {path, sha256}}: the capture is under
    captures/stage2F_owner/ (python3 -m gates.approval capture --stage 2F), current, speaker owner, stage 2F; the text is in
    it; the timestamp has seconds and a zone, equals the capture time, is after the Stage 2 owner lock and not in the
    future; "proceed" uses a proceed word, not negated or conditional; "stop" uses a stop word."""
    if not isinstance(od, dict):
        return False, "no owner_decision"
    probs = []
    dec, q, cap = od.get("decision"), od.get("approval_text"), od.get("capture")
    if dec not in ("proceed", "stop"):
        probs.append("decision must be proceed or stop")
    h = body = None
    if isinstance(cap, dict) and text(cap.get("path")) and str(cap["path"]).startswith(DECISION_DIR + "/") \
            and safe_rel(root, cap["path"]) and ref_current(root, cap):
        with open(safe_rel(root, cap["path"]), "rb") as fh:
            h, body = SH.parse_capture(fh.read())
    if not (isinstance(h, dict) and h.get("SPEAKER") == "owner" and h.get("STAGE") == "2F"):
        probs.append(f"not captured: capture {{path, sha256}} under {DECISION_DIR}/, current, speaker owner, stage 2F")
    elif not SH._in(q, body):
        probs.append("approval_text is not in the owner capture")
    t = _ts(od.get("approval_timestamp"))
    if t is None or not isinstance(h, dict) or _ts(h.get("TIMESTAMP")) != t:
        probs.append("approval_timestamp (seconds and zone) must equal the capture time")
    lk, _ = load_json_strict(os.path.join(root, SH.lock_rel("2")))
    rec, _ = load_json_strict(os.path.join(root, SH.record_rel("2")))
    lc = next((c for c in (rec or {}).get("captures", []) if isinstance(c, dict) and isinstance(lk, dict)
               and c.get("id") == lk.get("capture")), None) if isinstance(rec, dict) else None
    tl = SH.parse_ts((lc or {}).get("timestamp"))
    if t is None or tl is None or not t > tl or t > datetime.datetime.now(datetime.timezone.utc):
        probs.append("the decision must be after the Stage 2 owner lock and not in the future")
    if dec == "proceed" and not (text(q) and PROCEED_RE.search(q) and not SH.NEGATION_RE.search(q)):
        probs.append("a proceed decision needs a plain proceed word, not negated or conditional")
    if dec == "stop" and not (text(q) and STOP_RE.search(q)):
        probs.append("a stop decision needs the owner's stop words")
    return not probs, ("; ".join(probs) if probs else f"owner decided {dec} in his captured words")
