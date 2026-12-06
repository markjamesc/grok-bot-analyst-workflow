"""The published rc25 workflow lists the checks and assigns the judgment calls."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]


class GroundedDocs(unittest.TestCase):
    def test_review_duties_and_gate_index(self):
        section = (ROOT / "docs/gates.md").read_text().split(
            "## rc25: grounded terms, judgment rules and recommendation traces")[1]
        for phrase in ("MECHANICAL check", "REVIEWER judgment", "unconditionally", "restarting at Stage 2",
                       "stage2_term_checks", "feasibility_term_binding_checks", "judgment_rule_checks",
                       "recommendation_trace_checks", "review_cost_checks"):
            self.assertIn(phrase, section)
        role_table = section.split("| REVIEWER judgment | Role |")[1].split("\n\n")[0]
        assignments = [line.split("|")[-2].strip() for line in role_table.splitlines() if line.startswith("| ")]
        self.assertEqual(set(assignments), {"Second Designer", "Risk Reviewer"})
        prompts = (ROOT / "docs/judgment_checks.md").read_text().split("## Stage-specific review prompts")[1]
        rows = (ROOT / "gates/README.md").read_text().splitlines()
        for gate in ("G2", "G2F", "G3", "G5"):
            self.assertIn("Before " + gate, prompts)
            self.assertTrue(any(line.startswith("| " + gate + " ") and "test_grounded_stages_235" in line for line in rows))
        for role in ("lead-designer", "second-designer", "risk-reviewer", "sql-analyst", "database-connector", "parent", "gate-runner"):
            duties = (ROOT / f"docs/roles/{role}.md").read_text().split("## Grounded stage reviews")[1]
            self.assertIsNone(re.search(r"\b(?:model|bot|company)\b", duties, re.I))
