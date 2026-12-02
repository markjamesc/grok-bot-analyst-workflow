# rc22 test changes (odd forms moved from REFUSE to FLAG)

Owner ruling 2026-12-01, 2:32 AM CT: existing tests for odd forms change from refused to flagged, and each change is listed.
Every moved case is listed one by one in `rc22_moved_to_flag.json` (1430 cases: 25 gate, 837 path, 568 sql). `../rc22_outcome.py` accepts a listed case only when it is flagged, and fails on an unlisted flag or on a listed case that is refused or passes unflagged.

SQL cases by flag: collate 53, column-free-aggregate 46, column-free-cast 29, constant-term 69, date-modifier 37, literal-aggregate 45, literal-text-number 42, positional-term 29, quoted-number 14, time-value-modifier 154, unknown-type 65.
Gate-scan cases by flag: changed-run-path 6, indirect-binding 2, list-element-path 1, path-read-from-file 6, rebound-path-variable 4, unresolved-read-path 6.
Read-path cases (path kind) are listed with the reason the old rule gave; each is now one of the rc22 path flags (indirect-binding, list-element-path, rebound-path-variable, unfollowed-path-variable, path-read-from-file, changed-run-path, unresolved-read-path).

Self-check (03:44 CT): a path variable bound from a non-GATE environment variable, or from a run key that another binding replaces, was flag-only after the split when the binding was split over two lines; it is refused again (`test_env_override_fallbacks_stay_refused_when_the_variable_is_rebound`) and any such case was taken off the list.

No case of a quoted name used as a value, text used as a number with non-numeric text, a GATE key with a default, a non-GATE key, a non-GATE environment variable in a path, or an undeclared literal path was moved: those still refuse.

## Edited test files

| file | +/- lines | change |
|---|---|---|
| test_fix_v01_rc6_m6_dependency_hash.py | +2/-1 | read paths judged through the rc22 outcome helper (listed flagged reads count as stopped) |
| test_fix_v01_rc11_m6_traced.py | +6/-3 | read paths through the helper; the system/temporary-file test now asserts the /etc/hostname refusal ('not a file of the project') because a path with no literal source is a flag |
| test_fix_v01_rc12_sql_tree.py | +12/-5 | SQL through the helper; COLLATE test: a quoted value is still refused ('text is compared'), the unquoted form passes with the collate flag |
| test_fix_v01_rc13_m6_types_literals.py | +2/-1 | _Typed.typed judges producers through the helper |
| test_fix_v01_rc16_findings.py | +2/-1 | SQL and read paths through the helper |
| test_fix_v01_rc16_path_forms.py | +5/-2 | read paths through the helper; the sprintf read is flagged (unresolved-read-path): the message is checked in two parts |
| test_fix_v01_rc17_findings.py | +2/-1 | SQL and read paths through the helper |
| test_fix_v01_rc17_path_forms.py | +2/-1 | read paths through the helper |
| test_fix_v01_rc18_findings.py | +15/-5 | through the helper; the 'refused' helper accepts the wanted text in the flags; a rebinding to an undeclared literal (p[[1]], p[1] =, walrus) is accepted when refused by the literal rule, which wins over the flag |
| test_fix_v01_rc18_path_forms.py | +2/-1 | read paths through the helper |
| test_fix_v01_rc18_sql_sweep.py | +2/-1 | SQL through the helper |
| test_fix_v01_rc19_findings.py | +10/-2 | through the helper; 'refused' accepts the wanted text in the flags |
| test_fix_v01_rc19_path_forms.py | +7/-2 | through the helper; cfg$path from the style guide's CONFIG list (one list literal, never changed) now resolves to its literal (the fix for false refusals r01-r11); file.path(cfg$dir, ...) and obj@path are still not followed |
| test_fix_v01_rc19_sql_sweep.py | +11/-2 | through the helper; _rc22_in_flags accepts the phrase in the same query's flags when another refusal wins or SQLite refuses |
| test_fix_v01_rc20_findings.py | +10/-2 | through the helper; 'refused' accepts flags; a CAST of numbers only now passes (N6) |
| test_fix_v01_rc20_path_forms.py | +2/-1 | read paths through the helper |
| test_fix_v01_rc20_sql_sweep.py | +17/-4 | through the helper; _rc22_in_flags as in rc19 |
| test_fix_v01_rc21_findings.py | +4/-3 | SQL through the helper |
| test_fix_v01_rc21_sql_sweep.py | +11/-2 | through the helper; _rc22_in_flags as in rc19 (the COLLATE output-key repairs are still applied and compared with SQLite) |

New: `test_fix_v01_rc22_flags.py`, `test_fix_v01_rc22_docs.py`, `rc22_outcome.py`, this file and `rc22_moved_to_flag.json`.
