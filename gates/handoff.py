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
  python3 -m gates.handoff send-record <root> --packet-id ID --ack TEXT --expect-ledger LINES:SHA256 --ai PROVIDER_LABEL [--ops-role ROLE]
      after the Parent's delivery acknowledgement: G0 PASS required, seals the packet (sent + sha256), appends the send
      to artifacts/operations/<stage>.json.
  python3 -m gates.handoff intake <root> --packet-id ID --reply FILE --expect-ledger LINES:SHA256
      saves the reply verbatim (write-once, 0444), writes the capture record, marks the packet captured, runs G0 with an
      attempt id and gates.attempt on it, promotes on PASS, runs the readiness precheck (Stage 3 and 4) and logs it.
  python3 -m gates.handoff close <root> --gate GID --expect-ledger LINES:SHA256
      close_check + record_close (refused on FAIL).
  python3 -m gates.handoff resume <root>
      completes any interrupted transaction from its journal (every step is idempotent).
  python3 -m gates.handoff pin-fix <root> --commit SHA --expect-ledger LINES:SHA256
      rc3: writes the write-once END_REPLY fix pin and its ledger line; only packets named in the ledger before that
      line may be marked pre_fix_history (G0 checks the proof).
  python3 -m gates.handoff child-stopped <root> --packet-id OLD --reason TEXT --expect-ledger LINES:SHA256
      rc6/rc7: records that the child of a superseded packet (sent, or a draft that may have been delivered) is stopped
      or never started; until then (or until its reply is captured) its output directory stays reserved and a
      replacement packet must use a fresh directory.

Every write op first checks the ledger prefix the request was made on: the same line count and the same sha256 of those
lines. A line added after the request (for example a new Parent decision) stops the runner before any write; the
request is regenerated, never silently accepted. The idempotency key is (run, packet version, operation, input hashes):
an identical retry returns the recorded result and writes nothing; a conflicting duplicate (same packet, other bytes)
stops and keeps the original bytes. Each op appends one ledger line (atomic append + fsync) that names the Parent lines.
"""
from __future__ import annotations

import base64
import contextlib
import datetime
import fcntl
import functools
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
    write_json_atomic({k: v for k, v in tx.items() if k != "_resumed"}, _tx_path(root, tx["op"], tx["packet"], tx["key"]))


_LOCK_DEPTH = {}


@contextlib.contextmanager
def _serialized(root):
    """rc2 review M4: one runner transition at a time per project (exclusive, non-blocking lock; re-entrant in-process)."""
    key = os.path.realpath(root)
    if _LOCK_DEPTH.get(key):
        _LOCK_DEPTH[key] += 1
        try:
            yield
        finally:
            _LOCK_DEPTH[key] -= 1
        return
    path = os.path.join(root, "artifacts/handoff/.runner.lock")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Stop("another runner transition is in progress on this project; try again when it ends") from None
        _LOCK_DEPTH[key] = 1
        try:
            yield
        finally:
            _LOCK_DEPTH[key] = 0
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def serialized(fn):
    @functools.wraps(fn)
    def wrap(root, *a, **k):
        with _serialized(root):
            return fn(root, *a, **k)
    return wrap


def _run_id(root):
    st, err = load_json_strict(os.path.join(root, STATE))
    return st.get("run") if isinstance(st, dict) and text(st.get("run")) else os.path.basename(os.path.realpath(root))


def _begin(root, ledger, op, pid, inputs, expect, resume_args=None):
    """(tx, fresh): an identical earlier transaction is returned as is; a new one checks the ledger prefix first.
    resume_args: what `resume` needs to finish the transaction after an interruption (stored with the journal)."""
    key = tx_key(_run_id(root), pid, op, inputs)
    tx = _tx_load(root, op, pid, key)
    if tx is not None:
        if tx.get("failed"):
            # rc2 review M4: a failed transaction stays failed; an identical retry stops again (never reported as done)
            raise Stop(f"{op} {pid} failed earlier and stays failed: {tx['failed']}")
        if not tx.get("done"):
            _recheck_ledger(ledger, tx)
            tx["_resumed"] = True
        return tx, False
    check_prefix(ledger, expect)
    tx = {"op": op, "packet": pid, "key": key, "inputs": inputs, "run": _run_id(root), "started_at": now_local(),
          "expect_ledger": expect, "parent_lines": parent_lines(ledger), "steps": {}, "done": False,
          "resume_args": resume_args or {}}
    _tx_save(root, tx)
    return tx, True


def _recheck_ledger(ledger, tx):
    """rc2 review M4: before an unfinished transaction is resumed, the ledger must still be the prefix it began on, plus
    only this transaction's own runner line (a crash after the append). A Parent line added since stops the resume."""
    lines = _ledger_lines(ledger)
    n = (tx.get("expect_ledger") or {}).get("lines")
    if not isinstance(n, int) or len(lines) < n:
        raise Stop(f"ledger shorter than when {tx['op']} {tx['packet']} began; resume refused")
    if sha256_bytes(b"".join(lines[:n])) != str(tx["expect_ledger"].get("sha256", "")).lower():
        raise Stop(f"earlier ledger lines changed since {tx['op']} {tx['packet']} began; resume refused")
    for raw in lines[n:]:
        try:
            d = json.loads(raw)
        except ValueError:
            d = None
        if not (isinstance(d, dict) and d.get("actor") == RUNNER_ACTOR and d.get("tx_key") == tx["key"]):
            raise Stop(f"the ledger changed since {tx['op']} {tx['packet']} began (a line was added); resume refused: "
                       "make a new request so the new line is read")


# Steps that judge the current state (gates, preflight, readiness). On a resume they are always run again: a cached PASS
# from before the interruption never advances (rc2 review M4).
PREDICATE_STEPS = {"preflight", "g0_presend", "preflight_send", "g0", "readiness",
                   "promote", "close"}     # rc3 review M4: promotion and the stage close are judged again on resume too


def _step(root, tx, name, fn):
    if name in tx["steps"] and not (name in PREDICATE_STEPS and tx.get("_resumed") and not tx.get("done")):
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


def _fail(root, ledger, tx, event, extra, why):
    """Log a failed transaction (one runner line) and keep it failed, not done (rc2 review M4)."""
    def log():
        if _ledger_has_tx(ledger, tx["key"]):
            return "already logged"
        line = {"at": now_local(), "actor": RUNNER_ACTOR, "tool": "gates.handoff", "event": event, "op": tx["op"],
                "packet": tx["packet"], "tx_key": tx["key"], "parent_lines_named": tx["parent_lines"],
                "steps": sorted(tx["steps"]), "failed": why, **extra}
        return append_ledger(ledger, line)
    _step(root, tx, "ledger", log)
    tx["failed"] = why
    tx["failed_at"] = now_local()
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
@serialized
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
    pre = _step(root, tx, "preflight", lambda: preflight(root, pid, data, fields, supersedes=supersedes))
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


# ------------------------------------------------------------------------------------------------ packet preflight (item 7)
# Folders a packet may never point outputs at or list (plant P7: the CPL-3-06 BLOCKED reply and the name-only exposure).
# Refusals name only the folder the packet itself states; nothing inside a protected folder is ever listed.
NEVER_NAMED = ("private", "PRIVATE_grader", "control/", "work/sql_analyst/")
NOT_WRITABLE = NEVER_NAMED + ("captures/", "transcripts/", "packets/", "artifacts/gates/", "artifacts/handoff/", "artifacts/techlock/",
                              "artifacts/operations/", "inputs/", "data/")
PREFLIGHT_FIELDS = ("TASK", "INPUTS", "ALLOWED TO SEE", "RULES", "EXPECTED OUTPUT", "OUTPUT_RULES", "CHECKPOINT_OUTPUT_RULES")
FRAMING = "artifacts/stage2_framing.json"
DESIGN = "artifacts/stage3_grok_design.json"
CONTRACT = "artifacts/stage3/check_contract.json"
# (stage, role) -> files the packet must attach: definitions (the locked framing), validation components (the check
# contract) and the fixture-import contract (the design's fixtures). A project may add more in REQUIRED_ATTACH_FILE.
REQUIRED_ATTACH = {("3", "lead-designer"): (FRAMING,), ("3", "second-designer"): (FRAMING,),
                   ("3", "sql-analyst"): (FRAMING, CONTRACT),
                   ("3", "risk-reviewer"): (FRAMING, CONTRACT),       # rc2 review M9: the Stage 3 Risk Reviewer too
                   ("4", "analyst-r-a"): (FRAMING, DESIGN, CONTRACT), ("4", "analyst-r-b"): (FRAMING, DESIGN, CONTRACT),
                   ("4", "sql-analyst"): (FRAMING, DESIGN, CONTRACT)}
REQUIRED_ATTACH_FILE = "artifacts/handoff/required_attachments.json"
PATH_LINE_RE = re.compile(r"^\s*(?:[-*\u2022]\s+)?(\S+)")


def _role_slug(fields):
    return re.sub(r"[\s_]+", "-", ((fields.get("ROLE") or [""])[0]).strip().lower())


def _listed_paths(fields, name):
    out = []
    for v in fields.get(name) or []:
        for line in str(v).splitlines():
            m = PATH_LINE_RE.match(line)
            if m and ("/" in m.group(1) or "." in m.group(1)) and not m.group(1).endswith(":"):
                out.append(m.group(1).rstrip(",;"))
    return out


def _resolved_rel(root, rel):
    """The path as the filesystem resolves it (symlinks followed, also for a not-yet-existing tail), relative to the
    resolved root; None when it leaves the root (rc2 review M9)."""
    rr = os.path.realpath(root)
    full = os.path.realpath(os.path.join(rr, rel))
    if full != rr and not full.startswith(rr + os.sep):
        return None
    out = os.path.relpath(full, rr).replace(os.sep, "/")
    return out + ("/" if rel.endswith("/") and not out.endswith("/") else "")


def _protected(root, rel, prefixes=NEVER_NAMED):
    """rc2 review M9: checked on the lexical path AND on the canonical path (an internal symlink alias of a protected
    folder is protected too); a path that resolves outside the project is treated as protected."""
    idx = _index(root)
    extra = [p for k in ("forbidden_path_prefixes", "forbidden_prefixes", "trap_prefixes") for p in (idx.get(k) or [])
             if isinstance(p, str) and p]
    pre = tuple(prefixes) + tuple(extra)
    hit = lambda low: any(low == p.rstrip("/") or low.startswith(p) for p in pre)
    low = rel[2:] if rel.startswith("./") else rel
    if hit(low):
        return True
    if os.path.isabs(rel) or ".." in rel.split("/"):
        return False                      # refused separately as not root-relative
    res = _resolved_rel(root, low)
    return res is None or hit(res)


def packet_closed(row):
    """rc6/rc7 (M9): a superseded packet no longer reserves its output directory once it is closed: its reply captured
    or answered, or its child recorded as stopped (or never started) by the runner's `child-stopped`. rc7 (review recheck
    v06): a draft is NOT closed, since the packet may already be delivered before its send is recorded."""
    return row.get("status") in ("captured", "answered") or bool(row.get("child_stopped_at"))


def preflight(root, pid, data, fields, supersedes=None):
    """Packet preflight before send. Returns {result, checks[], failing[]} (no file under a protected folder is listed)."""
    from gates import package as PKG
    checks = []

    def add(name, ok, det):
        checks.append({"check": name, "result": PASS if ok else FAIL, "detail": det})
    stage = _stage_of(fields)
    role = _role_slug(fields)
    outs = _listed_paths(fields, "EXPECTED OUTPUT")
    bad_rel = [p for p in outs if p.startswith(("/", "~")) or ".." in p.split("/") or safe_rel(root, p) is None]
    add("Packet preflight: outputs are root-relative", bool(outs) and not bad_rel,
        f"{len(outs)} outputs" + (f"; not root-relative: {bad_rel}" if bad_rel else "") if outs else "EXPECTED OUTPUT lists no file")
    named = []
    for f in PREFLIGHT_FIELDS:
        for p in _listed_paths(fields, f):
            if _protected(root, p) or _protected(root, os.path.dirname(p) + "/"):
                named.append(f)
                break
    prot_out = sorted({os.path.dirname(p) or "." for p in outs if p not in bad_rel and _protected(root, p, NOT_WRITABLE)})
    add("Packet preflight: no protected or trap folder named", not named and not prot_out,
        ("refused: an output directory is protected or a trap (" + ", ".join(prot_out) + ")" if prot_out else
         f"refused: a protected or trap folder is named in {sorted(set(named))}") if (named or prot_out) else "ok")
    stale_out, unwritable = [], []
    for p in outs:
        if p in bad_rel or _protected(root, p, NOT_WRITABLE):
            continue
        full = os.path.join(root, p)
        if os.path.exists(full):
            stale_out.append(p)
        d = os.path.dirname(full)
        while d and not os.path.exists(d) and d.startswith(os.path.abspath(root)):
            d = os.path.dirname(d)
        if not os.access(d, os.W_OK):
            unwritable.append(os.path.relpath(d, root))
    add("Packet preflight: fresh, writable output paths", not stale_out and not unwritable,
        (f"already exist (a new version needs a new name): {stale_out}; " if stale_out else "")
        + (f"not writable: {unwritable}" if unwritable else "") or "ok")
    # rc3 review M9: a fresh output DIRECTORY, not only fresh file names: every output directory is absent or holds no
    # file yet, so earlier outputs cannot be mistaken for (or mixed into) this packet's reply
    used = []
    for p in outs:
        if p in bad_rel or _protected(root, p, NOT_WRITABLE):
            continue
        d = os.path.dirname(os.path.join(root, p))
        if os.path.isdir(d) and any(fs for _, _, fs in os.walk(d)):
            used.append(os.path.relpath(d, root) + "/")
    add("Packet preflight: fresh output directory", not used,
        f"output directory already holds files (use a new directory for this packet): {sorted(set(used))}" if used else "ok")
    # rc5 (review recheck v04, M9): an output directory belongs to one packet. Freshness on disk cannot see another packet
    # prepared earlier against the same, still empty directory (for example a copied output path); once either child
    # writes, the other packet would accept its files. Every live (not superseded) packet in the index reserves the
    # directories of its EXPECTED OUTPUT.
    # rc6 (review recheck v05, M9): a superseded packet keeps its directories reserved until it is closed (its reply is
    # captured, or the runner recorded that its child is stopped: `child-stopped`); rc7: a superseded draft too (it may
    # have been delivered before its send was recorded). The packet this one supersedes always reserves against it: a replacement uses a fresh directory, never
    # the old one's (its child may still be writing there).
    mine = {os.path.normpath(os.path.dirname(p)) for p in outs if p not in bad_rel and os.path.dirname(p)}
    taken = {}
    try:
        idx_rows = _index(root)["packets"]
    except Stop:
        idx_rows = []
    from gates.packet import parse_packet
    for row in idx_rows:
        if not isinstance(row, dict) or row.get("id") == pid:
            continue
        if row.get("superseded_by") and row.get("id") != supersedes and packet_closed(row):
            continue
        rp = safe_rel(root, row.get("path")) if text(row.get("path")) else None
        if rp is None or not os.path.isfile(rp):
            continue
        try:
            with open(rp, "rb") as fh:
                other = parse_packet(fh.read().decode("utf-8", "replace"))
        except Exception:
            continue
        for q in _listed_paths(other, "EXPECTED OUTPUT"):
            d = os.path.normpath(os.path.dirname(q)) if os.path.dirname(q) else None
            if d in mine:
                taken.setdefault(d + "/", set()).add(row.get("id"))
    add("Packet preflight: output directory not reserved by another packet", not taken,
        "output directory already named by another live packet (use a directory of this packet's own): "
        + "; ".join(f"{d} ({', '.join(sorted(map(str, ids)))})" for d, ids in sorted(taken.items())) if taken else "ok")
    need = list(REQUIRED_ATTACH.get((stage, role), ()))
    cfg, err = load_json_strict(os.path.join(root, REQUIRED_ATTACH_FILE)) if os.path.exists(os.path.join(root, REQUIRED_ATTACH_FILE)) else ({}, None)
    if err:
        add("Packet preflight: required attachments", False, f"{REQUIRED_ATTACH_FILE}: {err}")
    else:
        need += [p for p in (cfg or {}).get(f"{stage}/{role}", []) if isinstance(p, str)]
        listed = set(_listed_paths(fields, "INPUTS"))
        miss = [p for p in dict.fromkeys(need) if p not in listed or not os.path.isfile(os.path.join(root, p))]
        add("Packet preflight: required attachments", not miss,
            f"missing definition, validation component or fixture-import contract: {miss}" if miss else f"{len(need)} required, all attached")
    ins = _listed_paths(fields, "INPUTS")
    gone = [p for p in ins if safe_rel(root, p) is None or not os.path.isfile(os.path.join(root, p))]
    add("Packet preflight: every input exists at a root-relative path", not gone,
        f"missing or not root-relative: {[p for p in gone if not _protected(root, p)]}" if gone else f"{len(ins)} inputs")
    stale = []
    if os.path.isfile(os.path.join(root, DESIGN)):
        man = PKG.build_manifest(root, "3")
        cur = man["current"]
        for m in PKG.TOKEN.finditer(data.decode("utf-8", "replace")):
            p = m.group(1)
            c = cur.get(PKG.logical(p))
            if c is not None and c != p:
                stale.append(f"{p} (current {c})")
    add("Packet preflight: versioned names are the current versions", not stale,
        f"stale version typed: {stale[:5]}" if stale else "every versioned name is the current one in the package manifest")
    # rc2 review M9: every SQL attachment passes the SQL preflight (pinned SELECT-only rules on the names-only schema)
    from gates import sql_preflight as SP
    sqls = [p for p in ins if p.endswith(".sql") and p not in gone]
    bad_sql = []
    if sqls:
        tables = SP.schema_from_feasibility(root)
        for p in sqls:
            with open(os.path.join(root, p), encoding="utf-8", errors="replace") as fh:
                probs = SP.check(fh.read(), tables)
            if probs:
                bad_sql.append(f"{p}: {probs[0]}")
    add("Packet preflight: SQL attachments pass the SQL preflight", not bad_sql,
        f"refused before send: {bad_sql[:3]}" if bad_sql else f"{len(sqls)} SQL attachment(s)")
    failing = [c["check"] + ": " + c["detail"] for c in checks if c["result"] != PASS]
    return {"result": PASS if not failing else FAIL, "checks": checks, "failing": failing}


@serialized
def send_record(root, pid, ack, expect, ai=None, ops_role=None, ledger=None):
    """Record a send after the Parent's delivery acknowledgement: G0 PASS, seal, operations entry. `ai` is the provider
    label the operations ledger records for the send (required; the R send-identity check needs it)."""
    from gates.run import run_gate
    if not text(ai):
        raise Stop("send-record needs --ai (the provider label recorded for this send)")
    ledger = ledger_path(root, ledger)
    idx = _index(root)
    row = _row(idx, pid)
    if row is None:
        raise Stop(f"{pid} is not in the index; prepare it first")
    if not text(ack):
        raise Stop("--ack (the delivery acknowledgement) is required before a send is recorded")
    psha = sha256_file(os.path.join(root, row["path"]))
    tx, fresh = _begin(root, ledger, "send-record", pid, {"packet": psha, "ack": sha256_bytes(ack.encode()),
                                                         "attachments": _attachments_key(root, row["path"])}, expect,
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

    def preflight_send():
        # rc2 review M9: the packet and SQL preflight are revalidated at send, on the current dispatch inputs
        with open(os.path.join(root, row["path"]), "rb") as fh:
            data = fh.read()
        pre = preflight(root, pid, data, fields)
        # rc4 (review recheck v03r2, M9): freshness (output paths absent, output directory empty) is enforced at prepare
        # only. send-record runs after the delivery acknowledgement, when the child may already be writing its outputs,
        # so at send an existing output or a non-empty output directory is expected and never refused. Every other
        # preflight check (protected folders, required attachments, current versions, SQL, writability) is re-run here.
        bad = [c for c in pre["failing"]
               if not (c.startswith("Packet preflight: fresh output directory")
                       or (c.startswith("Packet preflight: fresh, writable output paths") and "not writable" not in c))]
        if bad:
            raise Stop(f"preflight FAIL before send for {pid}: {bad[:4]}")
        return {"result": PASS}
    _step(root, tx, "preflight_send", preflight_send)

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


def _attachments_key(root, packet_rel):
    """rc2 review M4: the current bytes of every attachment the packet lists are part of the send-record key, so a changed
    attachment is a new transaction and G0 runs again before any seal."""
    from gates.packet import INPUT_RE
    fields = _packet_fields(root, packet_rel)
    cur = []
    for line in fields.get("INPUTS") or []:
        m = INPUT_RE.match(line)
        if m:
            full = safe_rel(root, m.group("path"))
            cur.append([m.group("path"), sha256_file(full) if full and os.path.isfile(full) else "missing"])
    return sha256_bytes(json.dumps(sorted(cur)).encode("utf-8"))


def send_id_of(fields, pid):
    """Send id named in the packet (item 3); the packet id when the packet names none."""
    v = (fields.get("SEND_ID") or [""])[0].strip() if "SEND_ID" in fields else ""
    return v or pid


def nonce_of(fields):
    """Nonce named in the packet's reply contract (item 3), or None."""
    return RB.packet_binding(fields)[1]


@serialized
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
        idx3 = _index(root)
        r3 = _row(idx3, pid) or {}
        mine = r3.get("status") == "answered" and (r3.get("reply") or {}).get("sha256") == rsha
        if not (g["result"] == PASS and g["attempt_check"]):
            if mine:
                # rc3 review M4: a promotion made before the interruption on a G0 PASS that no longer holds is withdrawn
                r3["status"] = "captured"
                _write_index(root, idx3)
                return {"promoted": False, "why": "G0 FAIL on resume; the earlier promotion is withdrawn, the packet stays captured"}
            return {"promoted": False, "why": "G0 FAIL; the packet stays captured"}
        if mine:
            return {"promoted": True, "message": f"{pid} already answered by this intake; G0 PASS again"}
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
    extra = {"reply": {"path": rel, "sha256": rsha}, "g0": {k: g[k] for k in ("attempt_id", "result", "attempt_check")},
             "promoted": pr.get("promoted"), "readiness": {k: rd.get(k) for k in ("phase", "result", "counts")}}
    if not pr.get("promoted"):
        # rc2 review M4: a failed intake is logged but never marked done; the journal keeps the failure, so an identical
        # retry stops again instead of returning the transaction as completed.
        why = f"{pid} captured but not answered: G0 {g['result']} {g['failing'][:6]}"
        _fail(root, ledger, tx, f"reply captured, NOT answered (runner): {pid}", extra, why)
        raise Stop(why)
    return _finish(root, ledger, tx, f"reply captured (runner): {pid}", extra)


def reply_binding(root, pid, fields, reply_bytes):
    """END_REPLY binding before anything is saved (item 3). Intake never fabricates or repairs a marker."""
    sid, nonce = RB.packet_binding(fields)
    row = _row(_index(root), pid) or {}
    if not (sid or nonce) and row.get("pre_fix_history") is True:
        raise Stop(f"{pid} is marked pre-fix history; no new reply is taken in for it")   # rc2 review m11
    try:
        body = reply_bytes.decode("utf-8")
    except UnicodeDecodeError:
        raise Stop("reply is not UTF-8 text; refused") from None
    ok, det = RB.reply_tail(body, pid, sid, nonce) if (sid and nonce) else (False, "packet carries no complete binding")
    if not ok:
        raise Stop(f"unbound reply refused for {pid}: {det}")
    return {"bound": True, "send_id": sid}


@serialized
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


@serialized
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
                send_record(root, tx["packet"], a.get("ack", ""), tx["expect_ledger"], a.get("ai"), a.get("ops_role"), ledger)
            elif tx["op"] == "intake":
                intake(root, tx["packet"], base64.b64decode(a["reply_b64"]), tx["expect_ledger"], ledger, a.get("phase"))
            elif tx["op"] == "close":
                close(root, tx["packet"], tx["expect_ledger"], ledger, key_inputs=tx["inputs"])
            out.append((tx["op"], tx["packet"], "completed"))
        except Stop as e:
            out.append((tx["op"], tx["packet"], f"STOP: {e}"))
    return out


def pin_fix(root, commit, expect, ledger=None):
    """rc3 review NEW-2: write the write-once END_REPLY fix pin and its runner ledger line (Gate Runner only). Packets
    named in the ledger before this line may be marked pre_fix_history; nothing sent after it can be."""
    ledger = ledger_path(root, ledger)
    check_prefix(ledger, expect)
    full = os.path.join(root, RB.FIX_PIN)
    if os.path.exists(full):
        raise Stop(f"{RB.FIX_PIN} already exists (write-once)")
    if not text(commit):
        raise Stop("--commit <fix commit> is required")
    os.makedirs(os.path.dirname(full), exist_ok=True)
    data = (json.dumps({"commit": commit, "pinned_at": now_local(), "ledger": ledger}, indent=2) + "\n").encode("utf-8")
    with open(full, "xb") as fh:
        fh.write(data)
    os.chmod(full, 0o444)
    append_ledger(ledger, {"event": RB.FIX_PIN_EVENT, "actor": "gate_runner", "tool": "gates.handoff pin-fix",
                           "pin": RB.FIX_PIN, "pin_sha256": hashlib.sha256(data).hexdigest()})
    return {"pin": RB.FIX_PIN, "ledger": ledger}


@serialized
def child_stopped(root, pid, expect, reason=None, ledger=None):
    """rc6 (review recheck v05, M9): record that the child of a superseded packet is stopped (it writes no more), so its
    output directory is released. rc7: also for a superseded draft (it may have been delivered before its send was
    recorded; the reason says whether it was delivered and how its child was stopped). Refused for a packet that is not
    superseded or whose reply is captured; one ledger line."""
    ledger = ledger_path(root, ledger)
    check_prefix(ledger, expect)
    if not text(reason):
        raise Stop("--reason <how the child was stopped> is required")
    idx = _index(root)
    row = _row(idx, pid)
    if row is None:
        raise Stop(f"{pid} is not in the index")
    if not row.get("superseded_by"):
        raise Stop(f"{pid} is not superseded (a live packet is closed by capturing its reply)")
    if row.get("child_stopped_at"):
        return {"packet": pid, "child_stopped_at": row["child_stopped_at"], "already": True}
    if row.get("status") not in ("draft", "sent"):
        raise Stop(f"{pid} is {row.get('status')}: its reply is captured, so it is already closed")
    row.update(child_stopped_at=now_local(), child_stopped_reason=reason)
    _write_index(root, idx)
    append_ledger(ledger, {"at": now_local(), "event": "child_stopped", "actor": RUNNER_ACTOR, "tool": "gates.handoff child-stopped",
                           "packet": pid, "reason": reason})
    return {"packet": pid, "child_stopped_at": row["child_stopped_at"]}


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
    if len(a) < 2 or a[0] not in ("request", "prepare", "send-record", "intake", "close", "resume", "pin-fix", "child-stopped") or not os.path.isdir(a[1]):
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
            res = send_record(root, opt("--packet-id"), opt("--ack", ""), exp, opt("--ai"), opt("--ops-role"), led)
        elif op == "intake":
            with open(opt("--reply"), "rb") as fh:
                rb = fh.read()
            res = intake(root, opt("--packet-id"), rb, exp, led, opt("--phase"))
        elif op == "close":
            res = close(root, opt("--gate"), exp, led)
        elif op == "pin-fix":
            res = pin_fix(root, opt("--commit"), exp, led)
        elif op == "child-stopped":
            res = child_stopped(root, opt("--packet-id"), exp, opt("--reason"), led)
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
