"""rc2 review M10: released instructions are coherent with the gates.

- no doc still tells a child or the Parent that ANSWERED is the last line (END_REPLY follows it);
- docs/gates.md no longer documents the removed Stage 5 fallback to the Stage 3 approval;
- the runner commands (gates.handoff, gates.techlock lock) belong to the Gate Runner; the Parent runs no gates.
Reads the repo docs only. Tests fail on rc1 (deedf82) and pass on rc2."""
from __future__ import annotations

import glob
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def read(rel):
    with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
        return fh.read()


OPERATIVE = ["docs/rules.md", "docs/stages.md", "docs/gates.md", "docs/handoff.md"] + \
    sorted(os.path.relpath(p, REPO) for p in glob.glob(os.path.join(REPO, "docs/roles/*.md")))


class Docs(unittest.TestCase):
    def test_no_doc_makes_answered_the_last_line(self):
        bad = []
        for rel in OPERATIVE:
            for i, line in enumerate(read(rel).splitlines(), 1):
                if re.search(r"last line `ANSWERED|`ANSWERED` as the last line|ends with `ANSWERED <PACKET_ID>` after", line):
                    bad.append(f"{rel}:{i}")
        self.assertEqual(bad, [])

    def test_parent_doc_requires_end_reply(self):
        self.assertIn("END_REPLY <SEND_ID> <nonce>", read("docs/roles/parent.md"))

    def test_stage5_fallback_to_stage3_approval_not_documented(self):
        g = read("docs/gates.md")
        self.assertNotIn("else the Stage 3 approval time", g)
        self.assertIn("Stage 4 technical lock", g)

    def test_runner_commands_belong_to_the_gate_runner(self):
        p, gr = read("docs/roles/parent.md"), read("docs/roles/gate-runner.md")
        self.assertIn("gates.handoff", gr)
        self.assertIn("gates.techlock lock", gr)
        self.assertRegex(p, r"every runner command belongs to the Gate Runner")
        self.assertIn("Running gates, capturing, sealing or closing a stage (Gate Runner)", p)

    def test_historical_rule_matches_the_lint(self):
        self.assertNotIn("A line that says the path was superseded or replaced, or that it is history, may name an older version",
                         read("docs/gates.md"))


if __name__ == "__main__":
    unittest.main()
