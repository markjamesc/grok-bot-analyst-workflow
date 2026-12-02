"""rc22 (owner ruling of 2026-12-01: REFUSE and FLAG): the outcome helper for the rc11-rc21 tests whose odd-form cases
moved from REFUSE to FLAG.

Each moved case is listed in gates/tests/data/rc22_moved_to_flag.json (kind sql | path | gate, the case, and the flag
it now gets). For a listed case the helper requires a FLAG and no refusal, and then reports it to the old test as
stopped (the flag text in place of the refusal message), so the old assertions and message checks still run. A case
that is not listed must behave exactly as before: an unlisted flag, or a refusal of a listed case, fails the test.
With RC22_RECORD=<file> set, unlisted flags are appended to that file instead (used once to build the list).

rc23 (owner ruling of 2026-12-01, 09:59 CT): gates/tests/data/rc23_moved.json adjusts the listing for the rc23 rule
changes: "refused_again" cases (rc22 flags that rc23 refuses as realistic mistakes) leave the listing and must be refused
as before rc22; "moved_to_flag" cases (rc23's new flags: explicit-text-cast, alias-order, rebound run path) join it.
rc23 (cosmetic, review recheck v22): a listed path case that is refused now fails, as a listed SQL case always did.
"""
from __future__ import annotations

import json
import os

from gates import check_contract as CC
from gates import path_literals as PL
from gates import sql_preflight as SP

_LIST = os.path.join(os.path.dirname(__file__), "data", "rc22_moved_to_flag.json")
_LIST24 = os.path.join(os.path.dirname(__file__), "data", "rc24_moved.json")
_LIST23 = os.path.join(os.path.dirname(__file__), "data", "rc23_moved.json")


def _load():
    if not os.path.isfile(_LIST):
        return set()
    with open(_LIST, encoding="utf-8") as fh:
        out = {(e["kind"], e["case"]) for e in json.load(fh)["moved"]}
    for overlay in (_LIST23, _LIST24):
        if os.path.isfile(overlay):
            with open(overlay, encoding="utf-8") as fh:
                d = json.load(fh)
            out -= {(e["kind"], e["case"]) for e in d.get("refused_again", [])}
            out |= {(e["kind"], e["case"]) for e in d.get("moved_to_flag", [])}
    return out


MOVED = _load()


def _trace(kind, case, flags):
    """with RC22_TRACE=<file>: log a listed (moved) case and the test that hit it (used by the rehearsal)"""
    path = os.environ.get("RC22_TRACE")
    if not path:
        return
    import inspect
    import unittest
    test = None
    for fr in inspect.stack():
        obj = fr.frame.f_locals.get("self")
        if isinstance(obj, unittest.TestCase):
            test = obj.id()
            break
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"test": test, "kind": kind, "flags": [f.split(":")[0] for f in flags]}) + "\n")


def _unlisted(kind, case, flags):
    rec = os.environ.get("RC22_RECORD")
    if rec:
        with open(rec, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"kind": kind, "case": case, "flags": flags}) + "\n")
        return
    raise AssertionError(f"rc22: {kind} case flagged but not listed in {os.path.basename(_LIST)}: {case!r}: {flags}")


def sql_run(q, tables, num=(), txt=()):
    """SP.run_on_fixture with the rc22 listing applied: (None, flag text) for a listed flagged case."""
    h, p, fl = SP.run_on_fixture_flags(q, tables, num, txt)
    listed = ("sql", q) in MOVED
    if h is None:
        if listed:
            raise AssertionError(f"rc22: listed as moved to FLAG but refused: {q!r}: {p}")
        return h, p
    if fl:
        if not listed:
            _unlisted("sql", q, fl)
            return h, p
        _trace("sql", q, fl)
        return None, "; ".join(fl)
    if listed:
        raise AssertionError(f"rc22: listed as moved to FLAG but passes unflagged: {q!r}")
    return h, p


def read_args(filename, text_):
    """PL.read_args with the rc22 listing applied: a listed flagged read is reported as kind "bad" (its message kept)."""
    r = PL.read_args(filename, text_)
    if r is None:
        return r
    key = ("path", f"{os.path.splitext(filename)[1].lower()}\n{text_}")
    fl = [x for x in r if x["kind"] == "flag"]
    bad = [x for x in r if x["kind"] == "bad"]
    if fl and key not in MOVED:
        _unlisted("path", key[1], [x["value"] for x in fl])
        return r
    if key in MOVED and bad:
        raise AssertionError(f"rc23: listed as moved to FLAG but refused: {text_!r}: {[x['value'] for x in bad]}")
    if key in MOVED and not fl:
        raise AssertionError(f"rc22: listed as moved to FLAG but not flagged: {text_!r}")
    if fl:
        _trace("path", key[1], ["FLAG " + x.get("code", "read-path") for x in fl])
    return [dict(x, kind="bad") if x["kind"] == "flag" else x for x in r]


def unseen_literal_paths(root, rel, helpers, code_files, seen, reads, run_tables=None, run_table_names=None):
    """CC.unseen_literal_paths with the rc22 listing applied: a listed flag is reported as a problem."""
    fl = []
    out = CC.unseen_literal_paths(root, rel, helpers, code_files, seen, reads, run_tables, run_table_names, flags=fl)
    return out + _gate_flags(fl)


def producer_problem(root, x, tables, helper_roots=None):
    """CC._producer_problem with the rc22 listing applied: a listed flag is reported as the problem."""
    fl = []
    prob, p = CC._producer_problem(root, x, tables, helper_roots, fl)
    if prob is None:
        g = _gate_flags(fl)
        if g:
            return g[0], p
    return prob, p


def _gate_flags(fl):
    out = []
    for f in fl:
        case = _norm_gate(f)
        if ("gate", case) in MOVED:
            _trace("gate", case, [f])
            out.append(f)
        else:
            _unlisted("gate", case, [f])
    return out


def _norm_gate(f):
    """a gate flag without the temporary directory part, so the listing is stable"""
    import re
    return re.sub(r"/tmp/[^\s/]+/", "<tmp>/", f)
