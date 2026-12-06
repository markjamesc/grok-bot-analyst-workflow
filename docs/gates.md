# Gate list

Every gate returns PASS, FAIL (analysis defect), or TOOL_ERROR. An unrun gate is not PASS. No verbal waiver. All gates are run by the Gate Runner; the Database Connector executes the SQL inside G3S; the Coordinator advances only on a PASS for the attempt it requested.

| ID | Gate | Written by | Run by | Reviewed by | Checks |
|---|---|---|---|---|---|
| G0 | Packet integrity | Python (this repo) | Gate Runner | — | Every attachment whole, current hash, correct path; no forbidden content or template leftovers; sealed once sent; an answered packet has a reply ending `ANSWERED <PACKET_ID>` then `END_REPLY <SEND_ID> <nonce>` with a non-blank produced-files list (every packet needs the binding; an answered row marked `pre_fix_history` (no binding fields) is exempt only with ledger proof that the packet predates the binding fix (rc5: in a bound run too, so a migrated run keeps its genuine pre-fix packets): a ledger line naming the packet before the read-only fix pin written by `python3 -m gates.handoff pin-fix`); no input with template placeholder references; superseded packets marked (`superseded_by`, reason, time) stay sealed and are not counted; a Stage 5 Second Designer or Risk Reviewer packet carries, as an input, a runner-written G5P record that is a PASS for the exact claims ledger in the same packet (same path and hash, G5P inputs and every report it reviewed unchanged; the current G5P record, or a current G5P PASS for the same ledger and reports; the packet carries exactly the prechecked package); a file merely named "precheck" does not count; every `MISSING INPUT` checked against public files (GD checks); a `captured` packet gets every reply and derivability check but is listed as unanswered until `python3 -m gates.packet promote` moves it to answered on a G0 PASS; a `MISSING INPUT: none.` line is not a missing input |
| GD | Public-file derivability | Python (this repo) | Gate Runner, as soon as a reply raises `MISSING INPUT` (G0 repeats it) | — | Every missing input or mapping checked against the public schema, brief and bundle files; derivable items record the derivation and continue; only non-derivable items stop, escalated to the owner |
| G1 | Decision | Python (this repo) | Gate Runner | Second Designer (blind rebuild, compare), Risk Reviewer (red team) | Stage 1 decision document present (decision, owner, actions per result, limits, `agreed_question`); workflow pinned by the parent; **Stage 1 conversation** (`gates/stakeholder.py`): record present, brief and persona current, Stakeholder inputs exactly the brief and the persona (nothing private or forbidden), captures well-formed, hashes generated from the files, read-only, headers match, `SHA256SUMS` complete, no rehearsal mock in a live run, Stakeholder opened; every registered statement is in its capture, brief facts quote the brief, no preference registered as a brief fact, rule/threshold/definition changes need an owner capture, Stakeholder numbers traced to the brief; decision `sources` cite the brief and the captures, every cited statement in a capture, no preference or chat remark used as a fact; owner lock = owner's own captured words (Stakeholder approval never counts), plain lock words, for the current decision document, after every cited message |
| G2 | Question lock | Python (this repo) | Gate Runner | — | One question; population, window, metric, threshold; capacity stance; review coverage (Second Designer critique and Risk Reviewer framing check); **Stage 2 conversation**: the Stage 1 and Stage 2 records pass the same capture and statement checks, same brief, the Stakeholder took part in Stage 2; framing `sources` cite the brief and the captures (no uncaptured statement, no preference as a fact); the framing threshold traces to the brief or an owner-authorised change; owner lock of the exact framing hash in his own captured words. Review terms, source documents, competing readings, critique term_checks and review costs |
| G2F | Data feasibility | Python (this repo) wraps SQL Analyst output | Gate Runner | Risk Reviewer | yes/partly/no plus reason per question; structure and quality only, not values or the answer key; no new questions. Match feasibility terms and meaning_holds to the locked framing and check review costs |
| G3S | **SQL source gates** | **SQL Analyst** (SELECT-only SQL) | Gate Runner, through the Database Connector (reports the snapshot it opened) | **Risk Reviewer** | Extraction completeness, keys, joins, and counts match the design; the frozen snapshot is named by `id` and `sha256`, and the connector's opened snapshot (id and sha256) must equal the requested one for every query; the record keeps them so the PASS covers that snapshot only |
| G3K | Early key/count checks | Python (this repo) | Gate Runner | Risk Reviewer | Keys unique, counts reconcile on fixtures; repair cap 3 |
| G3 | Design lock | Python (this repo) | Gate Runner | — | Required fields, ML mode explicit, fixtures with worked answers, no template placeholder references in the design or the JSON it references, no blanket ban on descriptive rates, review coverage, G3S and G3K PASS, the Stage 3 technical lock (`gates.techlock`; no routine owner approval at Stage 3: an owner approval is optional and, if present, fully validated); every Workflow Gate Stage 3 field present at lock; `decision_thresholds` declared; any `owner_holds` declared with owner source and a decision output keeping the rule's action; `decision_thresholds` number may be `number` or `value`; exposure text (has been computed or seen, `methodology.exposure`, `results_seen`) is not a rate ban; next stage entry check: each fixture worked answer compared with itself by the G4a compare and every tolerance in the G4a/G4b shape; versioned docs/stage3 files named by the locked design carry the design version; no stale nested reference in the design sends; `decision_flip_fixtures` cover the exact threshold, pooling, missing values and duplicate joins (fixture id and the decision it flips, or `not_applicable` with a reason); a non-zero tolerance carries `rounding_reason`. Check judgment_rules, branch fixtures, fallback conclusions and review costs |
| G4a | Fixtures | Python (this repo) | Gate Runner | — | R-A, R-B, and SQL match worked answers (the known answers, including the decision-flip fixtures), even when they agree with each other; Stage 4 ran on the snapshot the current G3S PASS checked |
| G4b | Reconciliation | Python (this repo) | Gate Runner | — | Exact match on every field except declared rounding-tolerance fields; mismatch count 0; G4a PASS and the same snapshot binding as G4a |
| G4c | Post-reconciliation review | Python (this repo) wraps Risk Reviewer output | Gate Runner | Risk Reviewer | After G4b, the Risk Reviewer checks the reconciled evidence from R-A, R-B, and SQL; no open must-fix findings; any builder correction logged in `artifacts/stage4/corrections.json` (current hash) and covered by the review |
| G4d | Release (Stage 4→5) | Python (this repo) | Gate Runner | — | All lower gates PASS by hash; no open issues |
| G5 | Claims | Python (this repo) | Gate Runner | Second Designer, Risk Reviewer | Every material claim quoted from a deliverable, within the claim ceiling, tied to sealed evidence, every number traced; a rate or difference labeled descriptive/associational, not causal; CSV/TSV evidence read cell by cell; every claim's deliverable listed in the ledger; every decision threshold stated as a number with its id; a triggered owner hold reported beside the rule's action; R finish checks; declared companion files current and reviewed by both reviewers; status words about G4c findings match the G4c review and triage-carried findings are carried; no unresolved stale nested reference in the finish sends; `uncovered_claims` is [] or claim ids; finding ids distinct across the two reviews (SD5-, RR5-, X5-). Check recommendation traces, finding rules, current G4b evidence and review costs |
| G5P | Stage 5 precheck | Python (this repo) | Gate Runner, before each Stage 5 review packet and before placing a ledger | — | Exactly the G5 claim and content checks (with the companion, status-word and stale-reference checks), on any ledger path (`ledger=`); no R or review checks. Its record (with the exact `ledger` path and hash) goes into every Stage 5 review packet. Check recommendation traces before review and placement |
| G6 | Certificate | Python (this repo) | Gate Runner | — | All stages in order; hashes still current; every packet answered; owner approved the exact finish package; R `finalize` certificate current |
| GP | Assembly regression | Python (this repo) | Gate Runner | — | Assembled parts equal the declared whole; no omitted part |

G3S and G3K are Stage 3 gates and must PASS before G3 locks the design. G3K is Python, run by the Gate Runner. ID mapping from earlier drafts: former G4a (SQL source gates) is now G3S; former G4b (fixtures) is now G4a; former G4c (reconciliation) is now G4b; G4c is the new post-reconciliation review; G4d remains the release gate.

**Python gates are run by the Gate Runner.** Each needs a parity test against the existing R gate before use. Status (2026-11-10): G0, G1, G2, G2F, G3S (sqlite engine), G3K, G3, G4a, G4b, G4c, G4d, G5, G6 and GP are **implemented and tested**, and so are GD and the repair cap. G1, G2, G3, G4d and G5 include the ported R stage checks, and G4d includes the whole ported R Workflow Gate. Those ports pass R-vs-Python parity on the R repo's own test suites and on the gate fixtures. G6 requires the R `finalize` certificate and re-checks its hashes. G0 has no R counterpart. See [../gates/README.md](../gates/README.md).

**Live Stakeholder (Stages 1–2).** The capture tool is `python3 -m gates.stakeholder` (init, capture, statement, lock). The Stakeholder never approves a lock; see docs/rules.md 31–36.

**Attempts.** Every gate run has an attempt id and its outcome (PASS, FAIL or TOOL_ERROR) is recorded once under `artifacts/gates/attempts/`; a TOOL_ERROR also becomes the current record. The Coordinator advances only when `python3 -m gates.attempt <GATE> <root> <id>` exits 0 for the attempt it requested.

**Finish order.** owner approves the exact finish package -> R `complete finish` -> G5 -> R `finalize` -> G6. G5 reads the R finish receipt, which needs the owner's approval of the exact package. G5 and G6 enforce this order from the recorded times (repair round 2): G5 needs the exact-package owner approval and R finish completion no earlier than that approval; G6 needs approval <= R finish completion <= G5 <= R finalization.

**Review coverage.** A review counts only if the reviewer received every current subject whole, at the same path, with the current hash.

**Repair cap.** Three unsuccessful repairs on the same defect, then escalate. Changing author does not reset the count.

**Finding classes (Risk Reviewer).** `must fix` requires a revision; `advisory` does not block the gate by itself.

## Closing a stage

`python3 -m gates.close <closing gate> <root>` (gates/close.py) is the only way a stage is called closed. It reads the recorded verdicts and exits 0 only if the closing gate, every gate it depends on and G0 are PASS with inputs still current, and no packet is sent but unanswered or captured but not promoted. A FAIL record, a missing record or a changed input exits 1. Closing gates: Stage 1 G1, Stage 2 G2, Stage 2F G2F, Stage 3 G3, Stage 4 G4d, Stage 5 G5 then G6. Each verdict is also written once under `artifacts/gates/close/`.

## Structured receipt step and owner approvals (slimming review, 2026-11-29)

- **Receipt first.** The owning role writes the stage receipt JSON (Stage 1 `stage1_decision.json`, Stage 2 `stage2_framing.json`, Stage 3 `stage3_locked_design.json` and `stage3_grok_design.json`, Stage 4 `stage4_validation_status.json`, Stage 5 `stage5_interpretation_status.json` and `stage5_claims.json`). `python3 -m gates.receipt render <root> --stage N` writes the readable view `docs/receipts/<name>.md` from the receipt bytes; `python3 -m gates.receipt check <root> --stage N` prints the owner card (bytes and sha256 from the files) and checks: receipt present, strict JSON, the fields the gates read, the R receipt checks, and view == render(receipt).
- **Lock and approval tools refuse without it.** `gates.stakeholder lock` (Stages 1-2) and `gates.approval approve` (Stage 5, and an optional Stage 3 approval when one is given) run that check, require `--expect-sha256` from the card (a shortened, typed or stale hash is refused), and store the precheck in the lock/approval record. G1, G2, G3, G5 and G6 fail if the stored precheck is missing, FAIL, or no longer matches the current receipt and view.
- **Stage 1-2 lock.** Captures carry seconds. The lock capture must be strictly later than every capture it relies on (a tie fails).
- **Stage 5 approvals (and an optional Stage 3 approval).** `python3 -m gates.approval capture` stores the owner's exact words under `captures/stage<N>_owner/`. G5/G6 (and G3 when an optional Stage 3 approval is present) add: owner capture, approval text in it, plain approval words (refusal, negated or conditional text never approves), seconds-precision time equal to the capture, strictly later than the previous stage (R run_state completion of framing / execution; Stage 3 also after the Stage 2 owner lock) and not in the future. The older exact-hash checks are unchanged.
- **Number trace (G1 Stakeholder numbers, G2 threshold).** Clock times such as 9:41 are not quantities; the brief side (and owner-authorised quotes) is read with spelled numbers, so "twelve" traces 12 and "ten" traces 10. An invented number is still untraced, and wait-trigger numbers placed in the threshold still FAIL G2.
- **G2F terms.** A question lists every framing term in `terms` with its confirmation and a boolean `meaning_holds` on partly or no terms. A changed meaning returns to Stage 2. A term weaker than its question needs an owner_decision (or the question's feasibility is set to its weakest term). A partly/no term needs an owner_decision unless its limit is within the conditional 2F ruling the owner gave at the Stage 2 lock (rc5).
- **"Strictly later than the previous stage" (Lead ruling 2026-11-29).** The previous-stage time is taken in this order. Stage 3 approval: the R `framing` completion time and the Stage 2 owner-lock capture time, whichever is later; when no R framing completion is recorded, the Stage 2 owner-lock time alone. Stage 5 approval: the R `execution` completion time when recorded, else the time of a valid Stage 4 technical lock (the earlier fallback to the Stage 3 approval is removed, FIX_PLAN_v01 item 5); with neither, the approval FAILs. The approval must be strictly after that time. Separately, a Stage 5 approval may carry the same second as the R `finish` completion (the existing finish-order rule allows equality); it may never be earlier.

## Stage 3 lock precheck, design version and Stage 4 tooling (slimming review round 2, 2026-11-29)

- **Lock precheck before any Stage 3 card (change 9, owner rule: no lock card until the next stage's entry gates pass on the exact files).** `python3 -m gates.lockprecheck <root>` runs the real G4a and G4b gate functions on a scratch mirror of the exact locked fixtures: each implementation's fixture output is the fixture's own worked answer, and each reconciliation output is a locked worked answer that carries the output's keys and tolerance fields. Every G4a/G4b check must PASS except three that cannot hold before the lock and are named in the record (G3 PASS, the Stage 4 snapshot binding, and the recorded G4a in G4b). A gate that crashes on the fixtures (for example on a bare-number tolerance) is a FAIL. The record is written once under `artifacts/stage3/lockprecheck/` and binds both design files and every fixture input and worked answer. `gates.techlock lock --stage 3` refuses, and G3 FAILs, unless that record is a PASS on the current files made no later than the Stage 3 technical lock (there is no routine Stage 3 owner card; if an optional owner approval is given, `gates.receipt check --stage 3` and `gates.approval approve --stage 3` also refuse without it, and the record must be no later than that approval). G3's existing next-stage entry check stays.
- **Assembled design names the locked version (change 8, case02 FR-01).** G3K, and again G3, read every assembled design file (the locked design's deliverables and stage records, the review subjects listed in `stage3_grok_design.json`, and both design receipts) and FAIL when a versioned `docs/stage3/..._vNN` path named inside them is not the locked design version (fixture paths: the fixture version). A path may name an older version only with an explicit marker right before it (`history: <path>`, `historical: <path>`, `superseded: <path>`, `[historical] <path>`); the word anywhere else on the line does not exempt it (rc2 review M8). The case02 A7 file-name check stays and now also runs at G3K.
- **Versioned test reports (change 15a).** `python3 -m gates.versioned_reports <root> --receipt <methodology receipt> --out <new receipt>` produces the reports m_validation requires (fixtures:R-A, fixtures:R-B, replay, reconciliation, and metamorphic:<id>:R-A/R-B for every applicable relation: 20 reports with eight relations). Each test is run on recorded evidence (the current G4a/G4b records, the methodology receipt's replay and metamorphic rows) and binds the locked validation components by sha256; a failing test is written as FAIL. Reports and the new receipt are write-once; the owning role then cites the new receipt in `stage4_validation_status.json`.
- **Packet-kind completeness before send (change 15b, ACC002).** G0 checks every Stage 4 packet for its kind (`KIND:` line, else from the role). A build packet (SQL Analyst, Analyst R-A, Analyst R-B) carries each section in the locked `packet_requirements` as a field holding the locked value (OUTPUT_RULES, CHECKPOINT_OUTPUT_RULES, CHECKPOINTS, RECEIPT_DEPENDENCIES as one fenced JSON block equal to the locked design; ACCEPTED_CODE as current `- <path> sha256=` lines including the builder's locked components) and no peer or comparison output. A review packet asks for must fix / advisory findings. Run `python3 -m gates.packet_kind check <root> <packet>` before sending; `packet promote` refuses an incomplete packet because G0 FAILs.
- **Stale FAIL receipts (change 15c).** G4d FAILs while a FAIL receipt in a Stage 4 receipt folder (the folders of the cited evidence receipts, their other-version siblings, and older `stage4_validation_status*.json` files) is neither cited by the Stage 4 receipt nor superseded. `python3 -m gates.stage4_receipts supersede <root> --old <FAIL receipt> --new <cited PASS receipt> --reason "<why>"` records the supersession in `artifacts/stage4/receipt_supersessions.json` (both files bound by sha256; the old file is kept). `python3 -m gates.stage4_receipts list <root>` shows what is stale.

## FIX_PLAN_v01 changes (release candidate rc1)

| Item | Module | What it checks or does | Tests |
|---|---|---|---|
| 1 Readiness and full prelock | `readiness` (`python3 -m gates.readiness <root> --stage 3\|4 --phase <phase>`) | One shared check set for G3, `receipt check --stage 3` and `lockprecheck`. Each check is PASS, FAIL or PENDING, with the phase at which it becomes due (first_send < intake < first_candidate < final_review < prelock < lock). Malformed existing evidence FAILs at once. Nothing may be PENDING at prelock. | `test_fix_v01_item1_readiness.py` |
| 2 Clerical runner | `handoff` (request / prepare / send-record / intake / close / resume) | Ledger prefix (count and hash) checked before any write. Parent lines are auto-named. Idempotency key (run, packet, operation, input hashes). Journaled steps, resumable after any interruption. Readiness runs after every intake. | `test_fix_v01_item2_handoff.py` |
| 3 END_REPLY binding | `reply_binding` | The renderer adds `SEND_ID` and one nonce. A reply ends with `ANSWERED <packet id>`, then `END_REPLY <send id> <nonce>`. G0, R methodology and the runner share one end-marker rule. Missing, wrong, reused or trailing markers are refused. | `test_fix_v01_item3_end_reply.py` |
| 4 Package and severity | `package`, `check_contract`, `severity` | Manifest of the Stage 3 dependency closure. Reference lint (historical lines and leading SQL headers allowed). No labels in decision outputs. Changed operative SQL needs a G3S rerun. Check contract: producers exist, scope stated, no overbroad stop. Severity classes and one repair matrix per batch, with every dependent rechecked. | `test_fix_v01_item4_package.py` |
| 5 Lock split | `techlock`, `feasibility_ruling`, `approval` | The owner locks Stages 1, 2 and 5. The Gate Runner locks Stages 3 and 4 with `python3 -m gates.techlock lock`, only when readiness PASSes at prelock. The receipt is write-once, has a history copy and a ledger line, and binds subjects, reviews, attempts, close records, the lock precheck and the readiness record. G3 requires the Stage 3 lock. G4a/G4b check it. G5P, G5 and G6 require the Stage 4 lock. A Stage 3 owner approval is optional and, if present, fully validated. Stage 5 timing: the R completion, or else the Stage 4 lock (the fallback to the Stage 3 approval is removed). G2F: a conditional owner ruling captured at the Stage 2 lock lets limits within his stated conditions proceed; anything outside them needs his decision. | `test_fix_v01_item5_lock_split.py` |
| 6 Decision fit | `decision_fit` | Stage 3: every design choice links to the locked framing or an owner capture; interpretation-sensitive choices name a fixture. Stage 4 (G4c): no suppressed owner hold. The G4c review states `decision_fit` {rule_ids, same_rule, holds_exposed, triggered_rows}. A failure blocks the Stage 4 lock. | `test_fix_v01_item6_decision_fit.py` |
| 7 Preflight | `handoff.preflight`, `sql_preflight`, `derivability` | Packets: root-relative, fresh, writable outputs; no protected or trap folder (refusals list no file names); required attachments; current versions only. SQL: pinned SELECT-only rules plus engine errors on a names-only synthetic schema. `MISSING INPUT:` is also read in bullet form. Check-contract fixture-only negatives. | `test_fix_v01_item7_preflight.py` |

## Review fixes (release candidate rc2)

| Finding | Module | What changed | Tests |
|---|---|---|---|
| B1 Stage 2F conditions | `feasibility_ruling`, `stage_gates.g2f`, `approval` | A term proceeds without escalation only when it lies within the owner's stated condition: a numeric `bound` {measure, max/min} checked on the measured value (rc7: a share/rate measurement is recorded as {count, of} and compared as a fraction of 1 with the owner's stated share), or the limit equal to the condition's limit in his words. Accepted levels must be words of his quote; the limit and bound must be in his capture. `owner_decision: stop` is honoured in every branch. An escalated decision needs an owner capture (`python3 -m gates.approval capture --stage 2F`), speaker owner, text in the capture, time equal to it, after the Stage 2 lock, not in the future. | `test_fix_v01_rc2_b1_feasibility.py` |
| B2 Technical lock predicates | `techlock`, `close`, `attempt` | The lock refuses unless each gate has a PASS attempt record and a PASS close (`close_check`, then `record_close` by the lock), G0 is PASS and current, the workflow pin is present, and a present Stage 3 owner approval is valid. The validator reads every bound close record and its verdict. | `test_fix_v01_rc2_b2b3_techlock.py` |
| B3 Receipt validation | `techlock.validate` | Readiness is recomputed at prelock (nothing pending, the recorded check names and counts equal), every readiness input is bound at its current hash, attempts and closes are re-checked, the Stage 3 lock-precheck record content is checked, run and pin identity. A complete forged bundle is refused. | `test_fix_v01_rc2_b2b3_techlock.py` |
| M4 Runner resume | `handoff` | One transition at a time (exclusive lock). Resume rechecks the ledger (only this transaction's own line may follow its prefix) and re-runs every predicate step (preflight, G0, readiness). Attachment hashes are part of the send-record key. A failed intake is logged, never marked done; an identical retry stops again. | `test_fix_v01_rc2_m4_runner_resume.py` |
| M5 Hold exposure | `decision_fit` | The exact set of triggered hold ids is computed per implementation (each hold's `trigger` {field, value}; one hold may omit it); implementations must agree and the review must expose exactly that set. A configured column missing from an output FAILs. | `test_fix_v01_rc2_m5_hold_exposure.py` |
| M6 Check contract | `check_contract`, `sql_preflight.output_columns`, `decision_fit` | Stops carry a machine `when` {column, op, value}; the reach is computed on the fixture inputs and must equal `hits_fixtures` and miss every fixture expected to complete. SQL producers must return the declared columns (engine, names-only schema); every G3S gate is covered. Negatives: the named fixture must hold the case; `not_applicable` is {reason, absent_columns} verified (lost/duplicated rows never; stop scope only without stops). Interpretation-sensitive choices give `fixture_row`, `action_column` and two or more `interpretations` with different actions, the chosen one in the worked answer. | `test_fix_v01_rc2_m6_check_contract.py` |
| M7 Repair loop | `severity`, `package`, `assembly` | Every `artifacts/stage3/repairs/*.json` runs in G3 and readiness. A recheck is a recheck result record {batch, reviewer, ruling, verdict PASS, checked [{path, sha256}]} produced by an answered packet of that reviewer. Changed SQL in a batch needs a G3S rerun. `python3 -m gates.assembly package <root>` writes the generated package manifest (views through `receipt.render`); G3 checks it equals a rebuild (due at prelock). | `test_fix_v01_rc2_m7_repair_loop.py` |
| M8 Reference lint | `package`, `stage_gates.assembled_version_checks` | Only an explicit marker right before a path makes it historical (plus the leading SQL authorship header). The closure starts from the receipts, G3S manifest, reviews, check contract and repair matrices. A dangling unversioned reference FAILs. | `test_fix_v01_rc2_m8_reference_lint.py` |
| M9 Pre-send | `handoff` | Protected folders are checked on the canonical path (symlinks). SQL attachments pass the SQL preflight; `send-record` revalidates packet and SQL preflight. The Stage 3 Risk Reviewer must attach the framing and the check contract. | `test_fix_v01_rc2_m9_presend.py` |
| m11 Phases and binding | `readiness`, `packet`, `handoff` | Check-contract and SQL-rerun checks are classified on their own evidence (a malformed contract FAILs at once). Every packet needs END_REPLY binding unless its answered index row is marked `pre_fix_history`. | `test_fix_v01_rc2_m11_phase_binding.py` |

## Review fixes (release candidate rc3)

| Finding | Module | What changed | Tests |
|---|---|---|---|
| NEW-1 Hold exposure | `decision_fit` | A hold trigger must name a configured rule or final action column and one of the hold values. A row holding a hold value that no trigger accounts for FAILs, and so does an empty exposure when any row is triggered. | `test_fix_v01_rc3_new1_hold_exposure.py` |
| NEW-2 / m11 Pre-fix history | `reply_binding`, `packet`, `handoff pin-fix` | (rc3 refused the flag in any bound run; rc5 lets the ledger proof decide, see rc5 migration.) It exempts a packet only with ledger proof: a line naming the packet before the line of the read-only fix pin (`artifacts/handoff/reply_binding_fix_pin.json`, written by the Gate Runner with `python3 -m gates.handoff pin-fix`). A timestamp alone is not proof. | `test_fix_v01_rc3_new2_pre_fix_proof.py` |
| B1 Clause and direction | `feasibility_ruling` | Accepted level words must stand in the clause of the owner's quote that names the term. A numeric bound must have the direction his words give ("at most" is `max`, "at least" is `min`). | `test_fix_v01_rc3_b1_clause_direction.py` |
| B3 / run identity | `techlock.validate`, `techlock.lock` | The validator reruns `close_check` for every gate and the lock precheck fixture exercise itself, derives the counted flag, and requires the recorded (gate, check) set to equal the rerun set. A caller-written `counted:false` or close verdict is ignored. A run is always required: the first lock declares it in `artifacts/handoff/state.json`, and every receipt must name that run. | `test_fix_v01_rc3_b3_revalidate.py` |
| M4 Resume | `handoff` | `promote` and `close` are rechecked on resume. A G0 FAIL on resume withdraws the promotion and blocks intake. | `test_fix_v01_rc3_m4_resume_promote_close.py` |
| M6 Verified by result | `check_contract`, `sql_preflight.run_on_fixture`, `decision_fit` | SQL producers run in memory on synthetic fixture tables (`fixtures/*.csv` only, never the snapshot) through `fixture_runs`, and must return the expected rows. There must be a run with rows and a run without. A stop's `when` must agree with its query. The stop reach is computed whatever the scope. Interpretation actions are derived from each reading's `rule` {column, op, value, then, else} on the worked-answer row, and a declared action must equal the derived one. | `test_fix_v01_rc3_m6_result_verified.py` |
| M7 Recheck provenance | `severity`, `packet.produced_hashes` | The reviewer's reply lists the recheck record as `- <path> sha256:<hex>`. That hash must be the record cited by the batch, so a record replaced after the reply is refused. | `test_fix_v01_rc3_m7_recheck_hash_bound.py` |
| M9 Output isolation | `handoff.preflight`, `send_record` | Every output directory must be absent or empty at prepare (a fresh directory per packet). (rc3 also refused at `send-record`; rc4 checks freshness at prepare only, see rc4 M9 timing.) | `test_fix_v01_rc3_m9_fresh_output_dir.py` |
| M10 Coherent docs | `docs/roles/parent.md`, `docs/stages.md` | The Parent asks the Gate Runner to rerun G3S. Stage 3 has no routine owner approval. The docs test fails on contradicting text. | `test_fix_v01_rc3_m10_contradictions.py` |
| minor G4b line | `readiness` | Stage 4 readiness lists "G4b PASS and current" once. | `test_fix_v01_rc3_g4b_readiness_unique.py` |

## Review fixes (release candidate rc4)

| Finding | Module | What changed | Tests |
|---|---|---|---|
| B1 bounds | `feasibility_ruling` | The phrase next to the number decides the bound key, longest phrase first: "no more than" / "not more than" / "at most" / "up to" are `max`; "less than" / "fewer than" / "under" / "below" are `max_exclusive` (the number itself is outside); "no less than" / "not less than" / "at least" are `min`; "more than" / "over" / "above" are `min_exclusive`. The bound's `measure` must be named in the owner's words (every distinctive word of the name in the limit or the term's clause). | `test_fix_v01_rc4_b1_bounds.py` |
| SQL exact values | `sql_preflight.canon_value`, `check_contract` | Fixture inputs keep their exact text (only an empty cell is NULL, only a canonical number is a number); results are compared exactly ("001" is not 1, edge spaces are kept, large integers do not collapse). An aggregate or count producer declares `aggregate: true` and passes with a zero-count run and a non-empty run with a different result; a stop is never an aggregate. | `test_fix_v01_rc4_sql_exact_and_aggregate.py` |
| M9 timing | `handoff.send_record` | Fresh output paths and an empty output directory are checked at prepare only. `send-record` runs after the delivery acknowledgement, so the child's files are accepted there; every other preflight check is re-run. | `test_fix_v01_rc4_m9_send_after_child_writes.py` |
| Docs | `docs/gates.md`, `docs/handoff.md`, `docs/stages.md` | G3 needs the Stage 3 technical lock and no routine owner approval of the design; the lock precheck is timed against the technical lock; the runner, not the Parent, keeps the index, the clerical ledger lines and supersession; the 2F owner touchpoint names the within-conditions exception. | `test_fix_v01_rc4_docs.py` |

## Review fixes (release candidate rc5)

| Finding | Module | What changed | Tests |
|---|---|---|---|
| SQL numeric spelling | `sql_preflight`, `check_contract` | "3.0" and "1.50" are numbers (trailing zeros are ordinary numeric spelling). Fixture input columns are typed per column like a database column: numeric only when every non-empty cell is a plain decimal number; one identifier such as "001" keeps the column as text (rc6: typed by column name across all tables of the run, see rc6). "001" is still not 1 and edge spaces are kept. | `test_fix_v01_rc5_sql_numeric_spelling.py` |
| B1 measure kind | `feasibility_ruling`, `stage_gates.g2f` | The bound's measure kind must match how the owner states the number: a share/rate measure needs a percentage (or his own share/rate word), a count measure a plain number. Measure words match their plural or singular. An invalid ruling no longer blocks G2F once the owner's escalated decision is captured in his words (or when no answer is partly/no); without that it still fails and escalates. | `test_fix_v01_rc5_b1_measure_kind.py` |
| NEW-2 migration | `packet` | `pre_fix_history` is decided by the ledger proof, not by the run's bound flag, so the first `prepare` after a migration keeps genuine pre-fix packets valid. A runner-prepared packet carries binding fields and never qualifies. | `test_fix_v01_rc5_pre_fix_migration.py` |
| M9 reservation | `handoff.preflight` | An output directory belongs to one live packet: `prepare` refuses a packet naming a directory that another live (not superseded) packet's EXPECTED OUTPUT names, and the same reservation check is re-run with the other packet checks when the send is recorded. (rc5 let the packet being superseded release its directory; rc6 reverses that, see rc6.) | `test_fix_v01_rc5_m9_output_reservation.py` |
| M6 code producers | `check_contract` | An R or Python producer gives `fixture_outputs` [{tables, output, expected, producer_sha256}]: the output it wrote on the fixture must equal the expected result exactly, carry the declared columns and come from the current producer hash (rc6: the hash covers its local code dependencies, see rc6); rows and no-rows runs (or the aggregate pair); a stop's `when` agrees with its output. Data-file producers keep the column check. | `test_fix_v01_rc5_m6_code_producer.py` |
| Docs | `docs/roles/parent.md`, `docs/gates.md` | Supersession goes through the runner (`prepare --supersedes`); the G2F terms bullet names the within-conditions exception. | `test_fix_v01_rc5_docs.py` |

## Review fixes (release candidate rc6)

| Finding | Module | What changed | Test |
|---|---|---|---|
| SQL join typing | `sql_preflight`, `check_contract` | rc5 typed each fixture table's columns separately, so a key that was a number in one table and text in another (because of one "001" there) no longer joined. rc6 types a column by its NAME across every fixture table of the run: numeric only when every non-empty cell under that name, in every table, is a plain decimal number. A run may also declare `text_columns` [names] to keep them as exact text. "001" is still not 1 and edge spaces are kept. (rc7 narrows the pooling to identifier-like columns, see rc7.) | `test_fix_v01_rc6_sql_join_typing.py` |
| B1 share/count both ways | `feasibility_ruling`, `stage_gates.g2f` | How the owner states the number decides the kind, both ways. A share/rate: a percentage (`10%`), a ratio (`3 out of 100`, `of every`, `in every`, `per`), or a decimal under 1 with a share/rate word (share, rate, ratio, percent, percentage, proportion, fraction). Then a count measure is refused. A plain number with no share/rate word is a count, and a share/rate measure is refused. A share/rate word with a plain number of 1 or more is ambiguous: the ruling is invalid and every partly/no limit escalates to the owner. | `test_fix_v01_rc6_b1_share_count.py` |
| M6 code dependencies | `check_contract` | `producer_sha256` covers the producer and every local file it runs as code: R `source()`, `sys.source()`, `parse(file = ...)`; Python imports that resolve to a project file; any `producer.helpers` list; recursively. Get the value with `python3 -m gates.check_contract closure <root> <producer> [helper ...]`. A dependency that cannot be resolved (a computed path, a missing file, a relative import with no file, `exec`, a dynamic import of a computed name, `parse(text = ...)` of computed code) fails the check. With no local dependency the value is the file's own sha256. | `test_fix_v01_rc6_m6_dependency_hash.py` |
| M9 superseded reservation | `handoff.preflight`, `handoff child-stopped` | A superseded packet keeps its output directories reserved until it is closed: its reply captured, or `python3 -m gates.handoff child-stopped <root> --packet-id OLD --reason TEXT --expect-ledger LINES:SHA256` recorded that its child is stopped (rc6 treated a superseded draft as closed; rc7 does not, see rc7). A replacement packet always uses a fresh directory, never the old one's. | `test_fix_v01_rc6_m9_superseded_reservation.py` |
| Docs | `docs/gates.md`, `docs/handoff.md`, role docs | The known-limits intro says which limits need forged records and which are deliberate restrictions that escalate; the role docs name the rc6 rules. | `test_fix_v01_rc6_docs.py` |

## Review fixes (release candidate rc7)

| Finding | Module | What changed | Test |
|---|---|---|---|
| SQL typing collision | `sql_preflight`, `check_contract` | (Superseded by rc8: no inference.) rc6 pooled every column name across tables, so a descriptive text column (`labels.value` = "red") turned another table's amounts (`orders.value`) into text. rc7 types each table's column on its own (rc5) and pools a name as text across tables only when some table holds it as an identifier-like MIXED column (plain numbers next to other text, such as "001" next to "1"), so id joins keep matching. `text_columns` and `numeric_columns` accept `table.column`; a declared numeric column must hold only plain numbers; a result mismatch names any numeric column typed as text by pooling. | `test_fix_v01_rc7_sql_typing.py` |
| B1 share scale | `feasibility_ruling` | (rc8 replaces the wording reader with a fixed grammar.) The owner's share is converted to a fraction of 1 (10% -> 0.10; 3 out of 100 -> 0.03; a decimal under 1 with a share word -> itself) and a share measurement is recorded as `{"count": n, "of": d}`, compared as n/d. A bare number for a share measure, or a malformed {count, of}, does not proceed (the limit escalates). Counts are unchanged. | `test_fix_v01_rc7_b1_share_scale.py` |
| M6 package and folder lookups | `check_contract` | (Superseded by rc8: folder-tree hash, parsing only warns.) Package `__init__.py` files are hashed; a module or relative path found both from the producer's folder and from the project root is hashed in both places; a computed dependency is accepted when `producer.helpers` lists the files it loads, and then every code file (.R, .Rmd, .py, .sql) under the producer's folder is hashed too. Without helpers a computed dependency still fails; a missing literal dependency always fails. | `test_fix_v01_rc7_m6_closure.py` |
| M9 superseded drafts | `handoff.packet_closed`, `handoff child-stopped` | A superseded draft is not closed (a packet is delivered before its send is recorded): it reserves its directories until `child-stopped` records that its child is stopped or never started, or its reply is captured. | `test_fix_v01_rc7_m9_draft_reservation.py` |
| Docs | `docs/gates.md`, `docs/handoff.md`, role docs | The known-limits intro states each limit's class and effect (rc6 said all non-forgery limits escalate). | `test_fix_v01_rc7_docs.py` |

## Review fixes (release candidate rc8)

rc8 replaces three heuristics (number words, type inference, dependency tracing) with explicit declarations that fail
closed.

| Finding | Module | What changed | Test |
|---|---|---|---|
| B1 fixed bound grammar | `feasibility_ruling` | rc7 read "3 out of a million" as a share but could not read "a million", so the bound fell back to 3 and 20 of 100 passed. rc8 reads the owner's bound with one fixed grammar: a comparator phrase from the supported list next to digits with an optional `%` (`10%`, `10`, `1,000`), or `N out of M` with both in digits. The limit holds exactly that one numeric expression. Anything else (a number word such as `a million`, `ten`, `half` or `dozen`; `percent` spelled out; `per`, `of every` or `in every` ratios; a second number; a number glued to letters such as `10k`) makes the ruling invalid, so every partly/no limit escalates to the owner and his captured decision governs. `10%` is the share 0.10 and `3 out of 100` the share 0.03; a plain number is a count or amount; a plain number next to a share word (share, rate, percent, ...) is ambiguous and invalid (rc6/rc7 read a decimal next to a share word as a share; rc8 does not). | `test_fix_v01_rc8_b1_fixed_grammar.py` |
| SQL declared types | `sql_preflight`, `check_contract` | No inference within or across tables: every fixture column is text unless the run declares it in `numeric_columns` as `"table.column"` (a bare name is refused; the column must exist in the run's tables and hold only plain numbers). Text is compared exactly ("001" is not "1", no trim). A query whose result on the fixture changes when the undeclared plain-number cells are read as numbers (a numeric comparison, range, `MIN`/`MAX`, numeric literal, or the same on a wrapped column such as `COALESCE(x, 0) > 10`) is refused, naming the columns: declare them or compare them as text. Equality reads the same both ways, so joins and text comparisons need no declaration. `text_columns` is still accepted and changes nothing. (rc9: equality agrees only while each number has one spelling; see rc9.) | `test_fix_v01_rc8_sql_declared_types.py` |
| M6 folder-tree hash | `check_contract` | `producer_sha256` is declared, not traced: the producer, every code file (.R, .Rmd, .py, .sql) under the producer's folder tree, every file in `producer.helpers`, and every code file under the contract's `helper_roots` folders (top-level `helper_roots` [folders] in `check_contract.json`). `source()`/import calls are parsed only to warn (a PASS check "code producer loads outside the hashed files (warning only)" lists a local file named outside the hashed set, a named file that does not exist, or a computed load); parsing never refuses. A stray or unfinished script in the folder only changes the hash. A producer in the project root is refused (put it in its own folder). (rc9: data files hashed too, and a named file outside the hashed set is refused; see rc9.) Get the value with `python3 -m gates.check_contract closure <root> <producer> [helper ...] [--helper-root DIR ...]`. | `test_fix_v01_rc8_m6_folder_hash.py` |
| Docs | `docs/gates.md`, role docs | The rc8 rules and known limits below; the role docs name the bound grammar, `numeric_columns` with `table.column`, and the folder-tree hash. | `test_fix_v01_rc8_docs.py` |

## Review fixes (release candidate rc9)

rc9 keeps the rc8 declarations and closes the gaps the v08 review found in them, failing closed again.

| Finding | Module | What changed | Test |
|---|---|---|---|
| SQL probe exactness | `sql_preflight` | rc8's numeric probe read text ids "1" and "1.0" as the same number, so a correct exact join was refused and `text_columns` could not help; and it rewrote every quoted number, so `LENGTH(code) = LENGTH('1.50')` was refused. rc9: a `text_columns` entry (`"table.column"`, or a bare name for every table holding it, and a column of the run) exempts a column where one number is spelled two ways in the run ("1" and "1.0"): that column is exact text (TEXT affinity) in both runs. On any other column the entry has no effect (equality agrees both ways there), so a quantity declared as text is still probed. The probe still reads every quoted plain number as a number (as in rc8); when that alone makes the difference for a quoted number SQLite writes differently (`'1.50'` becomes 1.5), a second probe rewrites only the quoted numbers SQLite writes back exactly (`'5'`, `'1.5'`, `'1.0'`), and if it agrees with the query as written and the query names no undeclared plain-number column, the run is not refused (the literal was used as text, as in `LENGTH('1.50')`); a query that names an undeclared plain-number column is still refused. A declared numeric column has NUMERIC affinity in both runs (`amount = '5'` matches 5). Undeclared text stays exact ("001" is not "1"). | `test_fix_v01_rc9_sql_probe_exactness.py` |
| M6 declared or refused | `check_contract` | rc8 hashed only code files under `helper_roots` (the role docs allowed data there), and an undeclared helper outside the producer's folder was only a warning. rc9: every file, code or data, under the producer's folder tree and under each helper root is hashed (dot folders, `__pycache__` and `.pyc` skipped). The producer, its declared helpers and the files they load by a literal `source()`/import are read, and any project file they name (by a literal `source()`/import or a literal path string) outside the hashed files makes the check fail until it is declared in `producer.helpers` or put under `helper_roots`. Files under `fixtures/` and `data/` are inputs and are not hashed. Only the producer and what it loads are read, so an unrelated draft in its folder never blocks it. Missing and computed loads stay warnings. | `test_fix_v01_rc9_m6_declared_or_refused.py` |
| Docs | `docs/gates.md`, role docs | The rc9 rules and known limits below; the SQL Analyst role names the `text_columns` exemption and quoted numbers, the Lead Designer role the full-folder hash and the refusal. | `test_fix_v01_rc9_docs.py` |

## Review fixes (release candidate rc10)

rc10 answers the v09 review by failing closed and simplifying; it adds no new inference.

| Finding | Module | What changed | Test |
|---|---|---|---|
| M6 computed paths | `check_contract` | rc9 only warned about a computed `source()`/import and did not see a data file read through a path built at run time, so an honest omission kept stale outputs accepted. rc10: any load or file read whose path is not a quoted literal (a computed `source()`/`sys.source()`, `parse(text = ...)`, `exec`/`runpy`, a dynamic import, or a usual file-reading call such as `open`, `pandas.read_*`, `numpy.load*`, `Path(...).read_text()`, `read.csv`, `readLines`, `readRDS`, `fread`, `read_csv`, `fromJSON`, `read_yaml`) in the producer, its helpers or the files they load literally makes the check fail unless the producer declares `producer.reads`: every file or folder the path can reach, hashed (data tables under `fixtures/` and `data/` excepted). Writes (`open(path, "w")`, `write.csv`, `file(path, "w")`) are not reads. Only missing files remain warnings. `closure` takes `--reads PATH`. | `test_fix_v01_rc10_m6_fail_closed.py` |
| M6 input folders | `check_contract` | rc9 exempted every file under `fixtures/` and `data/`. rc10: only data tables there (.csv, .tsv, .sqlite, .sqlite3, .db, .parquet) are inputs; code or config (`source("fixtures/helpers.R")`, `fixtures/limits.json`, `data/rules.yaml`) that the producer names or loads is refused until listed in `producer.helpers`, which hashes it. | `test_fix_v01_rc10_m6_fail_closed.py` |
| SQL per column | `sql_preflight` | rc9 pooled the spellings of every undeclared column, so a quantity listed in `text_columns` became exact text when an unrelated column held "5.0". rc10: a `text_columns` entry takes effect only through a collision among declared text columns (the column itself, or both sides of an exact join); an undeclared column never exempts it. | `test_fix_v01_rc10_sql_declared_per_column.py` |
| SQL names and case | `sql_preflight` | rc9 matched the column names a query uses case-sensitively in the forgiveness check (`AMOUNT >= '1.50'` was forgiven), and declarations had to match the header's case. rc10: names are matched without regard to case everywhere in the SQL checks, as SQLite matches them. | `test_fix_v01_rc10_sql_declared_per_column.py` |
| SQL text functions | `sql_preflight` | rc9 refused `SELECT id ... WHERE LENGTH(code) = LENGTH('1.50')` whenever a numeric-looking id was named, and no declaration fixed it. rc10: a text function (fixed list: `LENGTH`, `SUBSTR`, `SUBSTRING`, `INSTR`, `REPLACE`, `UPPER`, `LOWER`, `TRIM`, `LTRIM`, `RTRIM`, `PRINTF`, `FORMAT`, `HEX`, `QUOTE`, `UNICODE`, `LIKE()`, `GLOB()`, ...) on an undeclared plain-number column is refused with a message to declare it in `text_columns` or `numeric_columns`; a declared text column does not block forgiving a quoted number used as text, and that forgiveness now applies only when every such literal (`'1.50'`) is an argument of a text function (a comparison with `'1.50'` is never forgiven); a declared text column mentioned only inside text functions is exact text in both runs. The v09 example passes once `c.id` is declared in `text_columns`. | `test_fix_v01_rc10_sql_declared_per_column.py` |
| Docs | `docs/gates.md`, role docs | The rc10 rules and known limits below; the rc9 wording "even when the string is only a comment" corrected (a `#` comment is ignored); an unused path string refusing until declared is documented as by design. | `test_fix_v01_rc10_docs.py` |

## Known limits (rc5)

Superseded by the rc6 list below (the rc5 entries are kept there, with the intro corrected).

## Known limits (rc6)

Superseded by the rc7 list below; the rc6 intro called every non-forgery limit a restriction that escalates, which was not
accurate for the dependency and typing limits.

## Known limits (rc7)

Superseded by the rc8 list below. rc7 said unrecognised bound wording always escalates, but "3 out of a million" was read
with a wrong scale; and its typing and dependency limits relied on name pooling and call tracing, which rc8 removes.

## Known limits (rc8)

Superseded by the rc9 list below.

These are logged, not fixed. Each entry says its class and what happens:
- forged records (class b, adversarial only): recorded code-producer outputs; ledger forgery;
- deliberate restrictions, which fail closed and never pass a wrong result: owner wording outside the fixed bound grammar
  and bare measure names make the 2F ruling invalid, so the limit escalates to the owner, whose captured decision then
  governs; a SQL query that reads undeclared text as numbers is refused; a code producer in the project root is refused;
- declaration duties (class b, a misdeclaration): a code file loaded from outside the producer's folder tree that is
  neither in `producer.helpers` nor under `helper_roots`; a data file a producer reads (not code), unless listed in
  `producer.helpers`; a numeric SQL column that is not declared in `numeric_columns`.
- **Recorded code-producer outputs.** G3 does not run R or Python itself; it compares the output a code producer recorded on
  the fixture (bound to the producer's hash) with the expected result. A hand-written output would be a forged record.
  The producer's real behaviour is also tested where it runs: G4a (fixtures with worked answers) and G4b (independent
  R-A / R-B / SQL reconciliation).
- **Ledger forgery.** `pre_fix_history` proof is ledger order (a line naming the packet before the fix-pin line). Someone
  who rewrites the run ledger by hand could invent that order; the ledger is not independently authenticated.
- **Fixed bound grammar.** The 2F bound reader accepts only a supported comparator phrase next to digits with an optional
  `%`, or `N out of M` in digits, as the one numeric expression of the limit. Other wording (number words, `percent`
  spelled out, other ratio forms, a second number) makes the ruling invalid, so every partly/no limit escalates to the
  owner, whose captured decision then governs. Nothing outside the grammar is guessed.
- **Bare measure names.** A bound measure with no distinctive word (for example just `count`) is invalid; name what is
  counted (`missing_customers`, `row_count`).
- **Undeclared numeric SQL columns.** Every fixture column is text unless declared. A query whose fixture result changes
  when undeclared plain-number cells are read as numbers is refused. When the fixture does not show a difference, the
  result on that fixture is the same either way, so that run's verdict is unaffected; a fixture meant to test a numeric
  rule should hold values where text and number order differ (for example 5 and 20).
- **Code outside the hashed locations.** The hash covers the producer's folder tree, `producer.helpers` and
  `helper_roots`. A file loaded from elsewhere that is not declared is not hashed, so an edit to it does not make the
  recorded outputs stale. A literal `source()`/import that names such a file is reported as a warning; a computed load
  is reported as a warning too. Declaring the file is the role's duty.

(The rc4 known limits on non-SQL producers and pre-fix migration are fixed in rc5; the rc4 list is in the rc4 report.)

## Known limits (rc9)

Superseded by the rc10 list below.

These are logged, not fixed. Each entry says its class and what happens:
- forged records (class b, adversarial only): recorded code-producer outputs; ledger forgery (as in rc8);
- deliberate restrictions, which fail closed and never pass a wrong result: owner wording outside the fixed bound grammar
  and bare measure names make the 2F ruling invalid, so the limit escalates to the owner, whose captured decision then
  governs; a SQL query that reads undeclared text as numbers is refused; undeclared columns spelling one number two ways
  ("1", "1.0") are refused when the query's result depends on it, until they are listed in `text_columns`; a text
  function on an undeclared cell spelled with trailing zeros ("1.50") is refused (the probe reads it as 1.5); a code
  producer in the project root is refused; a literal reference to a project file outside the hashed files is refused until
  declared, even when the string is an unused name or a docstring (rc10 wording fix: a `#` comment is ignored);
- residual gaps (stated plainly; deliberate concealment is class b, an honest slip here is not caught by the gate):
  a file loaded or read through a path built at run time, outside the producer's folder tree and `helper_roots`, and not
  in `producer.helpers` (a computed `source()`/import is warned about; a computed data path is not); a quantity column
  listed in `text_columns` whose fixture spells one of its numbers two ways ("5" and "5.0") is exact text and not probed.
- **Recorded code-producer outputs** and **Ledger forgery**: unchanged from rc8.
- **Fixed bound grammar** and **Bare measure names**: unchanged from rc8.
- **Undeclared numeric SQL columns.** Every fixture column is text unless declared in `numeric_columns`. A query whose
  fixture result changes when undeclared plain-number cells are read as numbers is refused. When the fixture does not
  show a difference, the result on that fixture is the same either way, so that run's verdict is unaffected; a fixture
  meant to test a numeric rule should hold values where text and number order differ (for example 5 and 20).
- **Two spellings of one number.** `text_columns` takes effect only on a column where one number is spelled two ways in
  the run, and makes it exact text in both runs; elsewhere it has no effect, so it cannot silence a numeric comparison on
  a quantity whose numbers each have one spelling.
- **Code or data outside the hashed locations.** The hash covers every file under the producer's folder tree and
  `helper_roots`, plus `producer.helpers`. A file named literally outside them is refused until declared; a file reached
  only through a computed path is not seen (warning for computed code loads).

(The rc4 known limits on non-SQL producers and pre-fix migration are fixed in rc5; the rc4 list is in the rc4 report.)

## Known limits (rc10)

Superseded by the rc11 list below.

These are logged, not fixed. Each entry says its class and what happens:
- forged records (class b, adversarial only): recorded code-producer outputs; ledger forgery (as in rc8); a deliberately
  false `producer.reads`, `text_columns` or `numeric_columns` declaration;
- declared fail-closed refusals, each with a message naming the fix (not a wrong result): owner wording outside the fixed
  bound grammar and bare measure names (escalate to the owner); a SQL query that reads undeclared text as numbers; two
  spellings of one number until both columns are listed in `text_columns`; a text function on an undeclared plain-number
  column until it is declared; a quoted number with trailing zeros (`'1.50'`) outside a text function; a code producer in
  the project root; a literal reference to a project file outside the hashed files, including an unused path string or
  docstring (by design: declare it or delete it; a `#` comment is ignored); a load or file read through a path built at
  run time until `producer.reads` is declared; code or config under `fixtures/` or `data/` until it is listed in
  `producer.helpers`;
- residual gaps (stated plainly): the gate cannot follow a path built at run time, so `producer.reads` is the role's
  statement of where it goes, and an honest `producer.reads` that misses a file the path reaches is not caught; file
  reads through a call outside the fixed list of reading functions are not seen as reads (a literal path string in them
  still is); a column listed in `text_columns` that is really a quantity is exact text only where it shares a spelling
  with another declared text column or is used only inside text functions; elsewhere it is still probed.

## Review fixes (release candidate rc11)

rc11 answers the v10 review by changing the approach: the gate observes what a code producer reads instead of guessing
from its text, and SQL text use is decided by declarations instead of by values.

| Finding | Module | What changed | Test |
|---|---|---|---|
| M6 runtime tracing | `check_contract`, `producer_trace` | rc10 guessed reads from the producer's text with fixed lists of reading functions: any `producer.reads` silenced every computed-path check (A1), reads written another way were missed (A2), a lookup under `fixtures/` was an unhashed input (A3), and a computed write was refused. rc11: for each fixture run the gate runs the producer (`.py` with Python, `.R` with Rscript; working directory the project root; `GATE_TABLES`, `GATE_TABLE_<name>`, `GATE_OUTPUT`, `GATE_ROOT` in the environment) under OS-level file tracing (`strace -f` on `open`, `openat`, `openat2`, with descriptor decoding). Every project file it opened for reading (code, config and data, input tables too) is hashed together with the static files (producer folder tree, `producer.helpers`, `helper_roots`, `producer.reads`); the hash is recomputed at gate time, so editing any file it read makes the recorded output stale. A read outside the producer's folder, `helper_roots`, `fixtures/`, `data/`, `producer.helpers` and `producer.reads` is refused. Opens for writing only, failed opens and directories are not reads; system, library, interpreter and temporary paths (outside the project) and dot folders, `__pycache__`, `.pyc` and package libraries inside it are ignored. The output of the gate's run must equal the recorded output. Tracing unavailable, a run that fails or a timeout: refused. The fixed read-function lists and `computed_paths` are removed; literal and computed references are advisory hints only. New command `trace-run` prints the `producer_sha256` to record. | `test_fix_v01_rc11_m6_traced.py` |
| SQL text use | `sql_preflight` | rc10 let a declaration take effect through a spelling collision pooled across declared columns, so a quantity wrongly declared text was compared as text (A4); refused a declared text column used in the output and a text function (A5); and refused a pure literal expression (A6). rc11: a column in `text_columns` is exact text by its own declaration, per column, never pooled. It may be used only as text: output, `=` / `IN` / `IS` / joins with other text, `LIKE`/`GLOB`, `||` and text functions. An ordering comparison (`<`, `>`, `<=`, `>=`, `BETWEEN`), arithmetic, a numeric aggregate or function (`SUM`, `AVG`, `MIN`, `MAX`, `TOTAL`, `ABS`, `ROUND`, ...), `CAST` to a number, or a numeric `printf`/`format` on it is refused with "declared as text but used as a number; declare it numeric", also through parentheses, `COALESCE`-like wrappers, `CASE` results and select-list aliases. In the numeric probe a quoted number is rewritten only where it is compared or combined with an undeclared column (comparison, arithmetic, `IN` list, `BETWEEN`, `CASE` operand); pure literal expressions and literals next to declared columns stay as written. The rc9/rc10 literal forgiveness is removed. | `test_fix_v01_rc11_sql_text_use.py` |
| Docs | `docs/gates.md`, role docs | The rc11 rules and known limits below; the Lead Designer role names tracing, `trace-run` and the run convention, the SQL Analyst role the text-use rule, the Gate Runner role tracing at gate time. | `test_fix_v01_rc11_docs.py` |

## Known limits (rc11)

Superseded by the rc12 list below.

These are logged, not fixed. Each entry says its class and what happens:

- declared fail-closed refusals (each with a fix message, not a wrong result): file tracing unavailable at gate time
  (`strace` missing or not permitted); a producer that is not a `.py` or `.R` script, fails, or runs longer than 300 s
  on a fixture run; a read outside the producer's folder, `helper_roots`, `fixtures/` and `data/` until it is declared
  in `producer.reads` or `producer.helpers`; a gate run whose output differs from the recorded output (a producer must
  be deterministic on its fixtures); a declared text column used as a number; a join of a declared text column with an
  undeclared column of plain numbers until both sides are declared; a text function on an undeclared plain-number
  column until it is declared; a query that reads undeclared text as numbers; a code producer in the project root;
- residual gaps (stated plainly): tracing sees only what the producer opens on the fixture runs, so a file read only
  on a branch the fixtures never take is neither hashed nor checked; files outside the project root (a home-directory
  config, a network or database connection) are treated as system paths and ignored; inside the project, dot folders,
  `__pycache__`, `.pyc` files and package libraries (`site-packages`, `renv/library`) are ignored. The SQL text-use rule
  reads the query's tokens: it follows parentheses, `COALESCE`-like wrappers, `CASE` results and select-list aliases,
  but not a CTE column list (`WITH w(a) AS ...`) or an implicit truth test (`WHERE code`); `=` and `IN` on a declared
  text column compare exact text by declaration, so a quantity declared text matches only identical spellings there.

## Review fixes (release candidate rc12)

rc12 answers the v11 review with the owner's decisions: declarations are checked against the column's own values, the
SQL check reads the query as a tree instead of token patterns, and tracing covers dot folders and literal paths.

| Fix | Module | What changed | Tests |
|---|---|---|---|
| SQL declaration value check | `sql_preflight` | A `text_columns` declaration is accepted only when that column's own fixture values (per column, never pooled) include a value that is not a plain number, or one number spelled two ways (`1` and `1.0`); otherwise the run is refused with "values look numeric; declare it numeric". A quantity can no longer be declared text, so `=` / `IN` on it (R1) and the CTE case (N2) are closed at the root. | `test_fix_v01_rc12_sql_tree.py` |
| SQL expression tree | `sql_tree`, `sql_preflight` | The query is parsed into a tree (SQLite SELECT grammar: `WITH`/`RECURSIVE`, compound selects, `VALUES`, joins, subqueries, `CASE`, `CAST`, `COLLATE`, window functions, row values). Every column resolves to its fixture-table origin through brackets, unary `+`, `COLLATE`, CTE column lists, subquery and select-list aliases and outer scopes; value-passing wrappers (`CASE` results, `COALESCE`-like functions, `MIN`/`MAX`, `CAST` as text, scalar subqueries) keep the origin. A column whose origin cannot be resolved, or a query the tree cannot read, is refused (fail closed). The text-use rule and the probe's literal rewriting (a quoted number is read as a number only where it is compared or combined with an undeclared column) run on the tree, so `(amount) < '9'` (N1) and `WITH w(a) AS (SELECT amount ...) SELECT a > 10` (N2) are caught. A declared text column used as a truth value (`WHERE code`) is a numeric use. | `test_fix_v01_rc12_sql_tree.py` |
| SQL text functions and message | `sql_tree`, `sql_preflight` | Each `printf`/`format` argument is judged by its own conversion (`%d %i %u %f %e %g %x %o` and `*` width or precision are numeric; `%s %q %Q %w %z %c` are text). `MIN`/`MAX` on a declared text column are allowed (lexical order is correct for text). The refusal reads "declared as text but used as a number; declare it numeric if it is a quantity; if it is a code, use it only as text (e.g. ...)" (N3). | `test_fix_v01_rc12_sql_tree.py` |
| M6 dot folders and exact outputs | `producer_trace`, `check_contract` | Dot folders and dot files inside the project are traced and hashed (static folder hash too); only `.git`, interpreter bytecode caches (`__pycache__`, `.pyc`) and package libraries are skipped. Every `producer.reads` entry is hashed, data tables included. The gate's run must reproduce the recorded output exactly as text. A check may declare `text_output_columns`; those output columns are compared exactly as text with the expected result (code and SQL producers) (N4). | `test_fix_v01_rc12_m6_dot_exact_literal.py` |
| M6 literal paths | `check_contract` | A project file named by a literal path (or literal `source()`/import) in the producer, its helpers or the code the traced runs loaded, that no traced run opened and that is not hashed, is refused until it is declared in `producer.reads` (hashed) or `producer.helpers` (R2). `trace-run` prints such files as UNSEEN. | `test_fix_v01_rc12_m6_dot_exact_literal.py` |
| Docs | `docs/gates.md`, role docs | The rc12 rules and known limits below; the Lead Designer role names dot folders, exact outputs, `text_output_columns` and literal paths; the SQL Analyst role the value check, the tree and the two repairs; the Gate Runner role the exact output comparison. | `test_fix_v01_rc12_docs.py` |

## Known limits (rc12)

Superseded by the rc13 list below.

These are logged, not fixed. Each entry says its class and what happens:

- declared fail-closed refusals (each with a fix message, not a wrong result): everything in the rc11 list; a text
  declaration on a column whose values look numeric (declare it numeric, or add a fixture value that shows it is a
  code); a column whose origin cannot be resolved or a query the type check cannot read (rewrite it as a plain SELECT);
  a literal project path no traced run opened (declare it in `producer.reads` or `producer.helpers`); a dot file read
  outside the allowed places (for example an R `.Rprofile` at the project root) until it is declared; a gate run whose
  output differs from the recorded output in any character;
- residual gaps (stated plainly): a path computed at run time on a branch the fixtures never take is neither hashed nor
  checked (mitigated by the fixture-coverage requirement: rows and no-rows runs, every stop and negative); files
  outside the project root (a home-directory config, a network or database connection) are ignored; inside the
  project, `.git`, bytecode caches and package libraries are ignored. A code column whose fixture values all look
  numeric must be declared numeric, so text functions see the number form (`1.50` is stored as 1.5) until a fixture
  value shows it is a code. An ordering comparison on a new text value built from a declared text column (`upper(code)
  > 'M'`, `code || '' > '10'`) compares text with text, as the database does in both readings; it is not refused.

## Review fixes (release candidate rc13)

rc13 answers the v12 review with the owner's decisions: explicit types, no inference. It is the final design round.

| Fix | Module | What changed | Tests |
|---|---|---|---|
| Explicit types | `sql_preflight`, `check_contract` | Every column of every fixture table a check uses (SQL and code producers) is declared in `numeric_columns` or `text_columns` (`"table.column"`, on the check for every run or on the run), and every output column in `numeric_output_columns` or `text_output_columns`. A missing declaration is refused ("columns without a declared type: ...; declare each in numeric_columns (quantities) or text_columns (identifiers, codes, labels)"). The rc12 value test on text declarations is removed, so a code such as `1.50` can be declared text and stays exact text (A5). The output comparison follows the declaration: text compares exactly, numeric by value (A6). The query runs once on the declared types with SQLite's own semantics; the rc8-rc12 probe of undeclared plain-number cells and its literal rewriting no longer apply, because no column is undeclared (A1). | `test_fix_v01_rc13_sql_explicit_types.py`, `test_fix_v01_rc13_m6_types_literals.py` |
| SQL rows, joins, types and repairs | `sql_tree`, `sql_preflight` | A row value on the left of `IN` is resolved column by column and matched by position with each list row, the subquery's columns or the table's columns; a width mismatch is refused (A1). A `USING` or `NATURAL` join shows each shared column once in `*`. A `CAST` type with brackets (`DECIMAL(10,2)`) is read. An ordering comparison or `BETWEEN` on a declared text column is a numeric use only against a number (a numeric literal, a numeric column, arithmetic, a numeric function or `CAST` to a numeric type); text against text (`code > 'M'`, `CAST(code AS TEXT) > '10'`) is text ordering and passes. A view or system table (`sqlite_master`) is refused with "materialise it as a fixture table"; a recursive CTE whose origins do not settle is refused. Every refusal names a concrete repair: a truth value is compared explicitly (`code <> ''`), a computed `printf` format is written as a literal, a numeric use is declared numeric (`numeric_columns`) or written as a text comparison (A4). | `test_fix_v01_rc13_sql_explicit_types.py` |
| M6 literal paths | `check_contract` | The literal-path scan follows statically discovered helpers recursively (a literal import or `source()` found in a scanned file is scanned too, whether or not a fixture run loaded it), and absolute paths inside the project are read like relative ones (A3). | `test_fix_v01_rc13_m6_types_literals.py` |
| Older tests | `gates/tests` | Tests from rc4-rc12 write out the declarations they left implicit (`fixture_project.run_typed` / `typed`: an undeclared input column was text and an undeclared output column was compared by value); tests of superseded behaviour assert the rc13 behaviour, each with an rc13 comment. | the changed test files |
| Docs | `docs/gates.md`, role docs | The rc13 rules and known limits below; the SQL Analyst and Lead Designer roles declare every column's type. | `test_fix_v01_rc13_docs.py` |

## Known limits (rc13)

Superseded by the rc14 list below.

These are logged, not fixed. Each entry says its class and what happens:

- declared fail-closed refusals (each with a fix message, not a wrong result): everything in the rc11 list; a column
  without a declared type (declare it numeric or text); a numeric declaration on a column holding a non-number (declare
  it text, or correct the cell); a column whose origin cannot be resolved or a query the type check cannot read (the
  message names the part to rewrite); a view or system table in a fixture check (materialise it as a fixture table); a
  literal project path no traced run opened (declare it in `producer.reads` or `producer.helpers`); a dot file read
  outside the allowed places (for example an R `.Rprofile` at the project root) until it is declared; a gate run whose
  output differs from the recorded output in any character;
- mis-declaration (stated plainly): an honest but wrong explicit type, such as a quantity declared text, is taken as
  declared; `amount = '5.0'` then compares text and a numeric use (`amount > 10`, `SUM(amount)`) is still refused. It is
  mitigated by the independent R-A/R-B builds and the SQL Analyst's independent query, which would also need to miss it;
- residual gaps (stated plainly): a path computed at run time on a branch the fixtures never take is neither hashed nor
  checked (mitigated by the fixture-coverage requirement: rows and no-rows runs, every stop and negative);
  mutable external inputs off the fixture path (files outside the project root, a home-directory config, a network or
  database connection, package behaviour) are not bound; inside the project, `.git`, bytecode caches and package libraries are
  ignored. The query runs with SQLite's own semantics on the declared types, as on the real database (for example unary
  `+` removes a column's affinity); the expected-result comparison judges the rows.

## Review fixes (release candidate rc14)

rc14 answers the v13 review and is the last build. Besides the v13 findings it adds a broad sweep: 97 ordinary SQLite
query shapes over typed fixtures must pass, 45 shapes that use a text column of number-like codes as a number must be
refused, and 20 Python and R read forms (relative and absolute paths, helpers that load helpers) are tried on a taken
branch, an untaken branch and declared.

| Fix | Module | What changed | Tests |
|---|---|---|---|
| SQL text against text | `sql_tree`, `sql_preflight` | An operand's own result type comes first: `CAST(x AS TEXT)`, `a \|\| b` and a text function (`upper`, `substr`, `date`, `printf`, ...) are text whatever their origins, so `code > CAST(amount AS TEXT)` is text ordering and passes (N2). A subquery operand is judged by what its first result column returns. The repair for a numeric use names the text forms of the other side (a quoted literal, a text column, `CAST(n AS TEXT)`). | `test_fix_v01_rc14_findings.py`, `test_fix_v01_rc14_sql_corpus.py` |
| SQL equality with a number column | `sql_tree` | Equality or `IN` between a declared text column and an operand SQLite gives NUMERIC affinity (a numeric-declared column, a `CAST` to a numeric type, a scalar subquery returning one) reads the text as a number (`'010' = 10`) and is refused. A literal number, arithmetic or a function has no affinity and compares as text, so `code = 10` stays a text comparison. | `test_fix_v01_rc14_findings.py`, `test_fix_v01_rc14_sql_corpus.py` |
| SQL rows and joins | `sql_tree` | A row value compared with a scalar subquery is matched column by column with the subquery's columns (N3). A parenthesised join with an alias keeps the `USING`/`NATURAL` coalescing of its `*` (N4). | `test_fix_v01_rc14_findings.py`, `test_fix_v01_rc14_sql_corpus.py` |
| SELECT-only lint | `sql_select_only` | A forbidden word gets a repair: if it is a column or table name, "write it in double quotes". (rc15 allows `replace()`, see rc15.) | `test_fix_v01_rc14_findings.py` |
| M6 helpers and joined literals | `check_contract` | Every code file named by a literal path, absolute or relative (`source('/project/x.R')`, `runpy.run_path(...)`, `exec(open(...).read())`), is scanned as a helper, so its own literal dependencies are found (N1). A path joined from literal parts only (`os.path.join('shared', 'limits.txt')`, `file.path(...)`) counts as a literal path. Writes are not reads: a project file the traced runs only opened for writing (a log) is not a literal-path refusal. | `test_fix_v01_rc14_findings.py`, `test_fix_v01_rc14_read_sweep.py` |
| M6 every table declared | `check_contract` | Every data table (`.csv`, `.tsv`, `.parquet`, database file) the traced producer reads must be one of the run's tables, read through `GATE_TABLE_<name>`, so its columns are declared and typed; a table read directly (a lookup under `fixtures/` or `data/`, or anywhere in the project) is refused with that repair. | `test_fix_v01_rc14_findings.py` |
| Cosmetic | `sql_preflight` | The superseded rc8-rc12 numeric probe and its helpers, constants and comments are removed (nothing on the rc13 path called them); three older unit tests of those helpers are removed with an rc14 note. | the changed test files |
| Docs | `docs/gates.md`, role docs | The rc14 rules and known limits below; the Lead Designer reads every table through the run's tables. | `test_fix_v01_rc14_docs.py` |

## Known limits (rc14)

Superseded by the rc15 list below.

These are logged, not fixed. Each entry says its class and what happens:

- declared fail-closed refusals (each with a repair, not a wrong result): everything in the rc13 list; a data table the
  producer reads that is not one of the run's tables (add it to the run's tables and declare its columns); equality or
  `IN` between a declared text column and a number column (declare the column numeric, or turn the number into text);
- structural limits (stated plainly; outside what a gate can decide from the project alone):
  - 4b, a path computed at run time on a branch the fixtures never take: it is neither hashed nor checked. Mitigated by
    the fixture-coverage requirement (rows and no-rows runs, every stop and negative); a literal path, a path joined from
    literal parts and a literally named helper on such a branch are refused;
  - 4c (A2), an honest but wrong explicit type (for example a quantity declared text): the gate takes the declaration as
    written. Mitigated by the independent R-A/R-B builds and the SQL Analyst's independent query, which would all need
    to share the same misreading. Planned mitigation (future work, not built): a locked, trusted data dictionary,
    maintained by the workflow's Data Dictionary role, as the type source; the gate would then compare each declaration
    with the dictionary instead of trusting it;
  - 4d, mutable external inputs off the fixture path (files outside the project root, a home-directory config, a network
    or database connection, package behaviour): not bound; the gate's run binds only what the fixture runs read inside
    the project;
- residual gaps (stated plainly): inside the project, `.git`, bytecode caches and package libraries are ignored; the
  query runs with SQLite's own semantics on the declared types, as on the real database; the expected-result comparison
  judges the rows.

## Review fixes (release candidate rc15)

rc15 answers the v14 review. Its rule is fail closed: where a fix could either widen what a gate understands or refuse
what it does not understand, it refuses. No check is loosened except to fix a named wrongful refusal (A3, A4), and each
such fix has a test proving the wrong-result twin is still refused. The SQL corpus grows to 133 shapes that must pass and
65 text-as-number shapes that must be refused (every place a subquery can stand on each side of a comparison, compound
selects, `USING`/`NATURAL`, redundant brackets), plus 6 `SELECT *` comparison subqueries that must be refused.

| Fix | Module | What changed | Tests |
|---|---|---|---|
| A1 every branch | `sql_tree` | A compound subquery (`UNION`, `UNION ALL`, `INTERSECT`, `EXCEPT`, `VALUES` rows) is judged on every branch: if any branch puts a number against a text column, the comparison is refused (rc14 judged the first branch only). A number computed in a CTE or subquery (arithmetic, a numeric `CAST`, a number function) counts as a number. | `test_fix_v01_rc15_findings.py`, `test_fix_v01_rc15_sql_corpus.py` |
| A2 `SELECT *` and join keys | `sql_tree`, `sql_preflight` | `SELECT *` inside a subquery used in a comparison, `BETWEEN`, `IN` or `CASE` is refused with the repair "list the columns it returns" (an `EXISTS` subquery may still use `*`). `USING`/`NATURAL` join keys get the same type rule as `ON`: a text key joined with a number column is refused with the repair "join with ON instead of USING/NATURAL and compare text with text". `CASE x WHEN y` is typed like `x = y`. | `test_fix_v01_rc15_findings.py`, `test_fix_v01_rc15_sql_corpus.py` |
| A3 brackets | `sql_tree` | Redundant brackets around a row value or a row-value subquery are removed before the column-by-column match (a wrongful refusal in rc14); the twin with a number column is still refused. | `test_fix_v01_rc15_findings.py` |
| replace() | `sql_select_only` | `replace()` is allowed: a read-only scalar text function (owner decision). Every write is still refused, including writes named after it (`REPLACE INTO`, `INSERT OR REPLACE`, `ON CONFLICT ... REPLACE`); the SQLite authorizer still allows reads only. | `test_fix_v01_rc15_findings.py` |
| A4 literal paths | `path_literals`, `check_contract` | Literal paths are read from the parsed code, not by text matching: Python through its syntax tree (`os.path.join`, `pathlib` parts, `/` and `joinpath`, `str()`/`abspath()` wrappers, `+`, constant f-strings, keyword arguments), R through a tokenizer and call parser (`file.path`, `here`, `fs::path`, `paste0`, `paste(..., sep=)`, `normalizePath`, raw strings, keyword arguments, comments). Trailing commas, line breaks and nested joins count the same. A file that cannot be parsed is refused ("fix its syntax"). | `test_fix_v01_rc15_findings.py`, `test_fix_v01_rc15_path_forms.py` |
| A5 writes | `check_contract`, `producer_trace` | rc13 behaviour is restored: every file the traced runs open for reading (read-only or read-write) is bound and hashed; a file opened write-only is not hashed, and a path that is only written is not a read (rc16 wording; the behaviour is unchanged since rc13, and rc14's written-file exemption is removed). Only a literal path in a plain write call (`open(p, 'w')`, `write_text`, `writeLines(con = p)`, `write.csv`, ...) is not a literal read; the same path named in a read on any branch is refused. | `test_fix_v01_rc15_findings.py`, `test_fix_v01_rc15_path_forms.py` |
| A6/A7 every table typed | `check_contract` | A table read directly in any format other than a run table (`.json`, `.jsonl`, `.csv.gz`, `.tsv`, `.parquet`, `.sqlite`, `.rds`, `.xlsx`, ..., and any non-run file under `fixtures/` or `data/`) is refused, declared in `producer.reads` or not, with a repair that works: convert it to a CSV under `fixtures/`, add it to the run's tables and declare its columns. No format is traced without being typed. A settings file (`.json`, `.yaml`, `.toml`, `.ini`, `.txt`, ...) outside `fixtures/` and `data/` must be declared in `producer.reads` (hashed) before it is read. | `test_fix_v01_rc15_findings.py`, `test_fix_v01_rc15_path_forms.py` |
| Docs | `docs/gates.md`, role docs | The rc15 rules and known limits below; the SQL Analyst's `replace()`, `SELECT *` and `USING` notes; the Lead Designer's tables and settings files. | `test_fix_v01_rc15_docs.py` |

## Known limits (rc15)

Superseded by the rc16 list below.

These are logged, not fixed. Each entry says its class and what happens:

- declared fail-closed refusals (each with a repair, not a wrong result): everything in the rc14 list; `SELECT *` in a
  comparison subquery (list the columns); a `USING`/`NATURAL` text key joined with a number column (join with `ON` and
  compare text with text); a table in any format other than a run table (convert it to a declared fixtures CSV); an
  undeclared settings file (declare it in `producer.reads`); a code file that cannot be parsed (fix its syntax); a CTE
  column cast to text and compared with a number list, which the gate refuses rather than reasons about;
- structural limits (stated plainly; outside what a gate can decide from the project alone):
  - 4b, a path computed at run time on a branch the fixtures never take: it is neither hashed nor checked. Mitigated by
    the fixture-coverage requirement (rows and no-rows runs, every stop and negative); a literal path, a path joined from
    literal parts and a literally named helper on such a branch are refused;
  - 4c (A2), an honest but wrong explicit type (for example a quantity declared text, or a table declared as a settings
    file): the gate takes the declaration as written. Mitigated by the independent R-A/R-B builds and the SQL Analyst's
    independent query, which would all need to share the same misreading. Planned mitigation (future work, not built): a
    locked, trusted data dictionary, maintained by the workflow's Data Dictionary role, as the type source; the gate
    would then compare each declaration with the dictionary instead of trusting it;
  - 4d, mutable external inputs off the fixture path (files outside the project root, a home-directory config, a network
    or database connection, package behaviour): not bound; the gate's run binds only what the fixture runs read inside
    the project;
- residual gaps (stated plainly): inside the project, `.git`, bytecode caches and package libraries are ignored; the
  query runs with SQLite's own semantics on the declared types, as on the real database; the expected-result comparison
  judges the rows.

## Review fixes (release candidate rc16)

rc16 answers the v15 review by class, not by instance. Its rule is total and fail closed: what the gate cannot prove is
refused, with a repair. No check is loosened; the two rc15 corpus shapes that compared a text column with a number
literal ("compared as text") are now refused, with the repair "a quoted literal".

| Fix | Module | What changed | Tests |
|---|---|---|---|
| N1 total typing | `sql_tree`, `sql_preflight` | Every SQL expression has a type: text, number, or unknown. Literals, columns, CTE and subquery columns, `CAST` (text types give text, number types give a number, anything else unknown), `CASE` (all branches), compound branches, functions (a fixed table of text and number functions; any other function is unknown), parameters and blobs (unknown). A comparison, `BETWEEN`, `IN`, join key, `USING`/`NATURAL` key or `CASE x WHEN y` that puts a declared text column against anything not provably text is refused. Unknown counts as not text. A number literal against a text column is refused: quote it (`code = '10'`). | `test_fix_v01_rc16_findings.py`, `test_fix_v01_rc16_sql_corpus.py` |
| N2 brackets | `sql_tree` | Every redundant bracket is removed on both sides before a row comparison or `IN` is classified: `((id, amount)) IN (SELECT id, amount ...)` passes and its text-against-number twin is refused. | `test_fix_v01_rc16_findings.py`, `test_fix_v01_rc16_sql_corpus.py` |
| N3 write destination | `path_literals` | Only the exact write destination is a write: a literal is written only when every expression between it and the destination is part of the path itself (a join, `Path()`, `/`). A read nested anywhere inside a destination (`open(Path('a').read_text(), 'w')`, `to_csv(open('a'))`, `writeLines(con = readLines('a'))`) is a read, as in rc14. | `test_fix_v01_rc16_path_forms.py` |
| N4 unresolved paths | `path_literals`, `check_contract` | A path built at run time that the scanner cannot resolve to literal strings is refused on any branch: a join or `Path()` call (Python `os.path.join`, `pathlib`, `/`, `joinpath`; R `file.path`, `here`, `fs::path`, `normalizePath`, `path.expand`) with a variable, an unknown function, a named argument (other than `sep`/`fsep`) or `collapse`, and string building (`+`, f-strings, `%`, `.format`, `paste`, `paste0`, `sprintf`, `glue`, `str_c`) whose literal part looks like a path. The repair: build it from string literals only, one literal path per file; a file chosen at run time must be one of the run's tables (`GATE_TABLE_<name>`). The run's own paths (`GATE_...` variables) count as resolved. | `test_fix_v01_rc16_findings.py`, `test_fix_v01_rc16_path_forms.py` |
| N5 untyped files | `check_contract` | The settings extension list is dropped. Every non-code file the producer reads, traced or named by a literal path, that is not one of the run's typed tables must be declared in `producer.reads` (hashed), whatever its extension or lack of one (`lookup.hdf`, `lookup`). A file of rows (a table, data or compressed format, or any non-run file under `fixtures/` or `data/`) is refused even when declared. | `test_fix_v01_rc16_findings.py`, `test_fix_v01_rc16_path_forms.py` |
| N6 parse failures | `path_literals` | The R parser is strict: an unclosed or mismatched bracket or an unterminated string makes the file unparseable, and the gate refuses it ("fix its syntax"), as it already did for Python. | `test_fix_v01_rc16_findings.py`, `test_fix_v01_rc16_path_forms.py` |
| Docs | `docs/gates.md`, role docs | The rc16 rules and known limits below; the hashing wording (write-only opens are not hashed); the SQL Analyst's quoted-literal and "not provably text" notes; the Lead Designer's literal paths and declared files. | `test_fix_v01_rc16_docs.py` |

## Known limits (rc16)

Superseded by the rc17 list below.

These are logged, not fixed. Each entry says its class and what happens:

- declared fail-closed refusals (each with a repair, not a wrong result): everything in the rc15 list; a number literal
  against a text column (quote it); a text column against an expression of unknown type (a function outside the gate's
  type table, a parameter, a blob, a cast to an unusual type: compare text with text, for example `CAST(x AS TEXT)`); a
  path built from a variable, a named argument, `collapse` or `Path(__file__)` (build it from string literals only); a
  non-code file of any extension read without being declared (declare it in `producer.reads`); a file of rows that is
  not a run table, declared or not (convert it to a declared fixtures CSV); R code the strict parser cannot read (fix
  its syntax);
- structural limits (stated plainly; outside what a gate can decide from the project alone):
  - 4b, a path computed at run time on a branch the fixtures never take: rc16 refuses every path-building call it cannot
    resolve, so what remains is a path obtained without such a call (read from another file, built by `eval`/`parse`,
    `do.call`, `getattr`, slicing or a string with no path-like literal part): it is neither hashed nor checked.
    Mitigated by the fixture-coverage requirement (rows and no-rows runs, every stop and negative);
  - 4c (A2), an honest but wrong explicit type (for example a quantity declared text, or a table declared as a settings
    file): the gate takes the declaration as written. Mitigated by the independent R-A/R-B builds and the SQL Analyst's
    independent query, which would all need to share the same misreading. Planned mitigation (future work, not built): a
    locked, trusted data dictionary, maintained by the workflow's Data Dictionary role, as the type source;
  - 4d, mutable external inputs off the fixture path (files outside the project root, a home-directory config, a network
    or database connection, package behaviour): not bound;
- residual gaps (stated plainly): inside the project, `.git`, bytecode caches and package libraries are ignored;
  a file opened write-only is not hashed; the query runs with SQLite's own semantics on the declared types; the
  expected-result comparison judges the rows.

## Review fixes (release candidate rc17)

rc17 answers the v16 review by switching both areas from spotting bad cases to allow-lists: only what is on a list is
allowed, everything else is refused, with a repair.

| Fix | Module | What changed | Tests |
|---|---|---|---|
| F1 same-type rule | `sql_tree` | A return-type table (`FUNC_TYPES`) gives every SQLite scalar, aggregate, date, math and window function the gate knows a result type: text, number, same as its arguments (`coalesce`, `ifnull`, `min`, `max`, `any_value`), same as its first argument (`nullif`, `first_value`, `last_value`, `nth_value`, `likely`, `unlikely`, `likelihood`), the merge of the value and the default (`lag`, `lead`), `iif` (its branches), `substr`/`substring` (text, unknown on an unknown argument), or unknown (`zeroblob`, `randomblob`, `unhex`, the JSON functions). A function not in the table is unknown. One rule for every comparison operator, `BETWEEN`, `IN`, `CASE x WHEN y`, join key (`ON`, `USING`, `NATURAL`) and `lag()`/`lead()` default: both sides provably the same type, text with text or number with number; NULL goes with either. Text against a number is refused wherever it comes from, including a quoted literal against a number column. Unknown is refused next to a declared text column or text derived from one. The derived-text flag (`upper(code)`) is carried through CTE, subquery and compound columns, and derived text used as a number (arithmetic, a numeric function, a `CAST` to a number, a truth value) is refused as the declared column is. | `test_fix_v01_rc17_findings.py`, `test_fix_v01_rc17_sql_corpus.py` |
| F2 read-call allow-list | `path_literals`, `check_contract` | Only the path argument of a known read call is judged. Python: `open`, `io.open`, `codecs.open`, `gzip`/`bz2`/`lzma.open`, `tarfile.open`, `zipfile.ZipFile`, `shelve.open`, `sqlite3.connect`, `shutil.copy`/`copy2`/`copyfile` (source), `linecache.getline`, `fileinput.input`, numpy `load`/`loadtxt`/`genfromtxt`/`fromfile`, `Image.open`, `h5py.File`, `os.open`, pandas / polars / pyarrow `read_*` and `scan_*`, `Path.read_text`/`read_bytes`/`open`, and the code loads `runpy.run_path` and `spec_from_file_location`. R: `read.csv`/`csv2`/`table`/`delim`/`fwf`/`dcf`, `readLines`, `readRDS`, `load`, `scan`, `readChar`, `readBin`, `file`/`gzfile`/`bzfile`/`xzfile` (read mode), `file.copy` (source), readr `read_*`, `vroom`, `fread`, `fromJSON`/`read_json`, `read_yaml`/`yaml.load_file`, `read_excel`/`read_xlsx`/`read_xls`/`read.xlsx`, arrow `read_parquet`/`read_feather`/`read_csv_arrow`/`read_ipc_file`, haven `read_dta`/`read_sav`/`read_sas`, and the code loads `source`/`sys.source`. The path is allowed only when it is exactly the run's table or output path (`os.environ['GATE_TABLE_<name>']` for a table some fixture run supplies, `os.environ.get`/`os.getenv` with no default, `Sys.getenv('GATE_TABLE_<name>')` with no `unset`, or `GATE_OUTPUT`; an identity wrapper such as `Path()`, `str()` or `normalizePath()` may surround it), or when it resolves to one literal path naming a declared run table, a settings file declared in `producer.reads` or `producer.helpers`, or a hashed code file (for a code load). A name the file assigns exactly once, to a value that resolves, is followed. Everything else is refused on any branch: other `GATE_` variables, `GATE_ROOT` joins, defaults, `start =`, function parameters, loop variables, names assigned more than once, unknown functions. Any other call that opens a file is found by tracing, as before, and a literal string that names an existing project file is still treated as a read wherever it appears (the rc12 backstop for calls not on the lists). An imported alias (`from pandas import read_csv as rc`) is read as its full name. | `test_fix_v01_rc17_findings.py`, `test_fix_v01_rc17_path_forms.py` |
| F3 hashed is not declared | `check_contract` | A non-code file named by a literal path or a read call must be a run table or declared in `producer.reads` / `producer.helpers`; a file in the producer's folder is hashed but that no longer counts as declared. | `test_fix_v01_rc17_findings.py`, `test_fix_v01_rc17_path_forms.py` |
| F4 R parser | `path_literals`, `check_contract` | Every R helper (and the R chunks of an `.Rmd`) is parsed by R itself (`Rscript`, `parse(file =)`); a parse failure is refused ("cannot be parsed by R"). Without Rscript the R file is refused. | `test_fix_v01_rc17_findings.py`, `test_fix_v01_rc17_path_forms.py` |
| F5 messages | `path_literals`, `check_contract` | The rc16 string-building check (`unresolved_paths`, path-like literal parts) is removed: string building that never reaches a read call's path is not judged, so messages such as `f'{n} rows/sec'` and `sprintf('%.1f kg/day', n)` pass. | `test_fix_v01_rc17_path_forms.py` |
| Docs | `docs/gates.md`, role docs | The rc17 rules and known limits below; the Lead Designer's rc15 hashing wording ("written or read") corrected; the SQL Analyst's same-type note; the Lead Designer's read-path allow-list. | `test_fix_v01_rc17_docs.py` |

Allow-list effects on existing shapes (reported, not widened): a quoted number against a number column
(`amount = '5.0'`, `amount BETWEEN '5' AND '20'`, `(amount) < '9'`) passed before and is refused now by the same-type
rule (write the number unquoted); a read of a system file (`open('/etc/hostname')`) or of a temporary file through a
variable (`open(f.name)`) was left to tracing before and is refused now; a path taken from the `GATE_TABLES` map
(`read.csv(tabs$orders)`) is refused (read each table through its own `GATE_TABLE_<name>`; parsing the map itself,
`json.loads(os.environ['GATE_TABLES'])` or `fromJSON(Sys.getenv('GATE_TABLES'))`, is not a file read).

## Known limits (rc17)

Superseded by the rc18 list below.

These are logged, not fixed. Each entry says its class and what happens:

- declared fail-closed refusals (each with a repair, not a wrong result): everything in the rc15 list; text against a
  number anywhere (quote a code, unquote a quantity, or `CAST`); unknown against a text column or text derived from one
  (compare text with text, for example `CAST(x AS TEXT)`); a read whose path is not the exact run table or output path
  and does not resolve to a declared file (use `GATE_TABLE_<name>`, or a literal path to a declared settings file); a
  non-code file of any extension read without being declared, including one in the producer's own folder (declare it
  in `producer.reads`); a file of rows that is not a run table, declared or not (convert it to a declared fixtures
  CSV); R code R's own parser rejects (fix its syntax);
- structural limits (stated plainly; outside what a gate can decide from the project alone):
  - 4b, a file opened at run time on a branch the fixtures never take by a call that is not on the read-call lists
    (an unlisted library reader, `eval`/`parse`, `do.call`, `getattr`): it is neither hashed nor checked.
    A known read call's path is judged on every branch. Mitigated by the fixture-coverage requirement (rows and no-rows
    runs, every stop and negative) and by tracing on every branch the fixtures take;
  - 4c (A2), an honest but wrong explicit type (for example a quantity declared text, or a table declared as a settings
    file): the gate takes the declaration as written. Mitigated by the independent R-A/R-B builds and the SQL Analyst's
    independent query, which would all need to share the same misreading. Planned mitigation (future work, not built): a
    locked, trusted data dictionary, maintained by the workflow's Data Dictionary role, as the type source;
  - 4d, mutable external inputs off the fixture path (files outside the project root, a home-directory config, a network
    or database connection, package behaviour): not bound;
- residual gaps (stated plainly): inside the project, `.git`, bytecode caches and package libraries are ignored;
  a file opened write-only is not hashed; a variable is followed only when the file assigns it exactly once (scope is
  not tracked, so the same name assigned in two functions is refused); the query runs with SQLite's own semantics on the
  declared types; the expected-result comparison judges the rows.

## Review fixes (release candidate rc18)

rc18 answers the v17 review under the owner's rulings of 2026-11-30, 6:04 PM CT. Both areas keep the rc17 allow-lists;
the type and binding rules are made exact.

| Finding | Module | Change | Tests |
|---|---|---|---|
| N1a mixed results | `sql_tree` | A fourth type, mixed, for a value that can be text or a number. `COALESCE`, `IFNULL`, `NULLIF`, `CASE`, `IIF`, compound (`UNION`, `INTERSECT`, `EXCEPT`) columns and `VALUES` columns are typed only when every branch agrees; text and number branches make the result mixed (`coalesce(amount, '0')`, `coalesce(code, 0)`). A mixed value is refused wherever its type matters: every comparison site of rc17, every number site below, and `ORDER BY`, `GROUP BY`, `PARTITION BY`, a window or ordered-aggregate `ORDER BY` and `min()`/`max()`. A `CAST` to a number or to text is the repair and is allowed. | `test_fix_v01_rc18_findings.py`, `test_fix_v01_rc18_sql_sweep.py` |
| N1b number sites | `sql_tree` | Text derived from a declared text column (and a mixed value) is refused at every place SQLite reads a number: arithmetic, unary minus, `AND`/`OR`/`NOT`, truth values (`WHERE`, `iif` condition), numeric functions and aggregates (`abs`, `round`, `sum`, `avg`, `total` ...), the number positions of `substr`/`substring`, `char`, `ntile`, `nth_value`, `lag`/`lead` offsets and `likelihood`, `printf`/`format` number conversions (`%d %i %u %f %e %E %g %G %x %X %o`, the `*` width and precision, a computed format), `LIMIT` and `OFFSET`. A generated sweep covers every site, direct and through a CTE. | `test_fix_v01_rc18_sql_sweep.py` |
| N2 read content as a path | `path_literals` | A read call's path may be a call only if it is a pass-through (`Path`, `PurePath`, `str`, `fs::path` on literals) or a handle or connection constructor (`open`, `io.open`, `codecs.open`, `gzip`/`bz2`/`lzma.open`, `tarfile.open`, `zipfile.ZipFile`, `os.open`, `Path(...).open()`, R `file`/`gzfile`/`bzfile`/`xzfile`/`url`). Text returned by any other read call (including `shelve.open` and `Image.open`, which return objects) is refused as a path, directly or through a variable ("it is the content another read call returns"). Aliases of `Path`, `PurePath` and `pathlib` are resolved for receivers and wrappers. | `test_fix_v01_rc18_findings.py`, `test_fix_v01_rc18_path_forms.py` |
| N3 bindings | `path_literals` | Every replacement or indirect assignment is a binding: R `[<-`, `[[<-`, `$<-`, `@<-`, replacement functions (`names()<-`, `substr()<-`, `attr()<-`, `levels()[1]<-`), `assign()`, `<<-`, `->`; Python item and attribute assignment, augmented assignment, walrus, `for` and `with` targets, `del`, `global`/`nonlocal` and mutating methods (`append`, `extend`, `update` ...). A name with more than one binding is unresolved and refused at a read. | `test_fix_v01_rc18_findings.py`, `test_fix_v01_rc18_path_forms.py` |
| N4 JSON types and messages | `sql_tree` | JSON functions are typed: `json`, `json_object`, `json_array`, `json_type`, `json_set`/`insert`/`replace`/`remove`/`patch`, `json_pretty`, `json_group_array`/`object` are text; `json_valid`, `json_array_length`, `json_error_position` are numbers; `json_extract` and `->>` are mixed; `json_quote` and every `jsonb_*` function are unknown. A refusal names the operand the check cannot type and suggests `CAST(<operand> AS TEXT)`. | `test_fix_v01_rc18_findings.py`, `test_fix_v01_rc17_sql_corpus.py` |
| (c) wordings | `check_contract`, `path_literals`, role docs | Without Rscript the message says the file "cannot be checked by R's parser" and asks for R on the gate machine (or `GATE_RSCRIPT`), not "fix its syntax"; a non-`GATE_` environment variable in a read path is named as such ("built from the environment variable REGION, which the gate does not supply"); the SQL Analyst's rc9 quoted-number sentence and the Gate Runner's rc16 paragraph are marked superseded. | `test_fix_v01_rc18_findings.py`, `test_fix_v01_rc18_docs.py` |
| Docs | `docs/gates.md`, role docs | The rc18 rules and known limits below; SQL Analyst and Lead Designer rc18 bullets. | `test_fix_v01_rc18_docs.py` |

Effects on existing shapes (reported, not widened): `coalesce(amount, '0') > 5`, `ifnull(code, 0) = 'A'` and other
mixed branches passed before when the other side matched one branch, and are refused now; `printf('%d', upper(code))`,
`sum(trim(code))` and `ORDER BY coalesce(amount, 'n')` are refused now; `json_extract(...) = 1`, which passed as unknown
against a number, is refused now (mixed), while `json_quote(amount) = amount` still passes (unknown is refused only next
to text); `json_object(...) = 'x'` now passes (text with text); `open(Path('cfg.txt').read_text())` and
`read.csv(readLines('cfg/current.txt'))` were judged by the inner literal before and are refused now; an R path
variable changed by `p[[1]] <- ...` or `assign('p', ...)` was followed before and is refused now.

## Known limits (rc18)

Superseded by the rc19 list below.

These are logged, not fixed. Each entry says its class and what happens:

- declared fail-closed refusals (each with a repair): everything in the rc17 list; a value that can be text or a number
  wherever its type matters (make the branches agree or `CAST`); derived text at any number site (corrected in rc19:
  a `CAST` of derived text is refused too; declare the column numeric if it holds a quantity, or keep text operations
  on text); a read
  path built from the content of another read (name the file in the code and declare it); a path variable bound more
  than once (bind it once);
- structural limits: 4b, 4c (A2) and 4d as stated in the rc17 list;
- residual gaps (stated plainly): a mixed value in a final output column, or deduplicated by `DISTINCT` or `UNION`, is
  not refused (the expected-result comparison judges the rows); text from a literal rather than a column at a number
  site (`LIMIT upper('2')`) is not judged, as before; `json_quote` is kept unknown as ruled, although SQLite returns
  text for it; scope is still not tracked (the same name bound in two functions counts as two bindings).

## Review fixes (release candidate rc19)

rc19 answers the v18 review under the owner's rulings of 2026-11-30, 8:47 PM CT. Beside closing each finding it shrinks
the accepted language: forms an analyst never needs are refused, each with a named repair.

| Fix | Module | Rule | Tests |
|---|---|---|---|
| F5 JSON values | `sql_tree` | `json_extract()` and `->>` stay mixed but are no longer derived text, so `CAST(json_extract(payload, '$.n') AS REAL)` is the working repair and is allowed. `json_quote()` is typed as text, which is what SQLite returns. | `test_fix_v01_rc19_findings.py`, `test_fix_v01_rc19_sql_sweep.py` |
| Unknown next to a number | `sql_tree` | A value the check cannot type (an unknown function, a parameter, a blob, `CAST AS BLOB`) is refused next to any typed value in a comparison (a number, text or another unknown), at every number site and at every order site (`ORDER BY`, `GROUP BY`, `PARTITION BY`, a window or ordered-aggregate `ORDER BY`, `min()`/`max()`). The message names the operand and suggests `CAST(<operand> AS REAL)` or `CAST(<operand> AS TEXT)`. `rowid` is typed as a number. | `test_fix_v01_rc19_findings.py`, `test_fix_v01_rc19_sql_sweep.py` |
| F1 positional terms | `sql_tree` | A number in `ORDER BY` or `GROUP BY` of a query or a compound, bare or in brackets (`ORDER BY 1`, `ORDER BY (1)`, `GROUP BY ((2))`), is refused: write the column (its name or expression). A number in a window or aggregate `ORDER BY` is a constant there, not a position, and is not affected. | `test_fix_v01_rc19_findings.py`, `test_fix_v01_rc19_sql_sweep.py` |
| F1 alias and input | `sql_tree` | A `GROUP BY` or `ORDER BY` name that is both an output alias and an input column is refused: rename the alias (`AS v_out`). An alias that is the same bare column (`o.code AS code`) is not a clash. | `test_fix_v01_rc19_findings.py`, `test_fix_v01_rc19_sql_sweep.py` |
| F2 date modifiers | `sql_tree` | Every modifier of `date`, `time`, `datetime`, `julianday`, `unixepoch` and `strftime` must be a quoted literal; a time-value modifier (`'unixepoch'`, `'julianday'`, `'auto'`) is refused: keep times as ISO text, or convert seconds with `datetime(2440587.5 + seconds / 86400.0)`. | `test_fix_v01_rc19_findings.py`, `test_fix_v01_rc19_sql_sweep.py` |
| Quoted literal at a number site | `sql_tree` | A quoted literal at any number site (`LIMIT '2'`, `substr(code, '2')`, `printf('%d', '5')`, `abs('3')`, arithmetic) is refused: write the number without quotes, or name the column without quotes. | `test_fix_v01_rc19_sql_sweep.py` |
| Aggregates over a literal | `sql_tree` | An aggregate whose argument is a literal (`sum('amount')`, `count(1)`, `max(5)`) is refused: write `count(*)` to count rows, or name the column without quotes. | `test_fix_v01_rc19_findings.py`, `test_fix_v01_rc19_sql_sweep.py` |
| Deduplication sites | `sql_tree` | `SELECT DISTINCT`, `UNION`, `INTERSECT`, `EXCEPT` (not `UNION ALL`) and `count(DISTINCT ...)` (any aggregate with `DISTINCT`) are under the mixed-value rule of `ORDER BY`: a column that can be text or a number, or whose type the check cannot prove, is refused there. | `test_fix_v01_rc19_findings.py`, `test_fix_v01_rc19_sql_sweep.py` |
| F3 receivers | `path_literals` | `name.open()` on a name that is not bound exactly once is judged as a read and refused ("bound N times"). | `test_fix_v01_rc19_findings.py`, `test_fix_v01_rc19_path_forms.py` |
| F4 binding count | `path_literals` | Bindings are counted from the parse tree. Python: every stored or deleted name, match captures (`case p`, `case [*p]`, `case {**p}`, `case {'k': p}`), parameters, function, class, import and except names, `global`/`nonlocal`, item and attribute assignment and mutating methods; `globals()`/`locals()`/`vars()` item assignment and `exec()` make every name unresolved. R: the `for` loop variable, every assignment target, replacement roots, formals; a computed `assign()` name, `list2env`, `attach`, `eval`, `evalq`, `local` and `sys.source` make every name unresolved. A read path in a variable is followed only when the variable has exactly one binding and that binding is a literal, a join of resolved literals, or `GATE_TABLE_<name>`/`GATE_OUTPUT`. A list element (`cfg$path`) used as a read path is refused: bind the path to its own name once. | `test_fix_v01_rc19_findings.py`, `test_fix_v01_rc19_path_forms.py` |
| (c) wording | `docs/gates.md` | The rc18 limits said derived text at a number site is repaired by `CAST`; that is wrong (a `CAST` of derived text is refused as the text is). The repairs are: declare the column numeric if it holds a quantity, or keep text operations on text. | `test_fix_v01_rc19_docs.py` |
| Docs | `docs/gates.md`, role docs | The rc19 rules and known limits below; SQL Analyst and Lead Designer rc19 bullets. | `test_fix_v01_rc19_docs.py` |

Effects on existing shapes (reported, not widened): `count(1)` and `sum(1)` are refused (write `count(*)`);
`ORDER BY 1` and `GROUP BY 1` are refused (write the column); `SELECT upper(code) AS code ... ORDER BY code` is refused
(rename the alias); `datetime(t, 'unixepoch')` is refused; `LIMIT '2'` and other quoted numbers are refused;
`json_quote(amount) > 5` and `json_quote(code) = amount` are refused (text against a number) while
`json_quote(code) = '"5"'` passes (text with text); `zeroblob(1) = 5` and other unknown values next to a number are refused;
`SELECT DISTINCT coalesce(amount, '0')` and a mixed `UNION` column are refused; `ORDER BY json_extract(...)` stays refused
and `ORDER BY CAST(json_extract(...) AS REAL)` now passes; `rowid > 2` now passes (a number); a read through a Python match
capture, an R `for` variable, `cfg$path` or a name changed through `globals()`/`assign(nm, ...)` is refused.

## Known limits (rc19)

Superseded by the rc20 list below.

These are logged, not fixed. Each entry says its class and what happens:

- declared fail-closed refusals (each with a repair): everything in the rc18 list, plus the rc19 rules above (positional
  terms, alias and input clashes, time-value and non-literal date modifiers, quoted literals at number sites, aggregates
  over literals, mixed or unknown values at deduplication sites, unknown values next to a number, list elements and
  indirectly bound names as read paths);
- derived text at a number site: refused, and a `CAST` of it is refused too; declare the column numeric if it holds a
  quantity, or keep text operations on text;
- structural limits: 4b, 4c (A2) and 4d as stated in the rc17 list;
- residual gaps (stated plainly): a mixed value in a final output column that is not deduplicated or ordered is not
  refused (the expected-result comparison judges the rows); text from a literal rather than a column passed through a
  function at a number site (`LIMIT upper('2')`) is not judged; scope is still not tracked (the same name bound in two
  functions counts as two bindings, which refuses rather than passes); an R right assignment (`'shared/limits.txt' -> p`) is one binding but its value is
  not followed, so the read is refused (write `p <- 'shared/limits.txt'`).

## Review fixes (release candidate rc20)

rc20 answers the v19 review under the owner's ruling of 2026-11-30, 9:40 PM CT (the last build): for every confirmed
class (a) finding the whole construct family is refused with a named repair, and the sibling forms are generated in the
tests. Nothing is loosened.

| Fix | Module | Rule | Tests |
|---|---|---|---|
| N1 constant terms | `sql_tree` | A query or compound `ORDER BY` / `GROUP BY` term that names no column (`+1`, `-1`, `1 + 0`, `CAST(1 AS INTEGER)`, `'x'`, `NULL`, `random()`, `(SELECT 1)`) is refused: SQLite reads a signed integer as an output position and any other constant does not order or group; write the column. Aggregates (`ORDER BY count(*)`) and window `ORDER BY` constants are not affected. A column read anywhere in the term (a `CASE` arm included) counts; such a term keeps its type rules. | `test_fix_v01_rc20_findings.py`, `test_fix_v01_rc20_sql_sweep.py` |
| N1 COLLATE | `sql_tree` | `COLLATE` is refused anywhere (output columns, comparisons, `ORDER BY`, `GROUP BY`, join keys, `IN` lists): write `lower(x)` (or `upper(x)`) with its own alias, e.g. `lower(code) AS code_k`, and group or order by `code_k`. The alias-clash exemption covers only the same bare column (`code AS code`, `(code) AS code`). | `test_fix_v01_rc20_findings.py`, `test_fix_v01_rc20_sql_sweep.py` |
| N4 column-free values | `sql_tree` | A `CAST` of a value that names no column (`CAST('amount' AS REAL)`, `CAST(trim('x') AS REAL)`, `CAST(5 AS TEXT)`; `CAST(NULL AS ...)` excepted), an aggregate over a value that names no column (`sum(trim('amount'))`, `count(1 + 0)`, `sum(-1)`), and column-free text at any number site (`LIMIT upper('2')`, `amount + trim('5')`) are refused: write the value as a literal of the type you mean, or name the column without quotes; count rows with `count(*)`. Column-free numbers (`julianday('2026-01-01')`, `abs(-2)`) stay allowed at number sites. | `test_fix_v01_rc20_findings.py`, `test_fix_v01_rc20_sql_sweep.py` |
| N5 date repairs | `sql_tree` | The refusal of a time-value modifier names the exact call to write: the same function, the `strftime` format kept, every other modifier kept in order; `'unixepoch'`: `2440587.5 + (seconds) / 86400.0`; `'julianday'`: drop the modifier (a number is read as a Julian day); `'auto'`: both forms. A generated sweep runs every named repair in SQLite and checks it returns what the refused call returned. | `test_fix_v01_rc20_sql_sweep.py` |
| N2 open receivers | `path_literals` | `x.open()` on any receiver other than a module or a name bound once to an archive handle (`zipfile.ZipFile`, `tarfile.open`) is judged as a read of its receiver: a directory variable joined with a computed name, an attribute, a call result, an item, a parameter or an environment value is refused at the read. | `test_fix_v01_rc20_findings.py`, `test_fix_v01_rc20_path_forms.py` |
| N3 indirect binders | `path_literals` | Under an indirect binder (Python `globals()`/`locals()`/`vars()` stores, `exec()`; R computed `assign()`, `list2env`, `attach`, `eval`, `evalq`, `local`, `sys.source`) every variable read path is refused, whatever its binding (a literal, a `file.path()` / `paste0()` / `os.path.join()` / `Path` join, an environment value, `GATE_OUTPUT`); a binding that is itself a read keeps the read-content message. | `test_fix_v01_rc20_findings.py`, `test_fix_v01_rc20_path_forms.py` |
| (c) indirect advice | `path_literals` | The indirect-binding message now says "remove the indirect binding, or write the literal path in the read itself", which clears it (binding the path once does not). | `test_fix_v01_rc20_findings.py` |
| Docs | `docs/gates.md`, role docs | The rc20 rules and known limits below; SQL Analyst and Lead Designer rc20 bullets. | `test_fix_v01_rc20_docs.py` |

Effects on existing shapes (reported, not widened): `ORDER BY random()`, `ORDER BY +1` and any other constant term are
refused; every `COLLATE` is refused (`lower()` is the repair); `CAST('5' AS REAL)`, `CAST(5 AS TEXT)` and casts of other
column-free values are refused (write the literal); `CAST(json_extract('{"n": 1}', '$.n') AS REAL)` on a literal JSON
text is refused while the same CAST on a column passes; `CAST(unhex('3130') AS REAL)` (cast `unhex(amount)` or write the literal), `sum(-1)`, `count(1 + 0)` and other aggregates of column-free
values are refused; `x.open()` on an attribute, a call result or a directory variable joined with a computed name is
refused at the read; under an indirect binder a `file.path()` binding is refused too.

## Known limits (rc20)

Superseded by the rc21 list below.

These are logged, not fixed. Each entry says its class and what happens:

- declared fail-closed refusals (each with a repair): everything in the rc19 list, plus the rc20 rules above (constant
  terms, `COLLATE`, column-free values in a `CAST`, an aggregate or a number site, `x.open()` receivers that do not
  resolve, variable read paths under an indirect binder);
- derived text at a number site: refused, and a `CAST` of it is refused too; declare the column numeric if it holds a
  quantity, or keep text operations on text;
- structural limits: 4b (a file opened on a branch the fixtures never take by a call that is not on the read-call lists
  is neither hashed nor checked; mitigated by fixture coverage), 4c (A2) (an honest but wrong explicit type declaration
  the independent builds also miss) and 4d (mutable external inputs off the fixture path), as stated in the rc17 list;
- residual gaps (stated plainly): a mixed final output column that is not deduplicated or ordered is not refused (the
  expected-result comparison judges the rows); scope is still not tracked (the same name bound in two functions counts
  as two bindings, which refuses rather than passes); an R right assignment (`'shared/limits.txt' -> p`) is one binding
  but its value is not followed, so the read is refused (write `p <- 'shared/limits.txt'`).

## Review fixes (release candidate rc21)

rc21 answers the v20 review under the owner's ruling of 2026-11-30, 11:34 PM CT: refuse the whole construct family with
a named, correct repair, generate the siblings, and test every repair message by applying the repair and checking that
the result matches the reference (SQLite's own result for the refused query). Nothing is loosened.

| Fix | Module | Rule | Tests |
|---|---|---|---|
| A1 value positions | `sql_tree` | Whether a value names a column is judged on its value positions only: the `THEN` / `ELSE` branches of `CASE`, the value arguments of `iif()`, the first argument of `nullif()`, every argument of `coalesce()`. A condition (`WHEN code = 'x'`) no longer counts, so `sum(CASE WHEN code = 'x' THEN 'amount' END)` is refused (write `THEN amount`). A scalar `min()` / `max()` with two or more arguments is not an aggregate (`sum(max('amount', '0'))` is refused). Conditional counts (`sum(CASE WHEN ... THEN 1 ELSE 0 END)`) pass. | `test_fix_v01_rc21_findings.py`, `test_fix_v01_rc21_sql_sweep.py` |
| A4 date repairs from exact text | `sql_tree` | A repair formula is written only from exact operand text (a literal, a plain column, a negation). A time value that is an expression (a window call, `FILTER`, an aggregate, a `CASE`, a subquery) gets the CTE repair: name it in a CTE, copied exactly as written (`OVER`, `FILTER`, `DISTINCT` included), then apply the formula to the CTE column `t`. Applied in SQLite, the repair returns the same rows as the refused query. | `test_fix_v01_rc21_findings.py`, `test_fix_v01_rc21_sql_sweep.py` |
| A5 uncorrelated terms | `sql_tree` | A subquery or `EXISTS` that references no outer column is a constant `ORDER BY` / `GROUP BY` term and is refused (with `LIMIT` it picks rows by scan order). A correlated subquery passes. An unqualified outer reference binds to the inner table in SQLite, so it is uncorrelated: qualify the outer column (`o.id`, not `id`). | `test_fix_v01_rc21_findings.py`, `test_fix_v01_rc21_sql_sweep.py` |
| A5 alias clash in CASE arms | `sql_tree` | The alias-clash walk enters `CASE` / `iif()` / `coalesce()` arms: `lower(code) AS code ... GROUP BY CASE WHEN amount > 0 THEN code END` is refused (rename the alias, `AS code_out`). | `test_fix_v01_rc21_findings.py`, `test_fix_v01_rc21_sql_sweep.py` |
| A6 COLLATE repairs | `sql_tree` | Each collation names its own repair: `NOCASE` → `lower()`, `RTRIM` → `rtrim()`, applied to every compared value, and to output the key `lower(code) AS code_k` (an operand that is not a column gets `AS key_k`); `BINARY` is SQLite's default: delete it. SQLite carries an explicit collation out through `||`, arithmetic, unary operators, `CAST` and brackets, so the repair names that whole value (`code \|\| id COLLATE NOCASE` → `lower(code \|\| id)`). Every repair is applied and compared with SQLite's collation result (sets, group counts by key, key order). | `test_fix_v01_rc21_findings.py`, `test_fix_v01_rc21_sql_sweep.py` |
| A2 R connections | `path_literals` | Under an indirect binder, a connection (`file()`, `gzfile()`, `bzfile()`, `xzfile()`, `url()`) opened on a variable path is refused like any variable read path; the read-content exception covers content reads only. Repair: the literal path in the connection or the read, `readLines(file('cfg/base.txt'))`. | `test_fix_v01_rc21_findings.py`, `test_fix_v01_rc21_path_forms.py` |
| A3 tar handles | `path_literals` | `TarFile.open` / `taropen` / `gzopen` / `bz2open` / `xzopen` on a tar handle open another archive and are judged as reads of their name argument; `tarfile.TarFile(name)` is a read call. `extractfile` / `getmember` stay member access; `ZipFile.open` stays member access. A tar handle bound twice is refused. | `test_fix_v01_rc21_findings.py`, `test_fix_v01_rc21_path_forms.py` |
| (c) list-element advice | `path_literals` | Under an indirect binder, the list-element message names the direct fix: write the literal path in the read itself. | `test_fix_v01_rc21_findings.py`, `test_fix_v01_rc21_path_forms.py` |
| Docs | `docs/gates.md`, role docs | The rc21 rules and known limits below; SQL Analyst and Lead Designer rc21 bullets. | `test_fix_v01_rc21_docs.py` |

Effects on existing shapes (reported, not widened): a `CASE` whose value branches are all column-free text is refused
at a number site even when its condition reads a column; `CAST(CASE WHEN amount > 1 THEN 1 END AS REAL)` is refused
(every branch is a literal: write the literal); an uncorrelated subquery as an `ORDER BY` / `GROUP BY` term is refused,
and an unqualified outer column in a subquery term is refused (qualify it); `sum(max('a', 'b'))` and other aggregates of
scalar `min()` / `max()` over literals are refused; `tf.open(name)` on a tar handle is judged as a read of `name`; an R
connection on a variable path under an indirect binder is refused.

## Known limits (rc21)

Superseded by the rc22 list below.

These are logged, not fixed. Each entry says its class and what happens:

- declared fail-closed refusals (each with a repair): everything in the rc20 list, plus the rc21 rules above;
- derived text at a number site: refused, as in rc20;
- structural limits: 4b, 4c (A2) and 4d, as stated in the rc17 list (`url()` with a literal stays a network read: 4d);
- residual gaps (stated plainly): as in the rc20 list (a mixed final output column that is not deduplicated or
  ordered; scope not tracked; an R right assignment is not followed);
- odd attack forms (logged as known limits, not as gaps in code analysts write): forms found by adversarial review
  that no realistic analysis uses are refused where the rule covers them and otherwise listed here by the reviewer's
  label.

## REFUSE and FLAG (release candidate rc22)

rc22 follows the owner's ruling of 2026-12-01, 02:27-02:35 CT: zero false refusals and zero misses on realistic analyst
code; odd attack forms are left to the backstops (the independent R-A / R-B / SQL builds, the expected-result
comparison, the rehearsals and the reviewer) and logged as known limits. The rules are split in two:

- **REFUSE**: the rule a realistic mistake depends on (corpus v01 / v02, the planted rehearsals, a review finding
  labelled realistic). The run stops and the message names the repair.
- **FLAG**: every other strict rule from rc17-rc21 (the odd-form shrink rules). The run passes; the gate record carries
  one passing line per flag, `Flag (Risk Reviewer must clear): FL-<check id>-<hash>`, whose detail is the flag
  (`FLAG <code>: <message>`, the same message and repair the refusal gave).
- **Close**: `python3 -m gates.close` refuses the stage close while any flag in a required gate record is not cleared:
  the Risk Reviewer records each flag in `artifacts/flags/*.json` (`{"role": "risk-reviewer", "flags": [{"id",
  "decision": "cleared" | "returned", "reason"}]}`; files are read in name order, so a later file such as
  `flag_clearance_v02.json` supersedes an earlier decision). `cleared` needs a reason; `returned` (for rewrite) keeps
  the close blocked until the rewritten producer has no flag or the new flag is cleared.

| Rule | Kept as REFUSE (realistic mistake) | Moved to FLAG (code) |
|---|---|---|
| Quoted literal used as a number | a quoted name (`amount * 'rate'`, `sum('amount')`) | numeric text (`amount * '2'`): `quoted-number` |
| Text with no column in its value, used as a number | with a non-numeric literal (`THEN 'amount'`, `trim('amount')`), also through a CTE / subquery column or a scalar subquery (N1) | numeric-looking literals only (`upper('2')`, `'1' \|\| '0'`): `literal-text-number` |
| CAST of a value that names no column | a quoted name cast to a number (`CAST('amount' AS REAL)`) | other column-free casts: `column-free-cast`; a CAST of numbers only (`CAST(CASE WHEN amount > 1 THEN 1 END AS REAL)`) passes (N6) |
| Aggregate over a literal or column-free value | a quoted name (`sum('amount')`) | `count(1)`, `sum(1)`: `literal-aggregate` / `column-free-aggregate` |
| ORDER BY / GROUP BY term naming no column | a quoted name (`GROUP BY 'code'`) | a position (`ORDER BY 1`): `positional-term`; other constants: `constant-term` |
| Value of a type the check cannot prove | a mixed value (text and numbers) | an unknown one (a blob function, a parameter): `unknown-type` |
| COLLATE | | `collate` (the repair text is written only from an exactly reproducible operand, N3) |
| Date modifiers | | a non-literal modifier: `date-modifier` (repair named: `date(julianday(start_date) + duration)`, the same date for a whole number of days of 0 or more; for a negative number it gives the earlier date where the modifier form gives NULL, N7); `unixepoch` / `julianday` / `auto`: `time-value-modifier` |
| Alias clash (a GROUP BY / ORDER BY name that is both an alias and an input column) | kept; the message names both meanings (keep the input column, or write the alias's expression in the term, N2) | |
| Read path: the run's table with a default, another environment variable | kept (a stale fallback path), also when the value reaches the read through a variable bound more than once, an `ifelse` or a computed `assign()` (every binding of the path variable is scanned: an environment override with a literal fallback, or a run key replaced by a fallback, is refused) | |
| Read path: a literal path that is not a declared file | kept | |
| Read path the gate cannot follow (indirect binder, a name bound twice, a parameter, the content of another read, a joined or changed run path, a list element) | | `indirect-binding`, `rebound-path-variable`, `unfollowed-path-variable`, `path-read-from-file`, `changed-run-path`, `list-element-path`, `unresolved-read-path`; the traced fixture runs still refuse any file a run reads outside its declared tables and settings |

Also in rc22: the style guide's settings list is followed (`CONFIG <- list(orders_path =
Sys.getenv('GATE_TABLE_orders'), ...)` read as `cfg$orders_path`) when exactly one `list()` literal in the file has that
element and nothing else writes it (corpus v02: the 11 false refusals); the correlated-subquery check is judged by scope
(N4); `tarfile.TarFile.open(name)` is judged as a read of `name` (N5).

Every rule moved to FLAG has its realistic wrong-result twin in `test_fix_v01_rc22_flags.py` (still refused, or a
result that differs from the reference on the fixture, so the expected-result comparison catches it, or the same value
as the plain form). Each rc11-rc21 test case that moved from refused to flagged is listed in
`gates/tests/data/rc22_moved_to_flag.json`; `gates/tests/rc22_outcome.py` requires a listed case to be flagged and every
other case to behave as before.

## Known limits (rc22)

These are logged, not fixed:

- flagged forms (above): they pass the gate and are covered by the Risk Reviewer's clearance and the backstops;
- structural limits: 4b, 4c (A2) and 4d, as in the rc17 list;
- residual gaps: as in the rc21 list;
- odd attack forms: logged by the reviewer's label, each with the backstop layer that covers it (the final account
  lists them).

## rc23

Owner ruling: 2026-12-01, 09:59 CT. These changes supersede the corresponding rc22 rules above.

- Recursive CTEs start from the anchor's column types before the recursive terms are merged. Date-range expansion
  passes when types settle; conflicting text and numeric types remain mixed and are refused where their type matters.
  Origins that do not settle are still refused.
- Numeric-only `strftime` formats (`%Y`, `%m`, `%d`, `%H`, `%M`, `%S`, `%j`, `%W`, `%w`, `%s`, `%J`, and `%f` alone)
  yield numeric text. Numeric casts and arithmetic on these values pass, including literal dates and settings CTEs.
  An explicit numeric cast of other text derived from a text column produces `explicit-text-cast`; for example,
  `CAST(substr(start_date, 1, 4) AS INTEGER)`. Implicit numeric use of derived text remains refused. A numeric cast of
  a declared text column itself remains refused. Review fixtures must distinguish intended extraction from truncation,
  such as converting a year-month string to only its year.
- A run key rebound only through a function of itself, such as `p = os.path.abspath(p)` or `p <- normalizePath(p)`,
  produces `rebound-path-variable`. A separate binding that supplies a literal fallback or another environment value
  is refused. Reading a run key once without a default continues to pass.
- An output alias that clashes with an input column in `ORDER BY` produces `alias-order`: the alias wins there.
  Use a distinct output alias and state the intended ordering expression. Fixtures with mixed-case codes and a row
  limit distinguish ordering by the input from ordering by the transformed output. Clashes in `WHERE`, `GROUP BY`,
  and `HAVING` remain refused where the input column wins.
- Numeric `CAST` preserves the literal-text-only check through CTE and subquery columns. A conditional value such as
  `THEN 'amount'` cast to a number is refused; use the unquoted column. Numeric literal text and text-only display
  casts keep their intended behavior.
- Aggregates over non-numeric quoted text are refused, including `count('amount')` and `count(NULLIF('code', ''))`.
  The unquoted column forms pass. `count(*)` passes unflagged; `count(1)` retains `literal-aggregate`.
- Environment provenance follows simple name chains to depth 3, list and dict element writes and literals, and
  arguments to a local function whose parameter is read. An environment override or any gate variable read with a
  default is refused. Unrelated environment settings, such as a row-count option, do not make a valid path a refusal.
- Flag ids are `FL-<check id>-<hash>`. The hash covers the flag text plus `flag_basis`: the producer's
  `producer_sha256` basis (the closure hash for code, the file hash for SQL), referenced fixture paths and current
  file hashes, and the serialized `fixture_runs` declaration. Producer, helper, or fixture edits therefore change
  the affected ids even when the flag message stays the same. After rerunning the gate, the Risk Reviewer must review
  and clear each new id; clearance for the previous id cannot close the stage.
- Numeric text accepts exponent notation, such as `'1e3'`. It gives the plain number's value and retains the applicable
  `quoted-number` or `column-free-cast` flag. Malformed numeric text remains refused at a numeric use.
- The regression outcome helper now fails when a listed path case is refused, including a case with both a flag and
  a refusal. `gates/tests/data/rc23_moved.json` overlays the unchanged rc22 list with `refused_again` and `moved_to_flag`
  cases. The historical count correction is recorded in `gates/tests/data/rc23_test_changes.md`.

Known limits: provenance is bounded to depth 3 within one file; this is not general interprocedural or cross-file
analysis. Odd forms stay flags and are left to the independent builds, expected-result comparison, rehearsal and
reviewer. The structural and residual limits recorded above still apply. These checks support an engineering
trade-off supported by the tested cases, not a universal theorem about all analyst programs.

## rc24

Owner ruling: **2026-12-01, 20:40 CT**. This release addresses A1, A2, A6, A3 and A4.
The REFUSE / FLAG policy remains: every flag needs the Risk Reviewer's clearance before close.

- **A1 — selected path provenance.** A local helper's path parameter follows only its matching positional or named
  argument. A literal dictionary or list selection follows only that key or element's entries and writes. An
  environment setting used for verbosity or another configuration key does not contaminate the path. Environment
  reads that supply the selected path, including defaults and later writes to that element, still cause refusal.
- **A2 — numeric date parts.** The numeric-only `strftime` property is retained by CTE columns, subqueries and aliases,
  including explicit CTE column lists. Arithmetic, numeric comparisons and numeric casts of those values pass without
  `explicit-text-cast`. A compound column has the property only if every branch has it. Arithmetic on `%Y-%m` or
  `substr(d,1,4)` remains refused; explicit conversion of other derived text keeps its existing flag.
- **A6 — path transformations.** A run-path variable rebound through a function or method of itself, including
  `p.strip(' \t')`, `str(p).strip()`, `trimws(p)`, `normalizePath(p)` and `abspath(p)`, keeps
  `rebound-path-variable`. Quoted trimming arguments alone do not establish a fallback. Literal replacement paths,
  conditional literal fallbacks and `p or 'cfg/base.csv'` remain refused. An independent replacement expression
  such as `abspath(name)` is also a fallback; an expression requiring the old path remains flagged.
- **A3 — code fixture clearance.** A code producer's flag basis includes the `fixture_outputs` declaration and every
  referenced input, recorded output and expected file's path and current sha256. Editing these changes the flag id;
  rerun the gate and re-clear the new id. Unchanged content and declarations keep the id stable.
- **A4 — ordered reports.** Each check in `artifacts/stage3/check_contract.json` may declare
  **`"ordered_output": true`**. The field must be a boolean. Omitted or false preserves order-insensitive comparison.
  When true, SQL results and code-producer fixture outputs must match expected rows in sequence. A code producer's
  executed output must also reproduce the recorded row sequence. Cell typing and duplicate-row checks are unchanged.
  An ordering requirement change invalidates existing flag clearance.

The Lead Designer declares `ordered_output` when the report's order is part of correctness, supplies the expected
sequence, and uses discriminating fixtures. Examples include amounts 2 and 10 for numeric versus text sorting,
changed select-list positions for `ORDER BY 1`, and mixed-case values for binary versus case-insensitive sorting.
Alias, position and collation forms retain their flags; the ordered comparison catches incorrect results.

Known limits: provenance remains a bounded static check, not general control-flow or return-value analysis. Computed
keys and dynamic argument forwarding are not proven. A path-provider helper with an environment fallback (A5)
remains `unresolved-read-path`, and every other flag-only form keeps its policy. Numeric date text keeps its text
storage type; accepting its comparison does not change execution semantics. Ordered comparisons establish only the
sequence shown by the fixtures; ties need an intended tie-breaker, and an undeclared ordering requirement cannot be
inferred from prose. Fixtures must distinguish the intended behavior. Process tracing is still required for real
code-producer runs; tests that replace the tracing boundary do not certify it.

## rc24.1

Owner ruling: **2026-12-02, 03:15 CT**. A narrow follow-up to rc24, for known limit KL-S1 only. No new hunt.

A numeric-only `strftime` date part (`%Y`, `%m`, …), including when it has passed through a CTE, subquery or alias,
compared with a number using `=`, `<>`, `!=`, `<`, `<=`, `>`, `>=`, `IN` or `BETWEEN` is refused. SQLite compares that
text with a number by storage class (text is greater than every number), so `WHERE strftime('%Y', d) > 2023` would keep
every row. The repair is `CAST(strftime(...) AS INTEGER)` before the comparison. rc24's A2 behaviour is otherwise
kept: arithmetic (`y + 1`) and an explicit CAST still pass, and an explicitly CAST date part compared with a number
passes. The rc24 sentence that numeric comparisons of date-part text pass is superseded. Other known limits are
unchanged.

## Review v01 lifecycle clarification (no gate change)

Owner approval 2026-12-02, 12:27 CT (workflow role review v01). Ownership of the rc24 lifecycle rules: the Parent routes every edit made after a gate pass; the Coordinator
requests the affected reruns with fresh attempt ids; the Gate Runner reruns them on the edited bytes and forwards the
current flag ids; the Risk Reviewer issues a new clearance version (written in its packet directory and placed
unchanged in `artifacts/flags/` by the Gate Runner); immediately before advancement the Gate Runner runs a fresh
direct `gates.close`; the Coordinator verifies it and records advance or do-not-advance. A technical-lock receipt or
an earlier close is not a substitute.

## rc25: grounded terms, judgment rules and recommendation traces

These checks apply unconditionally. Existing runs use their pinned code. Re-pinning to this release requires restarting at Stage 2. The changed framing hash requires both reviews, a new owner lock and fresh dependent records. A changed meaning returns to Stage 2 even when the owner ruled to proceed under a feasibility limit.

| MECHANICAL check | Gate / function |
|---|---|
| Stage 2 question sentence declared | G2 / stage2_question_map_checks |
| Stage 2 question slots declared | G2 / stage2_question_map_checks |
| Stage 2 independent note declared | G2 / stage2_note_checks |
| Stage 2 independent note sealed before comparison | G2 / stage2_note_checks |
| Stage 2 independent note mismatches are contested | G2 / stage2_note_checks |
| Stage 2 terms declared | G2 / stage2_term_checks |
| Stage 2 term sources found in approved documents | G2 / stage2_term_checks |
| Stage 2 term sources state producer and time | G2 / stage2_term_checks |
| Stage 2 terms appear in the reviewed framing | G2 / stage2_term_checks |
| Stage 2 contested terms carry examples | G2 / stage2_term_checks |
| Stage 2 proxies are not settled by source | G2 / stage2_term_checks |
| Stage 2 contested terms settled by the Stage 2 disposition | G2 / stage2_term_checks |
| At most two Stage 2 pairs are carried | G2 / stage2_term_checks and G3 / carried_term_rule_checks |
| Second Designer term checks cover every term | G2 / stage2_term_checks |
| Feasibility terms equal the framing terms | G2F / feasibility_term_binding_checks |
| Partly or no terms state whether the meaning holds | G2F / feasibility_term_binding_checks |
| Meaning unchanged by feasibility | G2F / feasibility_term_binding_checks |
| Judgment rules declared | G3, readiness and lock precheck / judgment_rule_checks |
| Judgment rule conditions resolve and state what survives | G3, readiness and lock precheck / judgment_rule_checks |
| Rate rules cover exact, bounded and no-rate results | G3, readiness and lock precheck / judgment_rule_checks |
| Causal ceiling has a causal rule | G3, readiness and lock precheck / judgment_rule_checks |
| Carried Stage 2 terms have a Stage 3 sensitivity rule | G3, readiness and lock precheck / carried_term_rule_checks |
| Claim X action wording typed recommendation | G5P and G5 / recommendation_trace_checks |
| Claim X trace uses locked options | G5P and G5 / recommendation_trace_checks |
| Claim X findings resolve to rules and Stage 4 evidence | G5P and G5 / recommendation_trace_checks |
| Claim X condition backed by sealed evidence | G5P and G5 / recommendation_trace_checks |
| Review cost logged for Stage N | G2, G2F, G3 and G5 / review_cost_checks |

| REVIEWER judgment | Role |
|---|---|
| Write the independent note; test omitted slots and terms; classify the separating example under both readings. | Second Designer |
| Open the locator; confirm who recorded what and when, and whether the source defines the term or stands in for it; check the assembled question. | Risk Reviewer |
| Independently derive the rules and identify consequential differences by condition. | Second Designer |
| Work the rate branches and challenge outcome coverage and selection assumptions. | Risk Reviewer |
| Test whether the finding’s wording implies an effect under a descriptive label and whether the condition favors the strongest alternative. | Second Designer |
| Recompute cost and precision from the cited evidence. | Risk Reviewer |

The gates check presence, hashes and links. Reviewers judge truth, omissions and the strength of the inference. The Parent appends one line per role and round to `artifacts/review_costs.jsonl`. For example, `{"stage":"2F","role":"risk_reviewer","round":1,"elapsed_minutes":4.5}` records the feasibility review. G2, G3 and G5 require both `second_designer` and `risk_reviewer`. The gate record reports `review_rounds` and `review_minutes` totaled over those role entries. Appending a later round preserves earlier gate records.
