# rc24 test changes

Owner ruling: 2026-12-01, 20:40 CT.

Older test files edited:

- `rc22_outcome.py`: load `rc24_moved.json` after `rc23_moved.json`, with the same `refused_again` and `moved_to_flag`
  format. All listed-case refusal and flag assertions remain intact.
- `test_fix_v01_rc17_sql_corpus.py`: the numeric-only date-format sample now has the independent test category
  `numeric-date-text`, permitted against numeric and text operands under A2. Add a `%Y-%m` sample to preserve ordinary
  text refusal coverage at every comparison site. The sweep's assertions and case-count requirement remain intact.
  This unflagged pass cannot be represented by the refusal-to-flag overlay format.

Overlay counts: **0 refused_again, 0 moved_to_flag**. Older overlay data files are unchanged.

New regression files: `test_fix_v01_rc24_paths.py`, `test_fix_v01_rc24_sql.py`, `test_fix_v01_rc24_contract.py`.
The code-producer comparison and clearance tests replace the process-tracing boundary with a recorded synthetic run;
fixture validation, hashes, gate flags and close clearance checks run normally. The older integration tests still
require tracing and retain their assertions.

Validation: 28 new tests pass; 17 marked tests fail against the original gate modules, while all 11 unmarked controls
pass there. The targeted run covers 329 tests: 263 pass and 66 fail with captured process-tracing denials. Exact
module lists, failures and baseline replay evidence are under `logs/rc24_*`. No tracing denial is an overlay entry.
