# rc23 test changes

Owner ruling: 2026-12-01, 09:59 CT. Intended verdict changes are represented in
`rc23_moved.json`, which overlays the unchanged `rc22_moved_to_flag.json`.

Older test files edited:

- `rc22_outcome.py`: load the rc23 overlay and reject a listed path case that is refused, including a mixed flag and refusal.
- `test_fix_v01_rc17_sql_corpus.py`: route the existing refusal-shape loop through the outcome helper, so the explicit
  derived-text cast case can use the overlay. Its assertions are unchanged; this loop previously bypassed the helper.
- `test_fix_v01_rc22_docs.py`: include the rc23 section when checking that every current flag code is documented.
  A case overlay cannot adapt a documentation assertion that scans current source code.

Overlay counts: **5 refused_again** (4 sql, 1 path, 0 gate) and **21 moved_to_flag**
(21 sql, 0 path, 0 gate). The effective listing has 1444 cases.

Historical correction: the committed `rc22_test_changes.md` count line should read
**1428 total, 568 sql, 835 path, 25 gate**. The committed list and historical note are unchanged.

No additional gate-code corrections were made beyond the supplied working-tree fixes.

New regression files: `test_fix_v01_rc23_sql.py`, `test_fix_v01_rc23_paths.py`, and `test_fix_v01_rc23_flags.py`.
They pair the eight gaps and three cosmetic items with realistic wrong-result twins and false-refusal controls.
The two new SQL flags are verified in gate records and against different expected results. The exponent-notation
control also verifies its flag in the gate record and requires clearance. Clearance tests use current gate flags
from a temporary project, prove stale ids block close after edits, and clear the new ids in new clearance versions.

Validation limitation: this environment denies process tracing with `PTRACE_TRACEME: Operation not permitted`.
Tracing failures are not intended verdict changes, so they are not covered by the overlay. No tracing requirement
or older assertion was weakened. The full suite needs an environment that permits its required process tracing.
Suite output is reported only in the final handoff.

Review correction (build owner, after the full suite outside the sandbox): `path_literals._split_refuse_flag` now keeps the
read's own finding after an environment refusal ("<refusal>; also: <finding>"). The rc18 test
`test_f3_path_bound_twice_then_open` checks for "bound 2 times"; rc23 now refuses that script (its second binding is
built from REGION, an environment variable the gate does not give), a stronger result, and the message keeps the old finding.
