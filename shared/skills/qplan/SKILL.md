---
name: qplan
description: Write a phased implementation plan, scaling the template to match complexity. Use after /qexplore — explore first unless the user states they have already explored or supplies a complete intent file. Pass an existing plan path to review it.
argument-hint: "<work description or path to existing project file>"
requires: "qreview, qvalidate"
---

# Plan

## Your role

Produce a plan another engineer can implement and verify from the project file alone. Resolve decisions that affect the outcome, scope, compatibility, or risk. Leave implementation choices open wherever the plan states the property they must preserve. Implementation belongs to `/qdev`.

## Input

$ARGUMENTS

## Mode detection

Read the supplied file first. Route an intent-only file, work description, missing path, or `from exploration` to **Create mode**. An existing plan with `## Resolved Decisions (re-plan handoff)` enters the revision sub-flow in Create Step 3. Otherwise an existing file with Implementation Phases, Design Decisions, Risk Assessment, or a phase heading enters **Review mode**. This includes numbered template headings and Light plans with Step-by-step and Verification.

## Create mode

### Step 1: Assess complexity

Use **Trivial** only for an unambiguous change a senior engineer can implement and verify in one focused session without a written plan. Exclude irreversible actions, external dependencies, migrations, manual rollouts and breaking changes. **Light** covers clear, narrowly scoped work in one component. **Standard** is the default for multi-file work with design decisions. **Major** covers architectural or cross-cutting work with significant dependencies. Choose the higher tier at an uncertain boundary.

### Step 2: Analyze the codebase and check governance

Read the relevant code, tests and project governance. Follow project-specific plan locations. Surface conflicts with governance before proceeding. If no exploration or intent file exists, gather the problem, success criteria and non-goals in one round of questions. For suspected fixes apply the Detection rule in `shared/skills/qplan/TEMPLATES.md § Bugfix Invariants Format`, including its follow-up. Preserve existing invariants verbatim, changing only their heading to the Light bullet format on a downgrade. For a user-perceived defect or replacement surface apply `memory/topics/ui-replacement-and-user-perceived-defects.md`.

**Exploration handoff.** Consume the 9-item Intent/Discovery contract. Preserve items 1–3 in Intent. Use patterns and constraints (4) to ground the design, risks (5) to set mitigations and stop conditions, and confirmed decisions (6) to constrain every phase. Use the recommended approach (8) to decompose the work and carry the QA environment (9) into Verification, including how to start and reach each surface. Transfer all content before removing the transient `## Exploration Discovery`. Override a resolved decision only with explicit user approval.

**Open items (7).** Check factual questions and unconfirmed assumptions against code or tests. Record verified answers and flag contradictions. Surface unresolved assumptions and decisions to the user. Route value trade-offs through `shared/AGENTS.md § Council-Enriched Escalation`. For an answer that depends on implementation, record the literal label `execution-contingent` and its deciding phase in Risk Assessment (Light: Verification). Record out-of-scope work in Follow-up Work (Deferred). Relocate each item before removing `## Open Design Items`. Only confirmed or independently verified decisions belong in Design Decisions.

**Source evidence.** Verify an inherited severity or confidence label against the cited evidence. For a sequel, locate predecessor plans in `plans/` and `plans/done/`. List confirmed predecessors in Intent by their Date headers, oldest first, and identify the earlier scoping miss using the earlier review or acceptance finding where available. Mark unconfirmed relationships.

**Doc & Test Guidelines.** Check for this section in the project's governance, including a pointer or waiver. If missing, propose the canonical default or pointer in `shared/skills/qplan/TEMPLATES.md § Doc & Test Guidelines`. Resolve its location per `shared/skills/qdream/memory-rules.md § Resolution contract`. Write it only on approval. Record an unanswered proposal as undecided and re-ask at the next planning step. Apply a user's contradictory task request and separately propose the specific durable policy change via `Save / Skip / Edit?`.

**Terminology.** For settled project terms from Discovery item 6, propose a definition and rejected synonyms in the existing Terminology section or its glossary. Follow `shared/AGENTS.md § Documentation Organization`. Ask before creating either artifact. Skip general vocabulary and a waived Terminology section. A declined governance proposal leaves no memory declination record.

### Step 3: Write the plan

For **Trivial**, give the goal, affected files, approach, verification and documentation impact inline. Perform the documentation check below, ask for confirmation and skip independent review, validation and commit.

For other tiers, read `shared/skills/qplan/TEMPLATES.md` and apply the matching template. Stop if unavailable. Use the project-governed plan location, otherwise the project-files Resolution contract. Use a self-descriptive `YYMMDD_UPPER_CASE_NAME.md`. Keep a valid existing name. Correct a malformed name before execution (drop the archive time suffix when present, use `git mv` for a tracked file and report both names). Keep the slug once implementation commits exist.

Preserve existing Intent and the Execution header. State the tier beside the user's execution choice and ask about conflicts. Change Exploring to Draft. Group work into independently verifiable outcomes. Choose boundaries around dependencies, approval gates and operational ownership. A phase should name the outcome, affected files, observable exit criteria and evidence a fresh implementer can obtain with the tools available at that point.

- Include tests alongside behavior changes and assess compatibility at every tier. Write migrations, backfills, environment cutovers, operator verification, rollback and cleanup as owned, ordered phases when applicable. Identify the actual capability a user step requires.
- Test an unverified design premise before committing dependent work to it. Put an early spike and a change-course gate in the plan. Record the identities of baseline findings and the size of samples. For a rule over a record store, scan the population for exceptions. Compare migrated verbatim governance quotes against their cited source.
- **Live-data & prose-phase discipline.** Cite live files by heading or unique string, including evidence citations. Confirm encoding or byte defects mechanically before planning repairs. For agent-facing prose require a blind scenario that tests what a fresh reader does. For a rejected approach, put one `Rejected: … Use instead: …` note in the affected phase.
- Specify what each artifact must do and how to verify it. Cite existing implementations. Where several implementations work, state the property that selects valid ones. A budget criterion cites the script reporting the current ceiling. Ensure the named operation can produce the required end state.
- Assess every executable phase under `shared/skills/qplan/TEMPLATES.md § QA Phase Annotation`. Mark independently testable runtime surfaces `[QA]`, including borderline cases. Omit it for docs/types-only phases or surfaces that need later work. For Standard/Major, optionally group independent phases under `shared/skills/qplan/TEMPLATES.md § Parallel Phase Annotation`. Require disjoint file scopes, no input/output dependency, reciprocal annotations and explicit file lists. Isolate timing measurements from competing work.

**Documentation impact.** After drafting, delegate a search for references to changed or removed code identifiers, constants, paths, operational interfaces, architectural terms and predecessor phase references in shared files. Cover tracked Markdown outside archived plans, the docs tree and other documentation formats. Return hits grouped by term and location. Disposition every hit as a phase-assigned documentation update or `false-positive` with a reason. Reuse the same enumeration for a citation or governance refactor's spike. A Trivial plan may do the search in-session.

Wire each assigned update into that phase's exit criteria (Light: Verification). Flag a document missing from its assigned file scope unless the row is marked `doc-table-only`. Follow the template's Documentation Updates format.

**Revision sub-flow.** Read the whole existing plan. Continue in place for the same task. Confirm scope expansion before appending phases, or replacement before overwriting a different task. Preserve completed work. Fold every `## Resolved Decisions (re-plan handoff)` entry into its destination, including changed approaches and stop conditions (Light: Context, Step-by-step or Verification). Remove the handoff only after transfer. Reconcile each prior Review Log finding against the revised text, identify the location of fixes and show outstanding items. Append a dated revision entry and take the revised plan through the same independent review as a new plan.

### Step 4: Sub-agent review cycle

Run `/qreview` for the plan target, passing the project file, governance paths, tier, requested effort and any concrete specialist questions. Select reviewers and standards using its library contract. Retain the agreed reviewers of an in-flight plan. For Standard/Major ask the reviewer to trace requested outcomes to achievable exit criteria, identify missing dependencies and verify whether proposed utilities or rules already exist. Supply the plan and acceptance criteria without the author's reasoning. Continue with **Auto-fix loop (both modes)**.

### Step 5: Report

Use **Report (both modes)**.

## Review mode

### Step 1: Read the plan

Read the complete project file, including scope, accepted decisions, previous findings and the Execution line.

### Step 2: Read the relevant codebase

Verify the cited files, anchors and current-state claims. Inspect adjacent consumers, configuration and tests needed to decide whether the phased work will meet the stated intent.

### Step 3: Per-persona sub-agent review

Use Create Step 4's independent review with the current project file as the target.

### Step 4: Auto-fix and iterate

Use **Auto-fix loop (both modes)**.

### Step 5: Report

Use **Report (both modes)**. Include readiness, remaining findings by severity and reason, and the review confidence.

## Shared subsections (Create and Review modes)

### Auto-fix loop (both modes)

Merge overlapping findings at the highest supported severity. Apply clear, low-risk plan corrections. Escalate any change to approved scope, business logic, a settled decision or a design trade-off. Offer `/qexplore <plan-path>` alongside an in-place fix for a High finding against the design itself. Record each finding and resolution in the Review Log using the `/qreview` findings table. A user-accepted resolution needs evidence of the actual user turn.

Re-review corrections under `/qreview` and stop when there is no unresolved High or auto-fixable Medium finding, up to three cycles. On dispatch failure follow `/qreview`'s Sub-agent unavailability gate. At ready state for Standard/Major, run its Cold read (plan targets) once. Fix gaps or escalate design choices. A fix that changes what a phase does requires one more independent cycle outside the cap or a user decision. Report when the cold read did not run.

### Report (both modes)

For a project file run `shared/skills/qvalidate/scripts/qvalidate.py` with the playbook venv before committing. Its applicable checks include `filename-grammar`, `status-grammar` and `sc-coverage`. Follow `shared/skills/qvalidate/SKILL.md § Failure semantics`. Commit the file per `shared/AGENTS.md § Commit Conventions` using `docs(<plan-slug>): <description>` under the default convention. Leave pushing to the user.

Give the path (or “inline plan”), cycles run, resolved findings, remaining decisions and blockers. For Standard/Major present the cold reader’s verbatim paraphrase and differences from Intent, or the reason it did not run. Recommend `/qdev <plan-path>` when ready.

## Rules

Apply `shared/AGENTS.md § Harness Improvement Capture` to friction observed during planning. On a long Claude Code session check `dream-manifest.py context --orchestrator` per `shared/skills/qdream/SKILL.md § Interpreter` before Step 1. Suggest `/compact` if over the limit (half the available context window). Skip this check where the command is unavailable.
