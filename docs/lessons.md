# Persistent lessons

Lessons from benchmark runs are kept as process rules, never as case content or answers.

Format: `ID | observed failure (generic) | rule change | regression test (name or NOT YET WRITTEN)`.

Seed lessons (generic):
- L1 | Large design outputs truncated in one reply | request in parts from the start | gates/tests/test_assembly.py, GP tests
- L2 | Review counted on a stale or partial file | review coverage requires whole current files | test_g2_review_of_stale_subject, test_g3_source_gate_review_stale, test_g0_partial_input
- L3 | Counting/key errors found late | run early key/count checks at Stage 3 | G3K tests in test_stage_gates.py
- L4 | External account lockouts stalled a run | wait and retry up to 3 times, then report | none

Process lessons from the head-to-head benchmark run (2026-11-10; no case content or answers):
- L5 | Gate locked on a repaired file while the reviews covered the earlier version | send the current file for re-review before the gate | test_g2_framing_repair_needs_rereview_of_current_file
- L6 | Children wrote their files but did not reply; the parent learned of it from the owner | a send is complete only on a reply ending `ANSWERED <PACKET_ID>` with a non-blank produced-files list | test_g0_file_on_disk_is_not_a_completed_send, test_g0_reply_without_answered_marker, test_g0_blank_produced_files_list
- L7 | A leftover template note went out in a sent packet | G0 rejects `TEMPLATE` text and unfilled placeholders | test_g0_template_marker_left_in_packet, test_g0_unfilled_placeholder
- L8 | Python gates were missing from the pinned workflow, so manual stand-ins were used, including for claims and certificate | publish and pin the Python gates G0-G6; no manual stand-in for an implemented gate | gates/tests/test_finish_gates.py
- L9 | The first framing left the capacity/loss rule and the decision unit implicit; a repair round closed them | the Lead Designer states both explicitly in the first framing | none (role text)

Process lessons from the second head-to-head case (2026-11-10; no case content or answers):
- L10 | A run stopped as unresolved on a field-value meaning and an entity mapping that the public schema and brief already gave | check public files before any stop; record the derivation and continue; only non-derivable items stop and go to the owner (GD, inside G0) | test_g0_stop_on_derivable_mapping_is_rejected, test_g0_derivable_item_cannot_stop_and_sources_must_be_public
- L11 | A design rule banned rates, so the descriptive group comparison was never reported | labeled descriptive rates are allowed and expected; G3 rejects a blanket ban and G5 requires the label | test_g3_blanket_rate_ban_rejected, test_g3_labeled_descriptive_rates_allowed, test_g5_rate_claim_must_be_labeled_descriptive
- L12 | The design template's placeholder fixtures (all-zero hashes) travelled with Stage 3 and only R `finalize` noticed | G0 rejects template placeholder references in packet inputs; G3 rejects them at the design lock, with a message naming the fix | test_g0_template_json_attached_as_input, test_g3_design_references_template_with_placeholder_fixtures
- L13 | Packets that failed G0 and were replaced kept blocking G6 because G0 had no supersession | mark a replaced packet `superseded_by` with reason and time; it stays sealed and is no longer counted | test_g0_superseded_packets_no_longer_block_g6, test_g0_supersession_record_must_be_complete, test_g0_superseded_packet_stays_sealed

Process lessons from the third head-to-head case (2026-11-15; no case content or answers):
- L14 | The locked design lacked Workflow Gate fields (fixture ids/version, reconciliation-critical fields); only G4d found it, at release | G3 checks every Workflow Gate Stage 3 field at lock | test_g3_missing_workflow_gate_fields_caught_at_lock, test_g3_ranking_contract_required_under_hard_attention_budget
- L15 | G5 read a CSV row as one comma-grouped number, so correct cell values looked untraced; review packets went out without the precheck | CSV/TSV evidence is read cell by cell; G5P runs exactly the G5 checks and its log goes into every Stage 5 review packet | test_g5_csv_row_is_not_one_number, test_g5p_mirrors_g5_claim_and_content_checks, test_g0_stage5_review_packet_without_precheck
- L16 | A report moved to a new path but the claims still named the old one | revision briefs require per-claim path updates; G5/G5P check each claim's deliverable | test_g5_claim_deliverable_path_mismatch
- L17 | A builder file needed a fix after freeze and the remedy was an unlock and re-freeze, with the extract written outside the SQL Analyst role | the SQL Analyst writes the extract; builders log corrections, reviewed at G4c | test_g4c_corrections_log_malformed, test_g4c_corrections_log_good
- L18 | The report described thresholds in words, and an added owner stop test could leave a decided action unstated | thresholds declared at G3 and stated numerically at G5; a triggered hold is reported beside the rule's action and put to the owner (the stop test is kept) | test_g3_decision_thresholds_missing, test_g5_threshold_not_stated_numerically, test_g5_stop_gate_withholding_decided_action, test_g5_stop_gate_reported_beside_rule_action
- L19 | A disclosure was corrected in one place but repeated elsewhere in the ledger in its old form | disclosures state what the record says; a corrected disclosure is swept through every field that repeats it | none (role text and review)
- L20 | A recommendation went to the owner before the change was rehearsed | rehearse on a scratch copy before recommending | none (parent checklist)

Process lessons from the fourth head-to-head case (case02 of batch 2, 2026-11-16; no case content or answers):
- L21 | A stage tool printed G3 FAIL but exited 0, and the next step sealed the stage as closed | every gate step exits non-zero on FAIL; `python3 -m gates.close` refuses a close unless the closing gate and its dependencies are PASS with current inputs | test_close_refused_after_g3_fail, test_close_refused_when_inputs_changed, test_close_refused_when_record_missing
- L22 | A capture whose G0 failed still marked the packet answered | replies are saved as `captured`; only `gates.packet promote` marks them answered, on a G0 PASS; a captured packet blocks the close and G6 | test_failed_capture_stays_captured, test_captured_packet_is_unanswered_and_blocks_close, test_promote_captured_on_pass
- L23 | A locked design failed the Stage 4 entry gates on shape (bare-number tolerance, blank fixture keys), and another locked design named an older version's files | G3 runs the G4a/G4b shape checks on the locked fixtures and the version check on the files the locked design names | test_g3_bare_float_tolerance_caught_at_lock, test_g3_blank_fixture_keys_caught_at_lock, test_locked_design_naming_older_version_fails
- L24 | "MISSING INPUT: none." failed the derivability check | a "none" line is not a missing input; real items are still checked | test_g0_missing_input_none_passes, test_missing_input_none_is_not_an_item
- L25 | A companion file was on the approval card but on no reviewer's list, and the report contradicted the Stage 4 triage receipt | companions are declared and reviewed by both Stage 5 reviewers; status words and triage-carried findings are checked against the G4c review | test_companion_not_reviewed_fails, test_report_not_carrying_triage_carried_findings_fails, test_report_calling_open_finding_resolved_fails
- L26 | A reviewer put a note in uncovered_claims, both reviews used the same finding ids, and a review cited the ledger at an old hash after it moved | uncovered_claims is [] or claim ids; ids carry the role; G5P/G5 fail a stale nested reference that no H1 record resolves | test_uncovered_claims_note_fails, test_same_finding_ids_in_both_reviews_fail, test_g5p_stale_ref_after_claims_move
- L27 | Docs said `number` where the gate read `value`, an exposure sentence read as a rate ban, and the Stage 1 mapping and Stage 5 order were not written down | the gate accepts `number` or `value`; exposure text is not a ban; docs carry the owner_holds shape, the Stage 1 mapping and the real Stage 5 order | test_g3_threshold_number_field_accepted, test_g3_exposure_text_not_a_rate_ban, test_docs_match_gate_code

Process change, owner-approved 2026-11-16 (live Stakeholder; no case content or answers):
- L28 | The person asking was a one-time written brief, so clarifications, preferences and owner twists left no exact record and nobody could talk back | Stages 1 and 2 run as a group chat with a Stakeholder role and the owner; every message relied on is captured exactly; citations, preference-vs-fact, owner-only rule changes and owner-only locks are checked at G1/G2; freeze counts restart at zero | gates/tests/test_live_stakeholder.py (test_g1_uncaptured_stakeholder_statement_cited, test_g1_preference_cited_as_brief_fact, test_g1_stakeholder_rule_change_without_owner, test_g1_stakeholder_approval_is_not_a_lock, test_g2_framing_cites_uncaptured_statement, test_g2_threshold_not_traced, and others)

Workflow changes, owner-approved 2026-11-22 (no case content or answers):
- L29 | A failed or crashed gate retry left an older PASS current and the run moved on | every attempt has an id and its outcome is recorded, TOOL_ERROR included; a TOOL_ERROR becomes the current record; advance only on a PASS of the requested attempt | test_failed_retry_does_not_leave_old_pass_current, test_tool_error_retry_is_recorded_and_replaces_old_pass, test_tool_error_retry_blocks_close_and_later_gates
- L30 | Changed data inherited an old source-gate PASS | G3S records the snapshot id and hash; G4a/G4b require Stage 4 to run on that exact snapshot | test_switch_to_snapshot_b_needs_fresh_check, test_g4a_g4b_fail_when_stage4_ran_on_another_snapshot
- L31 | A file named "precheck" passed as a Stage 5 precheck | G0 requires a runner-written G5P PASS for the exact ledger in the packet | test_filename_alone_is_not_a_precheck, test_precheck_of_another_ledger_rejected, test_ledger_changed_after_precheck_rejected
- L32 | The stage guide summary and the gate README gave different finish orders | one finish order, stated identically in every doc | test_same_finish_order_everywhere

Repair round 1 of the 2026-11-22 changes (outside review; no case content or answers):
- L33 | The connector queried snapshot B while the manifest named A, and G3S recorded PASS for A | the connector returns the identity of the snapshot it opened; G3S compares it with the requested one before PASS | test_connector_opening_b_while_a_requested_fails_g3s, test_connector_without_identity_fails_g3s
- L34 | A report edited after G5P still passed G0 with the old precheck, because the G5P record bound only the ledger | G5P records every reviewed deliverable; G0 verifies them | test_g0_rejects_report_edited_after_g5p, test_g5p_records_every_deliverable
- L35 | The exact-threshold fixture never contained a value at the threshold, so >= vs > could not be told apart | the base fixture has a customer at exactly 10 and the decision column | test_fixture_has_customer_exactly_at_threshold_and_holds, test_greater_or_equal_bug_fails_g4a_and_g4b
- L36 | The README gave gate execution to the parent while live runs used separate operational roles | role docs for the Coordinator, Gate Runner and Database Connector; README, stage guide, gate list and handoff agree | test_operational_roles_documented_consistently

Repair round 2 of the 2026-11-22 changes (independent review; no case content or answers):
- L37 | The sqlite connector hashed one file and queried another (a `%42` file name; a file swapped at the path around the open) | query a private copy whose hash is reported; percent-encode the URI path | test_percent_encoded_file_name_queries_the_hashed_file, test_file_swapped_at_the_path_while_opening_queries_the_hashed_file
- L38 | G0 accepted a review packet that pointed at an unchecked ledger or omitted the prechecked reports, or used a precheck a later G5P run superseded | the packet carries exactly the prechecked package and the current G5P record | test_g0_rejects_unchecked_ledger_beside_the_prechecked_one, test_g0_rejects_packet_that_omits_the_prechecked_reports, test_g0_rejects_a_precheck_superseded_by_a_later_g5p_run
- L39 | G5P could record bytes that replaced the checked ones while it ran | hash before the checks, require the same bytes at the end | test_g5p_fails_when_a_report_is_replaced_while_it_runs
- L40 | A recorded G6 attempt stayed acceptable after a certified report changed | G6 records the inputs of the whole chain | test_recorded_g6_attempt_is_stale_after_a_report_edit
- L41 | The attempt check combined one record's hash with another record's inputs | one read | test_record_published_during_the_check_is_not_mixed_in
- L42 | The finish order was documented but not enforced | G5 and G6 check it from recorded times | test_g5_requires_the_exact_owner_approval_first, test_g5_requires_r_finish_completion_after_the_approval, test_g6_refuses_g5_run_after_r_finalization

Repair round 3 of the 2026-11-22 changes (independent review; no case content or answers):
- L43 | G5P recorded the hash of a ledger written just after it parsed the checked one | hash before parsing | test_g5p_fails_when_the_ledger_is_replaced_right_after_parsing
- L44 | A later G5P run left an earlier G0 record current, and a rerun on unchanged bytes blocked the first reviewer's packet | G0 records the current G5P record; an equivalent current PASS counts | test_later_g5p_run_makes_the_recorded_g0_attempt_stale, test_second_reviewer_precheck_keeps_the_first_packet_valid
- L45 | G5 passed with an R finish completion recorded after G5 | completion must not be later than G5 | test_g5_refuses_r_finish_completion_later_than_g5
- L46 | Four instructions still gave G1, captures or sealing to the wrong role | name the acting role | test_remaining_instructions_name_the_role_that_acts

Repair round 4 of the 2026-11-22 changes (independent review; no case content or answers):
- L47 | G0 judged a G5P PASS and recorded the hash of a FAIL published right after | judge and record from one read | test_g0_does_not_record_a_g5p_fail_published_after_it_judged_the_pass
- L48 | G5P parsed one ledger and recorded another's hash | Gate.load records the parsed bytes' hash | test_g5p_never_passes_a_ledger_it_did_not_parse
- L49 | G6 judged an earlier PASS and recorded the hash of a FAIL published right after | gate_record_read | test_g6_does_not_record_a_g0_fail_published_after_it_judged_the_pass
- L50 | The explainer still gave G1 and G3S to the parent | name the Gate Runner and Database Connector | test_explainer_names_the_gate_runner
- L51 | A standalone close kept old fixture-output evidence, and a technical-lock recheck missed a later returned clearance (known limits KL-LC1, KL-LC2) | rerun the affected gates after every edit and run a fresh direct close before advancing; keep both checks (owner approval 2026-12-02, role review v01) | NOT YET WRITTEN
