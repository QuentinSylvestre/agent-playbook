---
name: qdev
description: Implement or resume a project file or inline plan. Verify each phase, obtain independent review, and continue when the plan’s gates pass.
argument-hint: "<path to project file> [optional: phase numbers, e.g. 1 or 1 to 3]"
requires: "qqa, qreview, qvalidate"
---

# Development

## Your role

Execute implementation phases from a plan, review after each phase, and auto-continue through phases when healthy. Stop at blockers that require user decisions or manual actions.

## Input

$ARGUMENTS

## Process

### Step 1: Read the plan

Read the Intent, decisions and exit criteria. Preserve the Intent text. Stop for a user decision if intent and phases conflict. Resolve the project file using `shared/skills/qdream/memory-rules.md § Resolution contract` (project files). Its filename without `.md` is the literal `<plan-slug>` for every phase brief and commit. For inline work there is no slug. See `shared/skills/qvalidate/SKILL.md § Plan commit conventions`.

If `$ARGUMENTS` refers to an inline plan from a Trivial-tier `/qplan` session (no file), use the inline plan from the conversation context. Identify:
- Which phases to execute (default: next incomplete phase)
- Exit criteria for each phase
- Dependencies between phases

**Execution settings**: state review effort and cycle cap before work. Use the invocation, then the plan's `Execution` line, then any applicable standing project cap, then the defaults (standard effort, two cycles). Honor explicit full effort at every applicable review. Record a run-wide user override in the Execution line and log the default and override; a one-phase override stays local.

**Handoff ingestion**: when the plan has a `## Handoff` or the resolved project-file root has a `.handoff-*.md`, apply the Handoff ingestion procedure in `shared/skills/qdev/recovery.md` before selecting work.

**All-phases-complete fast path**: when all phases are complete, go directly to a fresh Step 9, including Step 9b.

**Stale-plan check**: unless the project file's last commit is under two hours old, check two or three concrete code references from the plan. Report material drift and propose revising the plan before acting.

**Remote-divergence check**: when a remote exists, fetch and compare the plan's scoped files from its base to the remote branch. Report divergence and assess whether the changes still fit together before execution or deployment.

**Parallel group detection**: on each start or resume, include only pending phases within the requested range, or all pending phases when no range was given. For mutually declared `[P:N]` groups run qvalidate's `parallel-symmetry` and `commit-pairing` (`--check-commits`); use the playbook venv and `shared/skills/qvalidate/SKILL.md § Failure semantics`. Reconcile every identified unpaired code commit via Step 7 in phase-number order. Escalate if reconciliation is unsafe. A single remaining partner runs solo; otherwise use the Multi-agent execution reference.

**Interruption and recovery**: before starting a phase (candidate orphaned work) and after every sub-agent return (a dirty tree mid-execution) — see `### Interruption and recovery reference`.

### Interruption and recovery reference

Two checks run every time; the full scenario table, with what to do in each case, is in `recovery.md` alongside this file. Read it whenever either check fires or Step 4 points to it.

- **Before starting a phase**: run `git status --short`. Uncommitted changes in a pending phase's file scope are candidate orphaned work from an interrupted session: never commit them, and never assume the phase is done because its edits are present.
- **After every sub-agent return** (implementation, review, QA or doc-impact): run `git status --short`. Changes to files outside the current phase's file scope mean STOP and show the user the file list. Never discard, stage, or treat them as noise; they may be another agent's work.

### Step 2: Analyze prior review findings

For a project file, read prior findings at every severity. Verify each against the current code, update its Resolution under Step 7, and report fixes or disputed findings with reasons. Implement valid outstanding fixes within scope; only the user can accept dismissal. Inline plans have no review log.

### Step 3: Verify prerequisites

Check prerequisite phases, current-state assumptions and External Dependencies & Costs. Obtain confirmation for any required external prerequisite still unconfirmed. Persisted-data, infrastructure and operator rollout changes need explicit migration, cutover and cleanup phases where applicable. Stop for a missing prerequisite or incomplete operational plan. Parallel groups wait for prerequisites of every member.

**Partial execution (agent half, user half)**: complete and tick independently runnable pre-flight work. Record outstanding user actions, then stop before Steps 5–8. Commit `docs(<plan-slug>): partial progress, user half pending`. Put the phase number in the body so qvalidate cannot pair the phase early. Resume here after confirmation.

### Step 4: Implement the phase

Implement the phase's agreed behavior, verify its exit criteria and record divergences. Choose implementation details within the approved scope. Follow the project's `## Doc & Test Guidelines` and its test execution instructions.

- Light and inline plans run in-session. For Standard/Major, dispatch a fresh implementation agent with the project file, phase, literal slug, scope, applicable governance and acceptance criteria. Identify sampled or assumed facts and supply the evidence for constraints. The orchestrator owns project-file bookkeeping.
- Grant implementation, test execution and project-file checkbox edits only for verified criteria in the current phase. The implementation agent commits only implementation paths, never the project file, and never pushes. Restate in each commit-capable brief, including re-spawns: no AI or agent attribution or provenance of any kind, no co-author trailer naming a model or tool, no Claude-Session trailer or session URL, and no “Generated with” line regardless of the harness template. Parallel groups follow the stricter ownership rules below.
- With a project file, Light, Standard and Major use separate code and plan commits. For a truly inline plan, use a single `feat(phase-N): ...` commit. Apply the repo's own convention where specified.

**Test-writing nudges**: include these in executable-code briefs and apply them in-session. Target one to three plausible failures using asymmetric inputs or both sides of a boundary. Assert observable behavior using expected values from the spec or an independent derivation. Use structured inputs that reach the intended path. Negative checks need a positive control, and acceptance tests must fail on earlier behavior for the intended reason. List any mutated guards and their results in `tests.detail`. Justify changed expectations with the spec; otherwise preserve the test and escalate the divergence. Fix flakiness at its cause. Document the capability behind a skip, evidence for a timeout increase, or coverage lost by deleting a test.

**Test runs**: per phase, run the tests that cover what changed, in the repo's CI environment. Run the repo's full CI test command once, at Step 9, and earlier only for an exit criterion that names it. Do not re-run a passing check unless the code it covers changed or a step here requires it, because repeats add waiting time and no evidence. For migrations, security gates and hard-to-reproduce bugs, check as much as the risk needs. Project test instructions take precedence. Include this in every implementation and fix brief.

**Sub-agent return transport format**: require a fenced JSON block with the fields below, then `## Change description` and the paragraph Step 7 records verbatim. A malformed or incomplete required return blocks the phase pending re-spawn.

**Sub-agent structured fields** (all required in the JSON block, except the one marked optional):
- `status`: `completed` | `blocked`
- `exit_criteria_ticked`: expected total of verified `- [x]` boxes in this phase after the update, including previously satisfied criteria on resume. Count each criterion once.
- `exit_criteria_deferred`: list of `{criterion, target_phase, reason}` (empty if none)
- `divergences`: list of `{summary, rationale}` (empty if none)
- `tests`: `pass` | `fail` | `not_run`, with a `detail` string (brief). `not_run` is valid only when no test applies or the environment cannot be started from the workspace; a startable environment is started, not skipped (`shared/skills/qqa/SKILL.md § BLOCKED handling`).
- `commit_sha`: SHA of the code commit produced (empty string if no commit, e.g. on blocked status)
- `memory_relied_on` (**optional**; missing = `[]`): headings of the memory entries this phase actually applied — quoted or acted on — never every entry that loaded. Feeds Step 7 item 3's `Memory relied on` header line.

**Orchestrator hands-off policy**: inspect the resulting diff and verification. Run any safely executable recipe or snippet the agent says it authored rather than transcribed before accepting it. For a faulty commit, re-spawn for fixes or present it to the user. Do not silently edit or rewrite the agent’s commit.

**Interruption and recovery**: for a missing return, unfinished edits or an unpaired code commit, use `shared/skills/qdev/recovery.md`. A results-only phase returns an empty `commit_sha` and Step 7 records `(code: none)`.

**Exit-criteria ticking (Standard/Major only)**: tick each verified criterion as it is satisfied. Cite the user turn for `User acceptance:`. For a criterion requiring a push, wait for green CI or record each failed job and its cause. If an agent returned verified criteria for transcription, apply its ticks in the same turn at Step 7. Light uses narrative verification; incidental checkboxes do not create a Step 8 hard gate.

**Parallel execution flow**: parallel agents report satisfied criteria and changed paths without editing the project file or committing. Apply the Multi-agent execution reference.

### Step 5: Sub-agent review

Use `shared/skills/qreview/SKILL.md` in library mode for the `/qdev Step 5 (per-phase)` call site. Supply phase scope, diff, plan, governance and the Step 1 effort. Pass the expected phase total for `phase-count`. If ticks await Step 7 transcription, name the specific criteria and mark the count check pending. Review their evidence now and run the count after transcription.

Ask for independent findings on the implementation and its exit criteria. The Progress Tracker, Status and Implementation Divergences entries are due at Step 7. Use qreview’s selection, dispatch, severity and health rules. A missing return supplies no verdict: apply its Sub-agent unavailability gate before merging results or deriving health. Step 6 consumes merged findings; Steps 7 and 8 recompute health from current resolutions.

**Skip rule (per-phase only)**: defer to Step 9 only if no new executable code or test fixture was added and the change is mechanical parity with a reviewed sibling, a single-file prose edit of at most 30 rendered content lines, or a single SKILL.md, AGENTS.md or TEMPLATES.md section update with no logic change. Record `Per-phase review deferred to Step 9: <reason>`. Step 5b still runs. For parallel reviews see `shared/skills/qdev/parallel-execution.md`, item 5.

### Step 5b: QA verification

At every tier, including deferred phase review, automatically invoke `/qqa` for a case-sensitive `[QA]` heading. Without the annotation compare the actual changed paths with the phase description and exit criteria. If either indicates a runtime surface (including agent prompts), ask whether to run QA; record the decision. Record SKIP when no runtime surface exists.

Pass the Verification section. For each surface type, request the exit criterion's happy path and one error probe. Light/inline invokes QA in-session. Record PASS or SKIP in the notes, including an annotation mismatch when applicable. FAIL stops continuation and enters Step 6 at Medium severity or higher. Escalate BLOCKED and unknown verdicts; rerun after resolution or record BLOCKED (user declined), the reason and the closing QA check. Step 9b independently exercises integrated surfaces.

### Step 6: Auto-fix and iterate

Use merged Step 5 findings and Step 5b QA failures. Derive severity and health under qreview; only the user may accept a finding.

1. **Auto-fix or escalate**. Fix clear, in-scope issues at any severity. Send a High or Medium finding you believe is wrong through qreview's Verification phase first. Escalate trade-offs, disputed Low findings, High or Medium findings it did not refute, unsupported changes to test expectations, any weakening of an approved decision or criterion, and decisions the plan left open. Present the finding, its evidence, and the observable effect of each option. Report unrelated issues without repairing them.
2. **Apply fixes**. For Standard/Major re-spawn the implementation agent with its Step 4 contract and the merged findings. Light/inline fixes run in-session. Trace every consumer of a changed shared value; verify a proposed root cause against the observed symptom. Justify every changed test expectation.
3. **Re-review** the updated code with the original reviewer roles. For a fix touching a security, leakage-detection or input-validation gate, raise the re-review to full effort. Follow qreview’s unavailability gate on missing coverage. **Low-only short-circuit**: if all findings were Low and all fixes purely mechanical, log why cycle 2 was skipped. For governance-only changes, clarifications that add no rule or behavior qualify. Review every behavior change.
4. **Cycle cap and regression escape**. Default to two cycles. If cycle 2 introduces a new High, stop with the previous accepted commit, regression evidence and new SHA for the user’s decision. Never roll back or silently patch the commit.
4a. **User cycle-cap override**. An explicit or standing cap (Step 1) replaces the default here and at Step 9. Under a cap, fix an all-Low re-review and close without a cleanup prompt. Changes to behavior still require an independent review of the fix and surrounding context, even after the cap. Substantial new code gets the normal phase review. Run an interrupted phase’s review on resume before Step 7.
5. **Post-cycle-cap user-directed cleanup**. Show the latest reviewer verdict and counts by severity across rounds. For remaining in-scope findings offer Fix now, Accept and note, or Open follow-up plan. Recommend fixing unless a concrete reason favors another decision. Batch approved fixes in one re-spawn and re-review. Record actual decisions under Step 7. Parallel groups use `shared/skills/qdev/parallel-execution.md`, item 6.

### Step 7: Update the project file (orchestrator-owned)

The orchestrator alone updates and commits the project file. For parallel work follow item 7 of the parallel reference.

1. Tick completed tasks. For Standard/Major run `shared/skills/qvalidate/scripts/qvalidate.py` in the playbook venv with `--phase N --expect-ticked <exit_criteria_ticked>`. On `phase-count` mismatch compare checkbox edits with the implementation, then re-spawn or escalate per qvalidate’s Failure semantics before committing. Light uses narrative verification.
2. Write `Implementation (YYYY-MM-DD, code: <sha-short>)` followed by the agent’s `change_description` verbatim. For Light write the notes directly.
3. Set status to `In Progress` and name any outstanding rollout. In the `Memory relied on` header merge only headings the implementer or orchestrator actually used, copied from the source if available; preserve unresolved headings as returned. Deduplicate and insert after Scope or replace `none` only for a nonempty union. Follow `shared/skills/qplan/TEMPLATES.md § Status Grammar`.
4. Record divergences and rationale. Capture governance violations, blocked QA and spec deviations under `## Harness Improvement Opportunities`. For each `execution-contingent` item due now, record the observed result and transfer the settled decision into Design Decisions (Light: into its step). An open choice retains its label and blocks Step 8.
5. Update outstanding review resolutions with verified fixes or the user’s decision.
6. **Deferred exit criteria (Standard/Major only)**: after attempting an in-scope fix, the orchestrator alone adds `- [ ] (deferred from Phase N) <criterion>` to an appropriate future phase and records it in the originating notes. Verify or extend the receiving phase’s file scope and identify any addition. This also handles findings outside the current phase but within the plan. Escalate if there is no receiving phase. Deferral is one hop: if the receiving phase cannot satisfy the item, record a High, stop, and ask whether to resolve it or approve a follow-up plan.
7. **Append a review log entry**:
   ```markdown
   ### YYYY-MM-DD -- Implementation Review (after Phase N, persona: <name or names>)

   Implementation health: Green/Yellow/Red.
   N findings (X High, Y Medium, Z Low).

   | # | Severity | Finding (one line) | Resolution (one line) |
   |---|---|---|---|
   ```

   **Resolution column values** (consumed by qreview's Verdict rubrics and qvalidate's `acceptance-evidence`):
   - `Fixed — <what was done>` once the fix is applied.
   - `Escalated — <recommendation>` or `Orchestrator: proposed-accept — pending user decision` while a user decision is outstanding. Surface both at the next gate.
   - `User: accepted — <decision and evidence>` only for an actual user decision. Cite the turn with its words or date and turn reference. For stage deferral use `User: accepted — stage-deferred: <stage> ("<user's words>", <YYYY-MM-DD>) — <reason>`. A follow-up number alone is insufficient. Never supply missing acceptance retroactively. Quote mentions of this label in backticks outside acceptance cells.

   Recompute health from the merged findings and current resolutions. Keep each Finding and Resolution to one sentence, up to 25 words. Put evidence, confidence and attribution to multiple reviewers below the table as needed.
8. **Commit project-file changes only** in the plan’s repo by pathspec: `docs(<plan-slug>): phase N progress (code: <sha-short>)`. For a store-backed plan use `git -C <plan-root>` and pass the code and plan repos as `--project-root` and `--plan-root` to qvalidate.

Skip project file updates for inline plans. Instead, present a completion summary: files changed, tests, divergences, follow-ups. (For the final phase, see Completion output in Step 9 which supersedes this format.)

If later rollout/migration/cleanup phases remain open, the status update and completion summary must say so explicitly using the state–detail form `In Progress — <what remains>` (for example, `In Progress — implementation complete, rollout pending`) per `shared/skills/qplan/TEMPLATES.md § Status Grammar`. Do NOT present the overall task as complete yet.

**Parallel groups**: see `parallel-execution.md`, item 7.

### Step 8: Auto-continue or stop

**Auto-continue** to the next phase if ALL conditions are met:
- Phase review health is Green or Yellow
- No unresolved High findings (evaluated against the merged findings list for 2+ persona reviews)
- All escalated or proposed-accept findings (any severity) have received a user response
- No blockers (user decisions, manual tests, external prerequisites)
- No pending rollout/migration/cleanup phases required for production correctness or deferred rollback-window cleanup
- Next phase prerequisites are met
- All exit criteria for the just-completed phase are either ticked `- [x]` or explicitly deferred to a later phase (Standard/Major only; Light's narrative Verification suffices)
- User did not request specific phases only
- QA verdict is PASS, SKIP or BLOCKED (user declined) — not FAIL or an unescalated BLOCKED
- No item labelled `execution-contingent` still names the just-completed phase (Step 7 settles each one; an item left is a blocker for the user)

Print a brief transition summary: `Phase N complete (<health>). Continuing to Phase N+1...` where `<health>` is the actual review health (Green or Yellow).

**Stop** when any auto-continue condition above fails, and also when:
- All phases are complete — proceed to Step 9 (Final review)
- Code-only phases are done but any rollout/migration/cleanup phase remains pending
- A qvalidate check returned FAIL (see `shared/skills/qvalidate/SKILL.md § Failure semantics`)
- A previously-deferred exit criterion has failed a second deferral (violates the one-hop cap)
- Sub-agent returned `tests: fail` for a Standard/Major phase (always a stop — do not auto-continue on a failing test run)
- Sub-agent returned `tests: not_run` for a Standard/Major phase without an accompanying rationale in the `detail` field (stop pending user acknowledgement; `not_run` with an explicit, user-visible reason such as "no tests apply to prose-only edits" is downgraded to a warning rather than a hard stop)

**Parallel groups**: see `parallel-execution.md`, item 8.

### Step 9: Final review

Always run a fresh independent final review, including on a previously completed plan. Use qreview library mode with the `/qdev Step 9 (final)` call site and Step 1 effort. Re-load the contract if context has been compacted. Prior approvals or anticipated context pressure do not satisfy this step.

#### Review scope

Supply the full change range and project file. Review across phase boundaries: trace changed producer/consumer contracts through normal entry points, look for unmet acceptance criteria or gaps in tests and documentation against the project's `## Doc & Test Guidelines` (honor waivers), and verify prior findings against their fixes. Inspect the work of phases whose review was deferred in full. Use phase verification evidence to focus effort on integration, uncovered behavior and regressions. Check outstanding criteria below before declaring completion.

Run the repo's full CI test command after the auto-fix loop closes and before Step 9b. A passing full run from an earlier phase counts if no code it covers changed since. Repeat it only if a later fix changes such code. A failure is a finding of at least Medium and enters the auto-fix loop. Escalate a failure that predates the plan, and a command that cannot run here, with what you tried. Skip it when the plan changed nothing the command covers.

Use qreview’s output contract, merge findings and apply Step 6’s fix/escalate rule. Derive health from current resolution states.

#### Legacy REVISIT marker resolution

For each old `REVISIT WHEN SUB-AGENTS AVAILABLE` marker, rerun with the original reviewers and standards. Replace the entry only after receiving the findings. Apply qreview’s unavailability gate to failed dispatches.

#### Deferred exit criteria roll-up (Standard/Major only)

Before declaring the implementation complete, enumerate all `(deferred from Phase N)` entries across the plan. Any that remain unchecked at the final review are treated as blockers requiring user decision: mark resolved, convert to a follow-up plan, or escalate. Do NOT silently accept unsatisfied deferrals.

#### Execution-contingent items (every tier with a project file)

Before declaring the implementation complete, search the plan for the label `execution-contingent` (`/qplan` writes it on each item that only partial implementation can settle; `shared/skills/qplan/SKILL.md` Step 2, Open items). Step 7 settles each item when its phase completes, so any item still carrying the label is a blocker requiring user decision, like an unchecked deferral. For a plan written before `/qplan` used the label, also read its Risk Assessment table and open questions for an item that only partial implementation could settle.

#### Auto-fix loop

Apply Step 6’s fix/escalate rule, review effort, cycle cap, short-circuit and cleanup decisions. At final review the orchestrator applies fixes directly and records decisions in the Post-Implementation Review entry. Stop when no unresolved High or auto-fixable finding remains, or escalate at the cap.

#### Step 9b: Exhaustive QA verification

Before the final commit invoke `/qqa` against the whole implementation, including on the all-phases-complete fast path. Pass the project file, all introduced or modified runtime surfaces, and request every topology with at least two probe categories per surface, one state-dependent, including adversarial cases. Include surfaces that passed phase QA. Start the application or service when possible; build and test results alone do not verify its runtime.

- PASS: record surfaces and probes. SKIP only when all changes have no runtime surface, for example plain docs or type declarations. Record `Step 9b skipped — no executable code in plan.` only in that case. Investigate any SKIP on a runnable surface as BLOCKED.
- FAIL: findings are at least Medium. Auto-fix or escalate, rerun QA once after fixes, then escalate remaining failures. Completion requires resolution or explicit user deferral for each.
- BLOCKED or unknown: follow `shared/skills/qqa/SKILL.md § BLOCKED handling`. Attempt viable bootstrap (including restart, required elevation or headless execution) and rerun once if a route was missed. Report attempts and missing prerequisites. Wait for the user’s decision before the final commit or archive handoff. Record any explicit acceptance as BLOCKED (user declined), with the reason.

Commit final fixes by pathspec using the plan slug, or `<type>: <description>` for inline plans. Do not push. If a final fix follows deployment, identify which generated copies require another sync. A deploy-terminal plan can perform the final review before deployment.

Append the review log entry using this template:

```markdown
### YYYY-MM-DD -- Post-Implementation Review

Overall implementation health: Green/Yellow/Red.
Personas: <list of personas used>.
N findings (X High, Y Medium, Z Low).
QA verification: PASS/FAIL/BLOCKED/SKIP (N surfaces verified, M probes executed).
Full CI: `<command>` -- pass/fail/not_run (<reason>).

#### Test execution summary

| Phase | Tests | QA | Notes |
|---|---|---|---|
| 1: <name> | pass/fail/not_run | PASS/FAIL/BLOCKED/SKIP | <reason for a gap> |

| # | Severity | Finding (one line) | Resolution (one line) |
|---|---|---|---|
```

Use phase test evidence and actual Step 5b verdicts. For Light/inline derive results from verification commands. When every phase was prose-only, with tests not run and all QA skipped, use `Test execution summary: all phases prose-only, no tests or QA applicable.` in place of the table. Put reviewer-specific attribution in the Finding cell only when needed. Follow qreview's Findings table format. Identify a standalone review of an already completed plan in the log.

**Completion output** (present to the user AFTER the Post-Implementation Review log entry is written and AFTER Step 9b QA and the auto-fix loop fully close):

1. **Test execution summary** — print the per-phase test results table as written in the review log entry above (or the single-line suppression note if applicable).
2. **Review findings** — summarize: N findings (X High, Y Medium, Z Low), overall health.
3. **Lifecycle handoff** — scan the project file for remaining `- [ ]` boxes; if any exist outside explicitly-deferred items, phases remain pending (do NOT suggest `/qclose`). For Light tier (no checkboxes), the handoff fires when the final phase's implementation notes are written and no rollout/migration/cleanup phases remain. When the condition is met: suggest `/qclose <plan-path>` as the next step. If pending phases remain, state what remains instead.
4. **Deploy-terminal addendum** — if applicable per the deploy-terminal rule above, flag the re-sync need.
5. **How to see it** — when reproduction is non-obvious (a browser flow, a specific invocation, a service that must be started), give the exact command or steps to observe the change working. Where Step 9b actually drove the surfaces, reuse its invocations; where it SKIPped or returned BLOCKED, give only commands you executed in this session. Omit where reading the diff is the honest answer, which covers most governance and prose changes.

For inline plans (no project file): print the test summary (table or suppression line), review findings, and — when reproduction is non-obvious — item 5's how-to-see-it, verbally. Omit the `/qclose` suggestion (no file to archive). This supersedes Step 7's brief inline-plan summary ("files changed, tests, divergences, follow-ups") for the final phase — Step 7's format still applies at intermediate phases before Step 9.

## Multi-agent execution reference

The parallel-group machinery (Standard/Major only) is in `parallel-execution.md` alongside this file. Read it in full when Step 1 detects that the next phases form a `[P:N]` group. Steps 4-8 cite its items by number.

**Brief violations**: when a sub-agent breaks its brief (for example it commits in a commit-suppressed re-spawn, or edits a file outside its scope), the orchestrator reports the violation to the user. It never ratifies the violation as accepted behaviour and never reuses it as precedent for later dispatches.

## Rules

Rules that are not stated in a step above:

- Report outstanding rollout, migration and cleanup. Seek a decision on issues outside the plan. Change future phases only for authorized deferrals or user decisions.
- Apply `shared/AGENTS.md § Commit Conventions`, `shared/AGENTS.md § Commit Safety` and `shared/skills/qvalidate/SKILL.md § Plan commit conventions`. Commit multi-line messages from a unique scratch file using `git commit -F <file> -- <paths>`. Check the committed subject. Do not push.
- Record friction in the project file under `## Harness Improvement Opportunities` per `shared/AGENTS.md § Harness Improvement Capture`.
- Apply the **Council-Enriched Escalation** rule in `shared/AGENTS.md` when escalating design trade-offs to the user.
