# Handoff packet format

Every message between the parent and a child is a packet. Packets are sealed once sent and never edited.

```text
PACKET_ID: <run>-<stage>-<seq>[-vN]
ROLE: <child role>
STAGE: <1-5 or 2F>
SUPERSEDES: <earlier packet id>   (only on a -vN correction)
TASK: <one paragraph>
INPUTS:
  - <relative path> sha256=<hash> bytes=<n>   (whole file; parts listed as part k of K)
ALLOWED TO SEE: <list>
NOT ALLOWED TO SEE: answer key; peer paths before freeze; <others>
RULES: <only the rules this task needs>
EXPECTED OUTPUT: <named output paths and format; parts if large>
REPLY ENDS WITH: ANSWERED <PACKET_ID> + list of produced files, then END_REPLY <SEND_ID> <nonce>
```

The Gate Runner's renderer (`gates.handoff prepare`) adds `SEND_ID: <send id>` and writes the REPLY ENDS WITH line with this send's one nonce; nobody types them.

Every reply ends like this, with the `PRODUCED FILES:` list never blank, then `ANSWERED`, then `END_REPLY` as the last line (nothing after it):

```text
PRODUCED FILES:
- <path of each file written>

ANSWERED <PACKET_ID>
END_REPLY <SEND_ID> <nonce>
```

A reply that settled a missing item from the public files says so before the list, one line per item, and keeps working:

```text
DERIVED: <item> from <public file path>: <how>
```

A reply that must stop because the public files do not settle an item says so, one line per item:

```text
MISSING INPUT: <item>
```

## Parent duties
Gate runs (G0 included), captures, promotes, seals and closes are done by the Gate Runner; SQL is executed by the Database Connector; stage advancement is the Coordinator's (docs/roles/). Every `gates.handoff` command (request, prepare, send-record, intake, resume, close) and `gates.techlock lock` are run by the Gate Runner, never by the parent. The parent's own duties:
- Write each packet's text and hand it to the Gate Runner; the Gate Runner's `gates.handoff prepare` lists it in `artifacts/packets/index.json` (id, path, status draft/sent/answered, sealed sha256, and the sealed reply once answered) and runs G0 before each send and after each capture. You never edit the index by hand.
- Build each sent packet from the template as a new file; never send the template. G0 rejects `TEMPLATE` text, `{{placeholders}}` and the format's `<...>` placeholders.
- A packet is answered only when the child's reply arrives and ends with `ANSWERED <PACKET_ID>` then `END_REPLY <SEND_ID> <nonce>`, and the Gate Runner's `gates.handoff intake` promotes it on a G0 PASS. A file appearing on disk is not a completed send.
- The runner records the send time, the packet hash and the captured reply hash in the run ledger (`send-record`, `intake`); your own ledger lines are only your decisions (`parent_notes`), which the runner names in its next request. You never write a clerical ledger line by hand.
- Name the output paths in each packet under EXPECTED OUTPUT, in a directory of their own that does not exist yet or is empty (for example `work/risk_reviewer/<PACKET_ID>/`). `prepare` refuses a packet whose output directory already holds a file (rc4: checked at prepare only; at `send-record` the child may already be writing), or that another live packet already names (rc5: one directory per live packet). rc6: a superseded packet keeps its directory reserved until it is closed (its reply captured, or the Gate Runner's `gates.handoff child-stopped` recorded that its child is stopped); a replacement packet always uses a fresh directory. rc7: a superseded draft too (it may have been delivered before its send was recorded). The child writes only to those paths.
- Check the reply against EXPECTED OUTPUT before the Gate Runner seals it.
- A correction is a new packet with a `-vN` suffix that names what it supersedes.
- When a packet is replaced (for example a sent packet that failed G0), give the Gate Runner the new version and the reason; its `gates.handoff prepare --supersedes <old id>` marks the old row in `artifacts/packets/index.json` with `superseded_by` (the newer packet id), `superseded_reason` and `superseded_at` (ISO timestamp with zone). Never edit or reseal the old packet, and never edit the index yourself.
- List the public schema, brief and bundle files as inputs in every packet that might need them, so a child can derive a value meaning or a mapping instead of stopping.
- Never attach a template JSON (`*.example.json`) or any JSON with placeholder references as an input. Attach the adapted, real file or a prose summary (G0).

## Live Stakeholder chat (Stages 1 and 2)
The Stakeholder gets no packet. It is briefed with exactly two files, the public brief and the persona the parent writes from it, and speaks only in the group chat with the owner and the parent. The Gate Runner records the chat with the capture tool, never by hand:

```text
python3 -m gates.stakeholder init <root> --stage 1 --brief <brief> --persona <persona> --run-kind live
python3 -m gates.stakeholder capture <root> --stage 1 --id S1-M01 --speaker stakeholder --timestamp <ISO with zone> --text-file <exact chat text>
python3 -m gates.stakeholder statement <root> --stage 1 --id ST1 --capture S1-M01 --kind brief_fact --quote "<exact words>" --brief-quote "<brief line>"
python3 -m gates.receipt render <root> --stage 1        # the view is rendered from the receipt the Lead wrote
python3 -m gates.receipt check <root> --stage 1         # owner card: bytes and sha256 from the files; must PASS
python3 -m gates.stakeholder lock <root> --stage 1 --capture <owner capture id> --quote "<owner's lock words>" --expect-sha256 <sha256 from the card>
```

- The text file holds the message exactly as it appears in the chat (copied from the chat record, not retyped). The tool writes `captures/stage<N>_chat/<id>.txt` once, read-only, computes its sha256 and regenerates `SHA256SUMS`.
- Capture the Stakeholder's and the owner's messages the stage relies on (the parent's own questions may be captured too, speaker `lead`).
- Register only statements you will cite; a statement's quote must be in its capture. Kinds: `brief_fact` (with the brief line), `preference`, `clarification`, `twist`, `rule_change` (owner's words, or `--authorized-by <owner capture> --authorized-quote <words>`).
- Run the lock command only after the owner's own lock message is captured, and after the decision document (Stage 1) or framing (Stage 2) is final; the lock binds that file's hash.
- A rehearsal uses `--run-kind rehearsal` and `--label "REHEARSAL MOCK"` on every capture.
- Stage 1 and Stage 2 packets to the Lead Designer, Second Designer and Risk Reviewer list the conversation record and every capture as inputs (whole, with hashes), alongside the brief.

## Stage 3 packets for the Second Designer
- First packet: Stage 3 inputs only. Do not include the Lead Designer's draft or reasoning.
- After the Second Designer's independent design is sealed, send a second packet with the lead's design so the Second Designer can compare and report differences.

## Stage 2 packets for the Risk Reviewer
- Send the Lead Designer's framing for a check, alongside the Second Designer's critique.
- Send the G2F feasibility result for review.

## Stage 3 packets for the SQL Analyst
- Send the current design so the SQL Analyst can write the G3S source gates (extraction completeness, keys, joins, counts). The Gate Runner runs those gates through the Database Connector, which reports the snapshot it opened.

## Stage 3 packets for the Risk Reviewer
- Send the current design for a red-team.
- After the Gate Runner runs G3S, send the source-gate code and results for review.

## Stage 4 packets for the SQL Analyst
- Send the locked design and the frozen, hashed snapshot (not a live system) so the SQL Analyst can write independent SELECT-only queries; the Database Connector executes them read-only. Do not include R-A or R-B work before freeze.

## Stage 4 packets for the Risk Reviewer
- After the Gate Runner reconciles R-A, R-B, and SQL (G4b), send the reconciliation report and the reconciled evidence for the G4c review. Name the output paths in the packet.

## Case02 additions
- **Stage 5 review packets** list, as inputs, the claims ledger under review and the runner-written G5P record for that exact ledger (`artifacts/gates/history/G5P-*.json`). G0 fails a Stage 5 Second Designer or Risk Reviewer packet unless that record is a PASS for the same ledger path and hash with unchanged inputs and unchanged reports; a file merely named "precheck" does not count. A reviewer reads the precheck first and says whether each failing check is a real defect or a tool limit.
- **Stage 5 review record shape** (G5): `{"role", "subjects": [{path, sha256}], "findings": [{"id": "SD5-01", "class": "must_fix"|"advisory", "status": "open"|"closed", ...}], "claim_results": [...], "uncovered_claims": [], "verdict"}`. Ids carry the role: `SD5-` Second Designer, `RR5-` Risk Reviewer, `X5-` cross review. `uncovered_claims` is `[]` when every claim is covered, otherwise a list of claim ids; never a note. Every declared companion file of the finish package is a subject of both reviews.
- **Capture, then promote.** The step that saves a reply sets the packet to `captured`. `python3 -m gates.packet promote <root> <id>` sets it to `answered` only when G0 passes. Nothing may seal a captured packet's files.
- **Cite versioned paths.** A review should cite the ledger it read by its versioned copy (for example `outputs/<packet>/stage5_claims_vNN.json`). When the canonical ledger is replaced after a review cited it, the archiving step writes the H1 historical-send record (`artifacts/operations/finish.historical.json` and its supersession record); G5P and G5 fail an unresolved stale reference.
- **Revision briefs that change a report path** say, in the brief: "update the `deliverable` field of every claim that quotes the moved report, not only the deliverables list". G5P catches a miss before placement.
- **Builders' corrections** before send are logged in `artifacts/stage4/corrections.json`; the brief never asks the parent to unlock or re-freeze a builder's file, and the parent never writes the extract.
- **Owner decisions** in a packet or brief are stated plain-language first (what is being decided, the options, what each does), then the technical detail.

## Review v01 additions

Owner approval 2026-12-02, 12:27 CT (workflow role review v01).

- **Run context and next actor.** Every packet identifies, directly or through an attached hashed run-context
  record: run id, project root, workflow commit, applicable role and hand-off version, required framework and tool
  versions (executable helpers by path and hash) and any owner-authorized exception to the pinned procedure. It also
  states who receives the reply, who checks or requests the next step, and what evidence permits that step.
  Relaying a request or result does not transfer that role's authority.
- **Evidence completeness.** List every file the task asks the recipient to check against (dictionary, schema, owner
  records, and both the exact proposal and the owner's words when an approval adopts a recommendation). Do not ask
  for a check against a record the recipient may not open.
- **Project-relative paths.** In `PRODUCED FILES:`, write each path exactly as the packet's EXPECTED OUTPUT spells it: relative to the project root, never an absolute path. The existing hash suffix for recheck records is kept.
- **Preparation is not delivery.** A request to the Gate Runner to prepare or check a packet is a control request.
  Deliver the task only after the required pre-send checks pass and the prepared packet is sealed; a control
  packet's exclusion from the analytical index does not waive its pre-send checks.
- **No reconstructed captures.** Never rebuild a message from memory, snippets or matching prefixes and suffixes and
  label it verbatim. If the full message is unavailable, request an exact resend and record the earlier copy as
  unverified; when the verified copy arrives, register statements against it and refresh every dependent document.
- **Chat receipt and capture.** The Parent acknowledges receipt of requested chat answers and records capture as a
  separate pending action; a format repair that delays capture is not a wait on the Stakeholder.
- **Versions.** Every operative document reference names the version that describes the current candidate. If a
  referenced view no longer matches, create a new version, update dependent paths and hashes, and send the revised
  candidate to the required reviewers. Never instruct a blanket version for all paths.
- **Search scope.** Search and open only the input paths listed in the packet; never widen a search to neighbouring files or a directory-wide glob. If you open an unlisted file, report the exposure in your reply separately from any claim that you did not use it.
- **Times.** Record event times with a timezone and keep request, receipt, completion and ledger-append times
  distinct. Timeline readers use `at` when present and otherwise `done_at`, keep ledger line order, and flag time
  inversions; a gap that contains a recorded operation is not idle time.
- **Waits and pauses.** The Parent owns every open wait (5-minute check, 10-minute status or resend request,
  escalation 10 minutes later) and writes a `paused, waiting on <role or item>` ledger line whenever it stops work on
  an open run (docs/roles/parent.md).

## Grounded review packets

- Stage 2 first sends the Second Designer the locked decision, original question and approved sources only, and captures the independent note before the framing comparison packet. The comparison packet gives the Lead Designer, Second Designer and Risk Reviewer the same versions of every term source document and any catalog extract, with hashes and locators. The critique’s expected output includes `term_checks` for every row, both classifications, and a subject hash for the sealed note. A carried pair must appear in the Stage 3 packet as a judgment rule with `sensitivity`.
- The feasibility packet lists the locked framing terms and requests `meaning_holds` for each partly or no term.
- The blind Stage 3 packet requests independently derived `judgment_rules` in the same shape: ground each input, including completeness and coverage, then one general rule per kind that maps the verified inputs to the strongest answer they support, and what to report when they are incomplete. Compare the sealed designs by rule, input and condition id.
- Stage 5 review packets identify the ledger and current G5P record. Ask the Second Designer to follow the trace from evidence to finding and from finding to action. Ask the Risk Reviewer to recompute the condition against the owner’s limits.
