"""rc2 review findings B2 and B3: a technical lock needs every applicable predicate (attempts, closes, a present owner
approval), and its validator recomputes what it records instead of trusting the files, tool or actor strings.

The forged-bundle tests write a COMPLETE hand-made bundle: receipt and history copy with the same bytes, a runner ledger
line naming its hash, every bound file re-hashed to the current bytes, and forged readiness / lock-precheck / gate records
where needed. rc1 (deedf82) accepted these bundles; rc2 must not. Each test FAILs on rc1 and PASSes on rc2.
Synthetic projects only (fixture_project); no case data."""
from __future__ import annotations

import json
import os
import shutil
import unittest

from gates import handoff as H
from gates import techlock as TL
from gates.common import sha256_file
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, build_through_g4d, tmpdir

R3 = TL.RECEIPT["3"]


def bad(root, stage):
    return [n for n, ok, _ in TL.validate(root, stage) if not ok]


def expect(root):
    return H.ledger_prefix(H.ledger_path(root))


def writable(root, rel):
    full = os.path.join(root, rel)
    if os.path.exists(full):
        os.chmod(full, 0o644)
    return full


def rehash(root, ref):
    if isinstance(ref, dict) and isinstance(ref.get("path"), str) and os.path.isfile(os.path.join(root, ref["path"])):
        ref["sha256"] = sha256_file(os.path.join(root, ref["path"]))
    return ref


def forge(root, stage, mutate):
    """A complete hand-written bundle: mutate(rec) edits the receipt (and may write files); every ref is re-hashed to the
    current bytes; receipt and history copy hold the same bytes; a gate_runner ledger line from gates.techlock names it."""
    rel = TL.RECEIPT[stage]
    with open(os.path.join(root, rel), encoding="utf-8") as fh:
        rec = json.load(fh)
    mutate(rec)
    for k in ("subjects", "reviews", "attempts", "attempt_records", "close"):
        for r in rec.get(k) or []:
            rehash(root, r)
    for k in ("readiness", "pin", "lockprecheck", "stage3_lock"):
        if isinstance(rec.get(k), dict):
            rehash(root, rec[k])
    rec["history"] = {"path": f"{TL.DIR}/history/stage{stage}_forged.json"}
    data = (json.dumps(rec, indent=2) + "\n").encode("utf-8")
    for p in (rel, rec["history"]["path"]):
        full = writable(root, p)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as fh:
            fh.write(data)
    H.append_ledger(H.ledger_path(root), {"event": f"Stage {stage} technical lock", "actor": TL.ACTOR, "tool": TL.TOOL,
                                          "stage": stage, "receipt": rel, "receipt_sha256": sha256_file(os.path.join(root, rel))})
    return rec


def forged_json(root, rel, obj):
    full = writable(root, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2)
    return {"path": rel, "sha256": sha256_file(full)}


class LockPredicates(unittest.TestCase):
    """B2: lock refuses unless every applicable predicate holds."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("rc2b2-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def relock3(self, prepare):
        r = self.c.copy()
        TL.supersede(r, "3", "rc2 test")
        prepare(r)
        return r

    def test_positive_relock_binds_attempts_and_passing_closes(self):
        r = self.relock3(lambda r: None)
        rec = TL.lock(r, "3", expect=expect(r))
        self.assertEqual(sorted(os.path.basename(c["path"]).split("-")[0] for c in rec["close"]), ["G3K", "G3S"])
        for c in rec["close"]:
            with open(os.path.join(r, c["path"])) as fh:
                self.assertEqual(json.load(fh)["result"], "PASS")
        self.assertEqual(bad(r, "3"), [])

    def test_lock_refused_when_close_fails_no_g0(self):
        r = self.relock3(lambda r: os.remove(writable(r, "artifacts/gates/G0.json")))
        with self.assertRaises(TL.Refused):
            TL.lock(r, "3", expect=expect(r))

    def test_lock_refused_when_attempt_record_missing(self):
        def drop(r):
            with open(os.path.join(r, "artifacts/gates/G3S.json")) as fh:
                aid = json.load(fh)["attempt_id"]
            os.remove(writable(r, f"artifacts/gates/attempts/{aid}.json"))
        r = self.relock3(drop)
        with self.assertRaises(TL.Refused):
            TL.lock(r, "3", expect=expect(r))

    def test_lock_refused_when_present_owner_approval_is_malformed(self):
        r = self.relock3(lambda r: F.wj(r, "artifacts/stage3_owner_approval.json", {"approval_text": "ok"}))
        with self.assertRaises(TL.Refused):
            TL.lock(r, "3", expect=expect(r))


class ForgedBundles(unittest.TestCase):
    """B2/B3: a complete forged bundle is not a valid lock; the validator recomputes."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("rc2b3-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_base_lock_valid(self):
        self.assertEqual(bad(self.c.copy(), "3"), [])

    def test_forged_bundle_with_no_close_records(self):
        r = self.c.copy()
        forge(r, "3", lambda rec: rec.update(close=[]))
        self.assertIn("Stage 3 technical lock: every check passed before the lock", bad(r, "3"))

    def test_forged_bundle_binding_a_failed_close(self):
        r = self.c.copy()
        ref = forged_json(r, "artifacts/gates/close/G3S-forged.json",
                          {"close": "G3S", "result": "FAIL", "checks": [{"check": "G0 PASS and current", "result": "FAIL"}],
                           "checked_at_utc": "2026-01-01T00:00:00Z"})
        forge(r, "3", lambda rec: rec.update(close=[ref]))
        self.assertIn("Stage 3 technical lock: every check passed before the lock", bad(r, "3"))

    def test_forged_bundle_with_forged_gate_record_without_attempt(self):
        r = self.c.copy()
        with open(os.path.join(r, "artifacts/gates/G3S.json")) as fh:
            g = json.load(fh)
        g["attempt_id"] = "G3S-forged-0001"
        forged_json(r, "artifacts/gates/G3S.json", g)
        forge(r, "3", lambda rec: None)
        self.assertIn("Stage 3 technical lock: every check passed before the lock", bad(r, "3"))

    def test_forged_readiness_record_hiding_a_failed_check(self):
        r = self.c.copy()

        def m(rec):
            p = rec["readiness"]["path"]
            with open(os.path.join(r, p)) as fh:
                rd = json.load(fh)
            rd["checks"][0]["result"] = "FAIL"          # result and counts still claim PASS
            rec["readiness"].update(forged_json(r, "artifacts/techlock/stage3_readiness_forged.json", rd))
        forge(r, "3", m)
        self.assertIn("Stage 3 technical lock: every check passed before the lock", bad(r, "3"))

    def test_forged_bundle_over_a_project_that_fails_readiness(self):
        """The project is broken after the lock (malformed check contract); the forger re-binds every file and forges a
        lock-precheck record claiming PASS on the current files. Only recomputing readiness catches it."""
        r = self.c.copy()
        c = F.rj(r, "artifacts/stage3/check_contract.json")
        c["checks"][0].pop("producer")
        forged_json(r, "artifacts/stage3/check_contract.json", c)

        def m(rec):
            lp = rec["lockprecheck"]["path"]
            with open(os.path.join(r, lp)) as fh:
                lrec = json.load(fh)
            for i in lrec.get("inputs") or []:
                rehash(r, i)
            rec["lockprecheck"].update(forged_json(r, "artifacts/stage3/lockprecheck_forged.json", lrec))
        forge(r, "3", m)
        self.assertIn("Stage 3 technical lock: every check passed before the lock", bad(r, "3"))


if __name__ == "__main__":
    unittest.main()
