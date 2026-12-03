# Roles

| File | Role |
|---|---|
| [parent.md](parent.md) | Parent (orchestrator). Pins the workflow at Stage 1; runs the Stakeholder chat; packs, sends and routes packets; records owner approvals; escalates. Runs no gate and executes no SQL. |
| [coordinator.md](coordinator.md) | Coordinator (operational). Requests gate runs with attempt ids; advances a stage only on a PASS for the attempt it requested. |
| [gate-runner.md](gate-runner.md) | Gate Runner (operational). Runs every Python gate and the capture, promote, seal and close tools. |
| [database-connector.md](database-connector.md) | Database Connector (operational). Executes SELECT-only SQL read-only on the frozen snapshot and reports the snapshot it opened. |
| [stakeholder.md](stakeholder.md) | Stakeholder (Stages 1–2 only: plays the business person in the group chat with the owner and the parent; reads only the public brief and its persona; never locks) |
| [lead-designer.md](lead-designer.md) | Lead Designer |
| [second-designer.md](second-designer.md) | Second Designer |
| [risk-reviewer.md](risk-reviewer.md) | Risk Reviewer (Stages 2–5: framing, red-team, source gates, post-reconciliation evidence, numbers audit) |
| [analyst-r-a.md](analyst-r-a.md) | Analyst R-A |
| [analyst-r-b.md](analyst-r-b.md) | Analyst R-B |
| [sql-analyst.md](sql-analyst.md) | SQL Analyst (SELECT-only feasibility, Stage 3 source gates, and Stage 4 computation on the frozen snapshot) |
| [explorer.md](explorer.md) | Explorer · Data audit and exploration (before the workflow: data-quality audit, pause only when a blocker affects the request, exploration, ranked ideas to test; never claims findings; ideas enter only through Stage 1) |

## Auxiliary roles

Owner approval 2026-12-02, 12:27 CT (workflow role review v01).

- The Gate Runner's live name differs; building gate tools and operating a pinned live run are separate assignment
  modes of the same role. No tool or gate is edited during a live run.
- The Parent routes auxiliary-role work through versioned, hashed hand-offs.
- **Data Dictionary** supplies the dictionary version, source evidence, confirmation status (CONFIRMED, INFERRED,
  UNKNOWN), change log and open questions. The Lead Designer records the version used and never treats an INFERRED
  or UNKNOWN meaning as confirmed.
- **Publisher** receives only a completed run's sealed final package, the owner's finish approval and current
  completion evidence. It returns private drafts, exports and a source-hash log without changing the analysis.
  Public publication or sharing needs the owner's separate explicit approval.
- **The repository maintainer role** receives the exact repository and version, scope, acceptance evidence and action
  authorization. It returns the proposed change and validation evidence. Every push, merge, pull request or
  repository-setting change needs the owner's specific approval.
