"""END_REPLY binding shared by G0 (packet._check_reply), the clerical runner (handoff intake) and the R-port review
coverage check (methodology.m_review_coverage `bound`), FIX_PLAN_v01 item 3.

A bound packet names its send id and its one nonce:
    SEND_ID: <send id>
    REPLY ENDS WITH: ANSWERED <packet id> + list of produced files, then END_REPLY <send id> <nonce>
and its reply must end with exactly these two non-empty lines, nothing after them:
    ANSWERED <packet id>
    END_REPLY <send id> <nonce>
Intake never adds or repairs a marker: an unbound reply is refused before anything is saved.
"""
from __future__ import annotations

import re
import secrets

END_REPLY_RE = re.compile(r"END_REPLY\s+(?P<sid>[A-Za-z0-9][A-Za-z0-9_.:-]*)\s+(?P<nonce>[A-Za-z0-9_-]{8,})")
INDEX_FLAG = ("reply_binding", "end_reply")


def new_binding(pid):
    """(send id, nonce) for one send: one fresh nonce per send, never reused."""
    return f"{pid}-S{secrets.token_hex(3)}", secrets.token_hex(16)


def contract_line(pid, sid, nonce):
    return f"REPLY ENDS WITH: ANSWERED {pid} + list of produced files, then END_REPLY {sid} {nonce}"


def packet_binding(fields):
    """(send id, nonce) named by a parsed packet, or (None, None) when the packet carries no binding."""
    sid = (fields.get("SEND_ID") or [""])[0].strip() if fields.get("SEND_ID") else ""
    rew = " ".join(fields.get("REPLY ENDS WITH") or [])
    m = END_REPLY_RE.search(rew)
    if not sid and not m:
        return None, None
    return (sid or None), (m.group("nonce") if m else None)


def contract_ok(fields):
    """(ok, detail): SEND_ID present and the reply contract names END_REPLY with that send id and a nonce."""
    sid = (fields.get("SEND_ID") or [""])[0].strip() if fields.get("SEND_ID") else ""
    m = END_REPLY_RE.search(" ".join(fields.get("REPLY ENDS WITH") or []))
    ok = bool(sid) and m is not None and m.group("sid") == sid
    return ok, ("SEND_ID and REPLY ENDS WITH `... then END_REPLY <SEND_ID> <nonce>` agree" if ok else
                f"SEND_ID {sid or None!r}; END_REPLY in the contract {m.group(0) if m else None!r}")


def end_reply_ok(txt, sid, nonce):
    """The R `bound` end-marker rule (methodology.m_review_coverage), unchanged: the trimmed reply ends with the marker."""
    return isinstance(txt, str) and txt.strip(" \t\r\n").endswith(f"END_REPLY {sid} {nonce}")   # R trimws()


def reply_tail(body, pid, sid, nonce):
    """(ok, detail) for a bound reply: the last two non-empty lines are `ANSWERED <pid>` then `END_REPLY <sid> <nonce>`."""
    lines = [x.strip() for x in (body or "").splitlines() if x.strip()]
    last = lines[-1] if lines else ""
    prev = lines[-2] if len(lines) > 1 else ""
    want = f"END_REPLY {sid} {nonce}"
    if not END_REPLY_RE.fullmatch(last or "-"):
        if any(END_REPLY_RE.fullmatch(x) for x in lines):
            return False, "text after the END_REPLY line (the marker must be the last line)"
        return False, "no END_REPLY line (the reply is not bound to its send)"
    if last != want:
        m = END_REPLY_RE.fullmatch(last)
        what = "send id" if m.group("sid") != sid else "nonce"
        return False, f"END_REPLY names the wrong {what} (not this send's binding)"
    if prev != f"ANSWERED {pid}":
        return False, f"the line before END_REPLY must be `ANSWERED {pid}`"
    if not end_reply_ok(body, sid, nonce):
        return False, "end marker rule (R bound) not met"
    return True, "ANSWERED then END_REPLY with this send's id and nonce"
