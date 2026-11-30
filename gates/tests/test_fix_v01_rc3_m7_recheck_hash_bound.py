"""rc3 review M7: a recheck record is bound by hash to the reviewer's produced-files entry.

The answered reply of the reviewer's packet must list the record as `- <path> sha256:<hex>`, and that hash must be the
record cited by the repair batch: a record replaced after the reply (even with the batch's cite updated to the new hash)
or a reply that states no hash no longer authenticates the recheck.
Synthetic projects only. Every test marked rc2-fail fails on rc2 (f5c2108) and passes on rc3."""
from __future__ import annotations

import shutil
import unittest

from gates import package as PKG
from gates import severity as SV
from gates.tests import fixture_project as F
from gates.tests.slim_bases import Copies, build_through_g4d, tmpdir

AUTH = "Recheck results are authenticated records bound to this batch's ruling"
IDX = "artifacts/packets/index.json"


@unittest.skipUnless(F.r_available(), "Rscript and the R repo (GATES_R_REPO) are needed to build an R-certified project")
class RecheckHashBound(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tmpdir("rc3m7-")
        cls.c = Copies(build_through_g4d(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def batch(self, r):
        sql = [p for p in (f["path"] for f in PKG.build_manifest(r)["files"]) if p.startswith("sql/g3s/")][0]
        need = [sql] + PKG.dependents(r, [sql])
        ruling = F.wt(r, "artifacts/stage3/repairs/ruling_b1.md", "Parent ruling for batch b1\n")
        rc = F.recheck_record(r, "b1", "risk_reviewer", ruling, need)
        rel = "artifacts/stage3/repairs/b1.json"
        F.wj(r, rel, {"batch": "b1", "ruling": ruling, "recheck": [rc],
                      "findings": [{"id": "S1", "kind": "stop_scope", "class": "substantive", "changed_files": [sql],
                                    "evidence": "stop rule limited to the snapshot", "reviewer": "risk_reviewer"}]})
        return rel, rc

    def auth(self, r, rel):
        hit = [c for c in SV.matrix_checks(r, rel) if c["check"] == AUTH]
        self.assertEqual(len(hit), 1)
        return hit[0]

    def test_hash_bound_record_passes(self):
        r = self.c.copy()
        rel, _ = self.batch(r)
        self.assertEqual(self.auth(r, rel)["result"], "PASS", self.auth(r, rel)["detail"])

    def test_record_replaced_after_the_reply_fails(self):                                   # rc2-fail
        r = self.c.copy()
        rel, rc = self.batch(r)
        rec = F.rj(r, rc["path"])
        rec["checked"] = rec["checked"][:1]            # a different record at the same path, still PASS, still this ruling
        F.wj(r, rc["path"], rec)
        b = F.rj(r, rel)
        b["recheck"] = [F.ref(r, rc["path"])]          # the batch's cite follows the replaced record
        F.wj(r, rel, b)
        c = self.auth(r, rel)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("not the cited record", c["detail"])

    def test_reply_without_a_hash_for_the_record_fails(self):                               # rc2-fail
        r = self.c.copy()
        rel, rc = self.batch(r)
        idx = F.rj(r, IDX)
        row = [p for p in idx["packets"] if p["id"].startswith("RC-b1")][0]
        with open(f"{r}/{row['reply']['path']}", encoding="utf-8") as fh:
            body = fh.read()
        import re
        row["reply"] = F.wt(r, row["reply"]["path"], re.sub(r" sha256:[0-9a-f]{64}", "", body))
        F.wj(r, IDX, idx)
        c = self.auth(r, rel)
        self.assertEqual(c["result"], "FAIL")
        self.assertIn("states no sha256", c["detail"])


if __name__ == "__main__":
    unittest.main()
