"""One resumable clerical runner for packet handoffs (FIX_PLAN_v01 item 2; Stage 3 review problem 2).

It wraps the existing tools and never replaces a check: packet.g0 (GD is folded into the same G0 call, as G0 already
runs the derivability checks), packet._check_superseded (through G0), packet.promote, run.run_gate,
attempt.attempt_check, and close.close_check / record_close. G0 stays per packet: it runs before the send is recorded
and again after every capture.

Commands (exit 0 done, 1 refused or stopped, 2 usage):
  python3 -m gates.handoff request <root> --op prepare|send-record|intake|close [--packet-id ID]
      prints the request: the ledger prefix {lines, sha256, bytes}, every Parent ledger line after the last runner line
      (auto-named, so no request misses one), the idempotency key and its input hashes.
  python3 -m gates.handoff prepare <root> --packet-id ID --body FILE --expect-ledger LINES:SHA256 [--supersedes OLD --reason TEXT]
      renders and indexes the packet (draft; write-once file under packets/), and only then marks OLD superseded.
  python3 -m gates.handoff send-record <root> --packet-id ID --ack TEXT --expect-ledger LINES:SHA256 [--ai NAME] [--ops-role ROLE]
      after the Parent's delivery acknowledgement: G0 PASS required, seals the packet (sent + sha256), appends the send
      to artifacts/operations/<stage>.json.
  python3 -m gates.handoff intake <root> --packet-id ID --reply FILE --expect-ledger LINES:SHA256
      saves the reply verbatim (write-once, 0444), writes the capture record, marks the packet captured, runs G0 with an
      attempt id and gates.attempt on it, promotes on PASS, runs the readiness precheck (Stage 3 and 4) and logs it.
  python3 -m gates.handoff close <root> --gate GID --expect-ledger LINES:SHA256
      close_check + record_close (refused on FAIL).
  python3 -m gates.handoff resume <root>
      completes any interrupted transaction from its journal (every step is idempotent).

Every write op first checks the ledger prefix the request was made on: the same line count and the same sha256 of those
lines. A line added after the request (for example a new Parent decision) stops the runner before any write; the
request is regenerated, never silently accepted. The idempotency key is (run, packet version, operation, input hashes):
an identical retry returns the recorded result and writes nothing; a conflicting duplicate (same packet, other bytes)
stops and keeps the original bytes. Each op appends one ledger line (atomic append + fsync) that names the Parent lines.
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import json
import os
import re
import sys

from gates import reply_binding as RB
from gates.common import FAIL, PASS, load_json_strict, ref_of, safe_rel, sha256_bytes, sha256_file, text, write_json_atomic

INDEX = "artifacts/packets/index.json"
TX_DIR = "artifacts/handoff/tx"
STATE = "artifacts/handoff/state.json"
OPS_STAGE = {"1": "start", "2": "framing", "2F": "feasibility", "3": "design", "4": "execution", "5": "finish"}
OPS_ROLE = {"lead-designer": "designer_a", "second-designer": "designer_b", "risk-reviewer": "risk_reviewer",
            "sql-analyst": "sql_analyst", "analyst-r-a": "analyst_r_a", "analyst-r-b": "analyst_r_b"}
RUNNER_ACTOR = "gate_runner"
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_CRASH_AT = None      # tests: name of a step at which to raise (simulated interruption)


class Stop(Exception):
    """The runner refuses or stops; nothing after the stop point is written."""


class Crash(Exception):
    """Simulated interruption (tests only)."""


def _crash(step):
    if _CRASH_AT == step:
        raise Crash(step)


def now_local():
    return datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()


# ------------------------------------------------------------------------------------------------ ledger
def ledger_path(root, ledger=None):
    return ledger or os.environ.get("CPL_LEDGER") or os.path.join(root, "control", "run_ledger.jsonl")


def _ledger_lines(path):
    if not os.path.exists(path):
        return []
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw and not raw.endswith(b"\n"):
        raise Stop(f"ledger {path} does not end with a newline (torn write); stop and report")
    return raw.splitlines(keepends=True)


def ledger_prefix(path, n=None):
    lines = _ledger_lines(path)
    n = len(lines) if n is None else n
    data = b"".join(lines[:n])
    return {"lines": n, "sha256": sha256_bytes(data), "bytes": len(data)}


def parent_lines(path):
    """Every ledger line after the last runner line, auto-named (line number, event, sha256 of the line)."""
    lines = _ledger_lines(path)
    last = 0
    for i, raw in enumerate(lines, 1):
        try:
            d = json.loads(raw)
        except ValueError:
            raise Stop(f"ledger line {i} is not JSON; stop and report") from None
        if isinstance(d, dict) and d.get("actor") == RUNNER_ACTOR:
            last = i
    out = []
    for i in range(last + 1, len(lines) + 1):
        d = json.loads(lines[i - 1])
        out.append({"line": i, "event": str(d.get("event", ""))[:120] if isinstance(d, dict) else "", "sha256": sha256_bytes(lines[i - 1])})
    return out


def check_prefix(path, expect):
    """Stop unless the ledger is exactly the prefix the request was made on (count and hash)."""
    if not (isinstance(expect, dict) and isinstance(expect.get("lines"), int) and text(expect.get("sha256"))):
        raise Stop("no ledger prefix given (--expect-ledger LINES:SHA256 from `gates.handoff request`)")
    cur = ledger_prefix(path)
    if cur["lines"] != expect["lines"]:
        raise Stop(f"stale request: ledger has {cur['lines']} lines, the request was made on {expect['lines']}; "
                   f"new lines {[p['line'] for p in parent_lines(path) if p['line'] > expect['lines']]} must be named: regenerate the request")
    if cur["sha256"] != expect["sha256"].lower():
        raise Stop("stale request: the ledger prefix hash differs (earlier lines changed); stop and report")
    return cur


def append_ledger(path, obj):
    """Atomic append + fsync of one JSON line carrying prior_ledger {sha256, bytes, lines}."""
    prior = ledger_prefix(path)
    obj = dict(obj, prior_ledger=prior)
    line = (json.dumps(obj, ensure_ascii=False, sort_keys=False) + "\n").encode("utf-8")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, line)
        os.fsync(fd)
    finally:
        os.close(fd)
    return ledger_prefix(path)


def _ledger_has_tx(path, key):
    for raw in _ledger_lines(path):
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("tx_key") == key:
            return True
    return False


# ------------------------------------------------------------------------------------------------ index and ops
def _index(root):
    idx, err = load_json_strict(os.path.join(root, INDEX))
    if err == "missing":
        return {"packets": []}
    if err or not isinstance(idx, dict) or not isinstance(idx.get("packets"), list):
        raise Stop(f"{INDEX}: {err or 'packets list missing'}")
    return idx


def _row(idx, pid):
    hit = [p for p in idx["packets"] if isinstance(p, dict) and p.get("id") == pid]
    return hit[0] if len(hit) == 1 else None


def _write_index(root, idx):
    write_json_atomic(idx, os.path.join(root, INDEX))


def _packet_fields(root, rel):
    from gates.packet import parse_packet
    with open(os.path.join(root, rel), "rb") as fh:
        return parse_packet(fh.read().decode("utf-8"))


def _stage_of(fields):
    return (fields.get("STAGE") or [""])[0].strip().upper()


def ops_rel(stage):
    return f"artifacts/operations/{OPS_STAGE.get(stage, 'other')}.json"


def _ops(root, stage):
    o, err = load_json_strict(os.path.join(root, ops_rel(stage)))
    if err == "missing":
        return {"stage": OPS_STAGE.get(stage, "other"), "sends": []}
    if err or not isinstance(o, dict) or not isinstance(o.get("sends"), list):
        raise Stop(f"{ops_rel(stage)}: {err or 'sends list missing'}")
    return o


def _write_once_bytes(full, data, mode=0o444):
    """Write-once with O_EXCL; an existing file with the same bytes is accepted (idempotent), other bytes stop."""
    if os.path.exists(full):
        with open(full, "rb") as fh:
            if fh.read() == data:
                return False
        raise Stop(f"{os.path.basename(full)} already exists with other bytes; the original is kept")
    os.makedirs(os.path.dirname(full), exist_ok=True)
    fd = os.open(full, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(full, mode)
    return True


# ------------------------------------------------------------------------------------------------ transactions
def tx_key(run, pid, op, inputs):
    blob = json.dumps({"run": run, "packet": pid, "op": op, "inputs": sorted(inputs.items())}, sort_keys=True)
    return sha256_bytes(blob.encode("utf-8"))


def _tx_path(root, op, pid, key):
    return os.path.join(root, TX_DIR, f"{op}-{pid}-{key[:16]}.json")


def _tx_load(root, op, pid, key):
    tx, err = load_json_strict(_tx_path(root, op, pid, key))
    return tx if isinstance(tx, dict) and not err else None


def _tx_save(root, tx):
    write_json_atomic(tx, _tx_path(root, tx["op"], tx["packet"], tx["key"]))


def _run_id(root):
    st, err = load_json_strict(os.path.join(root, STATE))
    return st.get("run") if isinstance(st, dict) and text(st.get("run")) else os.path.basename(os.path.realpath(root))


def _begin(root, ledger, op, pid, inputs, expect, resume_args=None):
    """(tx, fresh): an identical earlier transaction is returned as is; a new one checks the ledger prefix first.
    resume_args: what `resume` needs to finish the transaction after an interruption (stored with the journal)."""
    key = tx_key(_run_id(root), pid, op, inputs)
    tx = _tx_load(root, op, pid, key)
    if tx is not None:
        return tx, False
    check_prefix(ledger, expect)
    tx = {"op": op, "packet": pid, "key": key, "inputs": inputs, "run": _run_id(root), "started_at": now_local(),
          "expect_ledger": expect, "parent_lines": parent_lines(ledger), "steps": {}, "done": False,
          "resume_args": resume_args or {}}
    _tx_save(root, tx)
    return tx, True


def _step(root, tx, name, fn):
    if name in tx["steps"]:
        return tx["steps"][name]
    _crash(name)
    out = fn()
    tx["steps"][name] = out if out is not None else True
    _tx_save(root, tx)
    return tx["steps"][name]


def _finish(root, ledger, tx, event, extra):
    def log():
        if _ledger_has_tx(ledger, tx["key"]):
            return "already logged"
        line = {"at": now_local(), "actor": RUNNER_ACTOR, "tool": "gates.handoff", "event": event, "op": tx["op"],
                "packet": tx["packet"], "tx_key": tx["key"], "parent_lines_named": tx["parent_lines"],
                "steps": sorted(tx["steps"]), **extra}
        out = append_ledger(ledger, line)
        _crash("after_ledger_append")      # tests: interrupted after the append, before the journal is marked
        return out
    _step(root, tx, "ledger", log)
    tx["done"] = True
    tx["finished_at"] = tx.get("finished_at") or now_local()
    _tx_save(root, tx)
    return tx


def _pending_conflict(root, op, pid, key):
    d = os.path.join(root, TX_DIR)
    if not os.path.isdir(d):
        return None
    for n in sorted(os.listdir(d)):
        if n.startswith(f"{op}-{pid}-") and not n.endswith(f"{key[:16]}.json"):
            return n
    return None


# ------------------------------------------------------------------------------------------------ operations
def prepare(root, pid, body, expect, supersedes=None, reason=None, ledger=None):
    """Render (write-once) and index the packet as draft; only then mark the packet it replaces superseded."""
    from gates.packet import parse_packet
    ledger = ledger_path(root, ledger)
    if not ID_RE.match(pid or ""):
        raise Stop("packet id: letters, digits, _ . - only")
    data = body if isinstance(body, bytes) else body.encode("utf-8")
    fields = parse_packet(data.decode("utf-8"))
    if (fields.get("PACKET_ID") or [""])[0].strip() != pid:
        raise Stop(f"PACKET_ID in the body must equal {pid}")
    stage = _stage_of(fields)
    rel = f"packets/stage{stage.lower()}/{pid}.md"
    inputs = {"body": sha256_bytes(data), "supersedes": supersedes or ""}
    tx, fresh = _begin(root, ledger, "prepare", pid, inputs, expect,
                       {"body_b64": base64.b64encode(data).decode("ascii"), "supersedes": supersedes, "reason": reason})
    if tx["done"]:
        return dict(tx, idempotent=True)
    conflict = _pending_conflict(root, "prepare", pid, tx["key"])
    if conflict:
        raise Stop(f"packet {pid} was already prepared with other bytes ({conflict}); a correction is a new version")
    # FIX_PLAN_v01 item 3: the renderer adds this send's id and its one nonce (kept in the journal, so a resume reuses it).
    rendered = _step(root, tx, "render", lambda: render_binding(pid, data, fields))
    data = base64.b64decode(rendered["body_b64"])
    fields = parse_packet(data.decode("utf-8"))
    pre = _step(root, tx, "preflight", lambda: preflight(root, pid, data, fields))
    if pre.get("result") != PASS:
        tx["steps"].pop("preflight", None)
        _tx_save(root, tx)
        raise Stop(f"packet preflight refused {pid}: {pre.get('failing')}")
    _step(root, tx, "write_packet", lambda: (_write_once_bytes(os.path.join(root, rel), data), ref_of(root, rel))[1])

    def index_new():
        idx = _index(root)
        if _row(idx, pid) is None:
            idx["packets"].append({"id": pid, "path": rel, "status": "draft"})
        idx[RB.INDEX_FLAG[0]] = RB.INDEX_FLAG[1]       # every packet in this run is bound (G0 enforces it)
        _write_index(root, idx)
        return {"indexed": pid}
    _step(root, tx, "index", index_new)
    if supersedes:
        def sup():
            idx = _index(root)
            old = _row(idx, supersedes)
            if old is None:
                raise Stop(f"{supersedes} is not in the index")
            if old.get("superseded_by") not in (None, pid):
                raise Stop(f"{supersedes} is already superseded by {old.get('superseded_by')}")
            old.update(superseded_by=pid, superseded_reason=reason or f"replaced by {pid}", superseded_at=now_local())
            _write_index(root, idx)
            return {"superseded": supersedes}
        _step(root, tx, "supersede", sup)
    return _finish(root, ledger, tx, f"packet prepared (runner): {pid}", {"packet_ref": tx["steps"]["write_packet"]})


def render_binding(pid, data, fields):
    """Add SEND_ID and the END_REPLY contract when the body has none; a body that already names a binding must agree."""
    sid, nonce = RB.packet_binding(fields)
    if sid or nonce:
        ok, det = RB.contract_ok(fields)
        if not ok:
            raise Stop(f"packet binding malformed: {det}")
        return {"body_b64": base64.b64encode(data).decode("ascii"), "send_id": sid, "rendered": False}
    sid, nonce = RB.new_binding(pid)
    out, done_id, done_rew = [], False, False
    for line in data.decode("utf-8").splitlines(keepends=True):
        if line.startswith("REPLY ENDS WITH:") and not done_rew:
            out.append(RB.contract_line(pid, sid, nonce) + "\n")
            done_rew = True
            continue
        out.append(line)
        if line.startswith("PACKET_ID:") and not done_id:
            out.append(f"SEND_ID: {sid}\n")
            done_id = True
    if not (done_id and done_rew):
        raise Stop("the body needs PACKET_ID and REPLY ENDS WITH lines for the renderer to bind the send")
    return {"body_b64": base64.b64encode("".join(out).encode("utf-8")).decode("ascii"), "send_id": sid, "rendered": True}


def preflight(root, pid, data, fields):
    """Packet preflight before send (extended in item 7). Returns {result, failing[]}."""
    return {"result": PASS, "failing": []}


def send_record(root, pid, ack, expect, ai="grok", ops_role=None, ledger=None):
    """Record a send after the Parent's delivery acknowledgement: G0 PASS, seal, operations entry."""
    from gates.run import run_gate
    ledger = ledger_path(root, ledger)
    idx = _index(root)
    row = _row(idx, pid)
    if row is None:
        raise Stop(f"{pid} is not in the index; prepare it first")
    if not text(ack):
        raise Stop("--ack (the delivery acknowledgement) is required before a send is recorded")
    psha = sha256_file(os.path.join(root, row["path"]))
    tx, fresh = _begin(root, ledger, "send-record", pid, {"packet": psha, "ack": sha256_bytes(ack.encode())}, expect,
                       {"ack": ack, "ai": ai, "ops_role": ops_role})
    if tx["done"]:
        return dict(tx, idempotent=True)
    if row.get("status") not in ("draft", "sent") or (row.get("status") == "sent" and "seal" not in tx["steps"]):
        raise Stop(f"{pid} status is {row.get('status')!r}; only a draft packet is sent")
    fields = _packet_fields(root, row["path"])
    stage = _stage_of(fields)

    def g0_presend():
        rec = run_gate("G0", root, record=False)
        mine = [c["check"] for c in rec["checks"] if c["result"] != PASS and (f"Packet {pid} " in c["check"] or not c["check"].startswith("Packet "))]
        if mine:
            raise Stop(f"G0 FAIL before send for {pid}: {mine[:6]}")
        return {"result": rec["result"], "failing_other_packets": [c["check"] for c in rec["checks"] if c["result"] != PASS][:6]}
    _step(root, tx, "g0_presend", g0_presend)

    def seal():
        idx2 = _index(root)
        r2 = _row(idx2, pid)
        r2.update(status="sent", sha256=psha)
        _write_index(root, idx2)
        return {"sealed": psha}
    _step(root, tx, "seal", seal)

    def ops():
        from gates.packet import INPUT_RE
        o = _ops(root, stage)
        sid = send_id_of(fields, pid)
        if any(isinstance(s, dict) and s.get("id") == sid for s in o["sends"]):
            return {"send": sid, "existing": True}
        n = nonce_of(fields)
        if n and any(isinstance(s, dict) and s.get("nonce") == n for s in o["sends"]):
            raise Stop(f"nonce of {pid} is already used by another send; a reused nonce is refused")
        atts = []
        for line in fields.get("INPUTS") or []:
            m = INPUT_RE.match(line)
            if m:
                atts.append({"path": m.group("path"), "sha256": m.group("sha").lower()})
        role = ops_role or OPS_ROLE.get(re.sub(r"[\s_]+", "-", (fields.get("ROLE") or [""])[0].strip().lower()), "other")
        o["sends"].append({"id": sid, "ai": ai, "role": role, "send_kind": "review", "nonce": nonce_of(fields),
                           "packet": {"path": row["path"], "sha256": psha}, "attachments": atts, "ack": ack})
        write_json_atomic(o, os.path.join(root, ops_rel(stage)))
        return {"send": sid}
    _step(root, tx, "operations", ops)
    return _finish(root, ledger, tx, f"packet send recorded (runner): {pid}", {"packet_sha256": psha})


def send_id_of(fields, pid):
    """Send id named in the packet (item 3); the packet id when the packet names none."""
    v = (fields.get("SEND_ID") or [""])[0].strip() if "SEND_ID" in fields else ""
    return v or pid


def nonce_of(fields):
    """Nonce named in the packet's reply contract (item 3), or None."""
    return RB.packet_binding(fields)[1]


def intake(root, pid, reply_bytes, expect, ledger=None, phase=None):
    """Save the reply verbatim, capture, G0 (+attempt), promote on PASS, readiness precheck, ledger line."""
    from gates import attempt as A
    from gates import derivability as DV
    from gates import packet as PK
    from gates.run import run_gate
    ledger = ledger_path(root, ledger)
    idx = _index(root)
    row = _row(idx, pid)
    if row is None:
        raise Stop(f"{pid} is not in the index")
    rsha = sha256_bytes(reply_bytes)
    fields = _packet_fields(root, row["path"])
    stage = _stage_of(fields)
    rel = f"transcripts/{OPS_STAGE.get(stage, 'other')}/{pid}_reply.md"
    full = os.path.join(root, rel)
    # a conflicting duplicate: this packet already has a reply with other bytes -> stop, keep the original
    if os.path.exists(full) and sha256_file(full) != rsha:
        raise Stop(f"conflicting reply for {pid}: a reply with other bytes is already captured; the original is kept")
    key = tx_key(_run_id(root), pid, "intake", {"packet": row.get("sha256") or "", "reply": rsha})
    if _tx_load(root, "intake", pid, key) is None:
        reply_binding(root, pid, fields, reply_bytes)     # refused before any journal or write (never fabricated)
    conflict = _pending_conflict(root, "intake", pid, key)
    if conflict:
        raise Stop(f"conflicting reply for {pid}: another reply is already in intake ({conflict}); the original is kept")
    tx, fresh = _begin(root, ledger, "intake", pid, {"packet": row.get("sha256") or "", "reply": rsha}, expect,
                       {"reply_b64": base64.b64encode(reply_bytes).decode("ascii"), "phase": phase})
    if tx["done"]:
        return dict(tx, idempotent=True)
    if row.get("status") not in ("sent", "captured", "answered"):
        raise Stop(f"{pid} status is {row.get('status')!r}; only a sent packet takes a reply")
    _step(root, tx, "bind", lambda: reply_binding(root, pid, fields, reply_bytes))
    _step(root, tx, "save_reply", lambda: (_write_once_bytes(full, reply_bytes), ref_of(root, rel))[1])

    def capture():
        crel = f"captures/{OPS_STAGE.get(stage, 'other')}/{send_id_of(fields, pid)}.json"
        rec = {"send_id": send_id_of(fields, pid), "reply": {"path": rel, "sha256": rsha}, "capture_sha256": rsha,
               "packet": {"path": row["path"], "sha256": row.get("sha256")}, "captured_at": now_local(), "tool": "gates.handoff"}
        n = nonce_of(fields)
        if n:
            rec["nonce"] = n
        data = (json.dumps(rec, indent=2) + "\n").encode("utf-8")
        cfull = os.path.join(root, crel)
        if not os.path.exists(cfull):
            _write_once_bytes(cfull, data)
        return ref_of(root, crel)
    cap = _step(root, tx, "capture", capture)

    def index_cap():
        idx2 = _index(root)
        r2 = _row(idx2, pid)
        if r2.get("status") == "sent":
            r2.update(status="captured", reply={"path": rel, "sha256": rsha})
            _write_index(root, idx2)
        return {"status": r2.get("status")}
    _step(root, tx, "index_captured", index_cap)

    def ops():
        o = _ops(root, stage)
        sid = send_id_of(fields, pid)
        s = next((x for x in o["sends"] if isinstance(x, dict) and x.get("id") == sid), None)
        if s is None:
            raise Stop(f"send {sid} is not in {ops_rel(stage)}; the send was never recorded")
        s.update(reply={"path": rel, "sha256": rsha}, capture=cap)
        write_json_atomic(o, os.path.join(root, ops_rel(stage)))
        return {"send": sid}
    _step(root, tx, "operations", ops)

    def g0():
        rec = run_gate("G0", root)
        ok, det = A.attempt_check(root, "G0", rec["attempt_id"])
        return {"attempt_id": rec["attempt_id"], "result": rec["result"], "attempt_check": ok, "detail": det,
                "failing": [c["check"] for c in rec["checks"] if c["result"] != PASS][:10],
                "missing_input_lines": len(DV.missing_lines(reply_bytes.decode("utf-8", "replace")))}
    g = _step(root, tx, "g0", g0)

    def promote():
        if not (g["result"] == PASS and g["attempt_check"]):
            return {"promoted": False, "why": "G0 FAIL; the packet stays captured"}
        code, msg = PK.promote(root, pid)
        return {"promoted": code == 0, "message": msg}
    pr = _step(root, tx, "promote", promote)

    def ready():
        if stage not in ("3", "4"):
            return {"stage": stage, "result": "n/a"}
        from gates import readiness as RD
        rd = RD.design_readiness_checks(root, phase or "intake", stage)
        return {"phase": rd["phase"], "result": rd["result"], "counts": rd["counts"],
                "not_pass": [{"check": c["check"], "result": c["result"], "due": c["due"]} for c in rd["checks"] if c["result"] != PASS][:40]}
    rd = _step(root, tx, "readiness", ready)
    tx = _finish(root, ledger, tx, f"reply captured (runner): {pid}",
                 {"reply": {"path": rel, "sha256": rsha}, "g0": {k: g[k] for k in ("attempt_id", "result", "attempt_check")},
                  "promoted": pr.get("promoted"), "readiness": {k: rd.get(k) for k in ("phase", "result", "counts")}})
    if not pr.get("promoted"):
        raise Stop(f"{pid} captured but not answered: G0 {g['result']} {g['failing'][:6]}")
    return tx


def reply_binding(root, pid, fields, reply_bytes):
    """END_REPLY binding before anything is saved (item 3). Intake never fabricates or repairs a marker."""
    sid, nonce = RB.packet_binding(fields)
    if not (sid or nonce) and _index(root).get(RB.INDEX_FLAG[0]) != RB.INDEX_FLAG[1]:
        return {"bound": None, "note": "legacy packet without a binding"}
    try:
        body = reply_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise Stop("reply is not UTF-8 text; refused") from None
    ok, det = RB.reply_tail(body, pid, sid, nonce) if (sid and nonce) else (False, "packet carries no complete binding")
    if not ok:
        raise Stop(f"unbound reply refused for {pid}: {det}")
    return {"bound": True, "send_id": sid}


def close(root, gate_id, expect, ledger=None, key_inputs=None):
    from gates import close as CL
    from gates.common import gate_record_read
    ledger = ledger_path(root, ledger)
    recs = {}
    for gid in CL.required_gates(gate_id):
        ok, det, ref, rec = gate_record_read(root, gid)
        recs[gid] = (rec or {}).get("attempt_id") or ""
    tx, fresh = _begin(root, ledger, "close", gate_id, key_inputs or {"gate": gate_id, **recs}, expect)
    if tx["done"]:
        return dict(tx, idempotent=True)

    def chk():
        rec = CL.close_check(root, gate_id)
        if rec["result"] != PASS:
            raise Stop(f"close {gate_id} refused: {[c['check'] for c in rec['checks'] if c['result'] != PASS]}")
        return {"result": rec["result"], "record": CL.record_close(root, rec)}
    c = _step(root, tx, "close", chk)
    return _finish(root, ledger, tx, f"stage close recorded (runner): {gate_id}", {"close": c})


def resume(root, ledger=None):
    """Complete every unfinished transaction from its journal (each step is idempotent). Returns [(op, id, outcome)]."""
    d = os.path.join(root, TX_DIR)
    out = []
    for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        tx, err = load_json_strict(os.path.join(d, n))
        if err or not isinstance(tx, dict) or tx.get("done"):
            continue
        a = tx.get("resume_args") or {}
        try:
            if tx["op"] == "prepare":
                prepare(root, tx["packet"], base64.b64decode(a["body_b64"]), tx["expect_ledger"], a.get("supersedes"), a.get("reason"), ledger)
            elif tx["op"] == "send-record":
                send_record(root, tx["packet"], a.get("ack", ""), tx["expect_ledger"], a.get("ai", "grok"), a.get("ops_role"), ledger)
            elif tx["op"] == "intake":
                intake(root, tx["packet"], base64.b64decode(a["reply_b64"]), tx["expect_ledger"], ledger, a.get("phase"))
            elif tx["op"] == "close":
                close(root, tx["packet"], tx["expect_ledger"], ledger, key_inputs=tx["inputs"])
            out.append((tx["op"], tx["packet"], "completed"))
        except Stop as e:
            out.append((tx["op"], tx["packet"], f"STOP: {e}"))
    return out


def request(root, op, pid=None, ledger=None):
    ledger = ledger_path(root, ledger)
    return {"op": op, "packet": pid, "ledger": ledger, "ledger_prefix": ledger_prefix(ledger), "parent_lines": parent_lines(ledger),
            "generated_at": now_local(),
            "note": "pass --expect-ledger LINES:SHA256 from ledger_prefix; any line added after this request stops the runner"}


def _parse_expect(v):
    if not text(v) or ":" not in v:
        return None
    n, h = v.split(":", 1)
    return {"lines": int(n), "sha256": h.strip().lower()} if n.strip().isdigit() else None


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) < 2 or a[0] not in ("request", "prepare", "send-record", "intake", "close", "resume") or not os.path.isdir(a[1]):
        print(__doc__)
        return 2
    op, root = a[0], a[1]

    def opt(k, d=None):
        return a[a.index(k) + 1] if k in a and a.index(k) + 1 < len(a) else d
    exp = _parse_expect(opt("--expect-ledger"))
    led = opt("--ledger")
    try:
        if op == "request":
            res = request(root, opt("--op", "intake"), opt("--packet-id"), led)
        elif op == "prepare":
            with open(opt("--body"), "rb") as fh:
                body = fh.read()
            res = prepare(root, opt("--packet-id"), body, exp, opt("--supersedes"), opt("--reason"), led)
        elif op == "send-record":
            res = send_record(root, opt("--packet-id"), opt("--ack", ""), exp, opt("--ai", "grok"), opt("--ops-role"), led)
        elif op == "intake":
            with open(opt("--reply"), "rb") as fh:
                rb = fh.read()
            res = intake(root, opt("--packet-id"), rb, exp, led, opt("--phase"))
        elif op == "close":
            res = close(root, opt("--gate"), exp, led)
        else:
            res = {"resumed": resume(root, led)}
    except Stop as e:
        print(json.dumps({"result": "STOP", "error": str(e)}))
        return 1
    except (FileNotFoundError, TypeError) as e:
        print(json.dumps({"result": "USAGE", "error": f"{type(e).__name__}: {e}"}))
        return 2
    print(json.dumps({"result": "OK", **({k: res[k] for k in res if k != "inputs"} if isinstance(res, dict) else {"res": res})},
                     indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
