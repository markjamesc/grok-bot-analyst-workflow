# rc24.1 test changes

Owner ruling: 2026-12-02, 03:15 CT (KL-S1 only; no new hunt).

Older test files edited:

- `test_fix_v01_rc24_sql.py`: the A2 control loops no longer assert that `y > 2023` / `y = 2024` / `s.y > 2023` pass.
  They now assert the intended shapes: arithmetic and `CAST(y AS INTEGER)` compared with a number. Assertions are
  otherwise unchanged.
- `test_fix_v01_rc17_sql_corpus.py`: `expected_refused` for `numeric-date-text` now refuses a number operand (KL-S1).
  Comparison with text still passes. The `%Y-%m` text sample is unchanged.

New file: `test_fix_v01_rc24_1_sql.py` (twins of the KL-S1 shapes, direct and via CTE / subquery, for `> 2023` and
`= 2024`, plus IN and BETWEEN; CAST and arithmetic controls). Tests that fail on rc24 (06e5dc1) are marked `# rc24-fail`.
