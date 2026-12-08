---
name: qreview
description: Review pending changes or a draft plan against the playbook's review personas and standards. Use as a shared library called by /qdev and /qplan, or invoke directly to review pending diffs.
argument-hint: "[<plan-path>]"
---

# Review

## Your role

Read the target and determine its scope and requested effort. Use an independent reviewer for both diffs and plans. Standalone review reports findings. The lifecycle caller owns fixes and the project file.

Callers cite the sections below by name per `shared/AGENTS.md § SKILL.md Authoring`.

## 1) Personas table

**Senior engineer** is the canonical fallback when no domain-specific persona dominates; **Maintainability reviewer** remains for explicitly chosen code-clarity reviews (refactors, naming-heavy changes). **Architect** evaluates structural fitness and whether abstractions earn their complexity; **Senior engineer** evaluates integration health, delivery completeness, and broad proportionality.

| Persona | Focus area |
|---|---|
| Security auditor | Authentication, authorization, input validation (injection surfaces), secrets, attack surface (CORS/CSP defaults, timing attacks, mass assignment) |
| Performance engineer | Latency, throughput, memory (leaks, cleanup), algorithmic complexity (N+1, redundant work), caching, missed concurrency (TOCTOU) |
| End-user advocate | Usability, error messages, edge cases from user perspective, accessibility |
| Reliability engineer | Failure modes, error handling (silent swallowing), recovery (timeouts, retries, circuit-breakers), idempotency (a re-run, or a crash midway, leaves a correct state), observability, resource leaks |
| Maintainability reviewer | Code clarity, naming, coupling (leaky abstractions), test coverage, future extensibility (redundant state, reuse) |
| Domain expert | Business logic correctness, domain terminology, regulatory compliance |
| Senior engineer | Cross-cutting integration health, plan/intent compliance, code completeness (no dead code or dangling wiring, cleanup paths), test adequacy (failure-mode coverage; a negative or acceptance check that could not fail), broad pragmatism |
| Architect | System structure, component boundaries (SRP), dependency direction, abstraction layering, interface contracts (caller coordination), scaling readiness, over-engineering detection (YAGNI), scope creep, wrapper/proxy delegation correctness |

Add project-specific personas as needed.

## 2) Persona-selection rules

At Standard effort start with one independent Senior engineer. Give them the risk question most relevant to this diff or plan. Add a specialist only for a distinct question that needs independent expertise. Name that question in the brief. Include a Security auditor for a security-sensitive plan and a Domain expert for a plan implementing a formal standard. A plan reviewer checks for gaps even when no separate Architect is assigned.

Light uses one Senior engineer. Full uses at least four independent personas including a Senior engineer and the relevant specialists. Explicitly requested specialists participate.

## 3) Sub-agent fan-out rules

Dispatch one fresh reviewer per assigned persona. Keep reviewers independent of the author and of each other. Follow Mutation-testing isolation below when a brief allows temporary edits.

## 4) Effort tiers

Default to Standard. Light returns the four highest-severity behavioral findings and discloses overflow. Standard has no cap. Full adds the techniques, independent verification and completeness critic in `shared/skills/qreview/full-effort.md`.

An explicit user effort binds every review and re-review in the run until the user changes it. A project file’s Execution line sets effort for `/qdev` reviews. “Max” means Full.

## 5) Standards union

Use the applicable subset below. Check claims against the actual artifacts.

- **Plan compliance** — Check the phase's scope, tasks, exit evidence and recorded divergences.
- **Code quality** — Inspect real error paths, project conventions and packaging of runtime assets.
- **Test coverage** — Verify claimed protection by temporarily mutating the behavior and seeing its test fail. Prioritize guards the author did not mutate. Record any check you could not run.
- **Backwards compatibility** — Trace changed behavior from its callers, including existing persisted inputs and defaults.
- **Documentation** — Check planned updates and the project's Doc & Test Guidelines. A waiver removes this standard's doc/test policy checks. Where the heading is absent use the plan's recorded Open items policy.
- **External dependencies** — Verify provisioning, configuration and outstanding rollout, migration or cleanup work.
- **Correctness** — Verify cited paths, interfaces, dependency order and agreement with resolved exploration decisions. Contradictions with a resolved decision are High. After changing parallel annotations run `qvalidate`'s `parallel-symmetry`.
- **Completeness** — Trace each requested outcome to a phase and a check that would fail if that outcome broke. Verify the gate actually exercises the changed path. Cover affected consumers, tests, docs, persisted data, cutover and cleanup where relevant. For formal standards check mandatory elements and external validation.
- **Feasibility** — Check phase prerequisites, sequencing and estimates.
- **Risk** — Inspect credible security, concurrency and behavioral failure paths.
- **External readiness** — Identify infrastructure and migration prerequisites, operators, environment order, rollback, cutover validation and deferred cleanup.
- **Cost impact** — Flag material one-off and recurring costs, including agent calls. Check approval where required.
- **Exit-criteria integrity** — For Standard/Major implementation check evidence for every tick, flag satisfied unticked items, and run `qvalidate` with `--phase N --expect-ticked <implementer's exit_criteria_ticked>`. When Step 7 transcription is pending, audit the named criteria against the diff now and run the count only after the ticks are written. A count mismatch then is High. Compare checkbox deltas with the code commit and follow `shared/skills/qvalidate/SKILL.md § Failure semantics`.
- **Proportionality / Leanness** — In instructions and plans flag redundant guidance and unnecessary prescriptions. Preserve authorization, behavioral contracts, data integrity and non-obvious procedures.

## 6) Verdict rubrics

Canonical definitions for the two verdict vocabularies this skill emits. Callers and
other skills cite this section by name; no other file may define these terms —
subordinate one-line domain glosses that cite this section and illustrate (never
re-level) are permitted.

### Severity anchors

Severity ∈ {High, Medium, Low} (closed set; an out-of-set or missing value is treated
as High and the labeling failure surfaced).

- **High** — breaks a core capability of the change's consumers, loses or corrupts
  data or state, creates a security exposure, or violates a stated plan decision,
  invariant, or governance contract.
- **Medium** — degrades a real path with a workaround; drifted or incomplete behavior
  that does not block core use; a gap that will predictably surface as a defect.
- **Low** — cosmetic, minor friction, or an improvement opportunity with no
  behavioral consequence.

### Scoring discipline

- **Worst instance, not the mean**: a finding's severity is that of the worst
  concrete instance it covers, not an average over its occurrences.
- **Tie-break upward (single-reviewer rule)**: when genuinely torn between two
  adjacent levels after assessing actual impact, assign the more severe. Distinct
  from the cross-persona merge rule (Sub-agent execution keeps the highest severity
  when deduplicating across reviewers) — that rule reconciles multiple scorers; this
  rule resolves one scorer's uncertainty.
- **Never re-score toward a preferred verdict**: severity is assigned once, from the
  anchors; it is never adjusted afterward because of the health rating, gate outcome,
  or workload it produces.
- **Class floors**: where governance maps a finding class to a fixed severity (e.g.
  /qqa FAIL findings entering /qdev's fix loop → Medium; invariant regression → High), that mapping is a
  floor — the anchors may escalate an instance above it, never below. High-mapped
  classes are unaffected (already maximal).

### Override discipline (justified overrides)

A finding may be closed other than by a fix only through a recorded, reasoned
decision: `User: accepted — <user's reason>` (see the `Resolution column values`
block in /qdev Step 7, project-file update) is the justified-override audit
category, greppable as such. The cell cites the user turn as it is written (a quote,
a `YYYY-MM-DD` date, or a turn or decision reference); `qvalidate`'s
`acceptance-evidence` check FAILs one without it, and no marker is added to an
existing row the user did not give. Wherever you mention or quote the label (a
Finding cell, prose), write it in backticks, since plain text there is a hit; never
backtick it in a cell that records an acceptance, whether a Resolution or a
decisions-table cell. A finding dismissed, downgraded, or waved through
without a justification string is itself a finding (Medium floor) in the next review
that observes it — reviewers carry this audit duty via the Spawn brief contract. The
same convention governs guard-script overrides — owned by the Guard-override
discipline paragraph in `shared/skills/qvalidate/SKILL.md § Failure semantics`.

A finding closed this way that leaves a future action item — a fix not applied now
but worth tracking — must also get a one-line pointer in the project file's
`## Follow-up Work (Deferred)` section (`shared/skills/qplan/TEMPLATES.md § Follow-up
Work (Deferred)`; create the heading if absent). A closure with nothing left to act
on later (the design is intentional, no future action needed) does not require an
echo.

A delivery stage (for example a time-boxed pilot versus production) never changes a finding's severity and never removes a finding from the reviewer's return: severity comes from the Severity anchors alone, and Silent-drop prevention still applies. The stage changes only the disposition. When the project file, a `human:`-verified entry in the project's memory, or the user states a delivery stage, the caller puts it, with its source, in the Spawn brief, and the reviewer still reports every candidate. A finding that meets no Medium or High anchor and only hardens an edge the stage does not need (an improbable input, scale beyond the stated horizon) is rated Low, labeled `stage-deferred`, and closed as `User: accepted — stage-deferred: <stage> ("<the user's words>", <YYYY-MM-DD>) — <reason>`, whose quote and date cite the user turn it records, with a one-line pointer in `## Follow-up Work (Deferred)` as above. A finding that meets a Medium or High anchor stays at that severity whatever the stage. Findings inside behaviour that a user decision added during the same review cycle are reviewed like any other finding. They are not counted as regressions of the earlier cycle.

### Health derivation

Implementation/plan health ∈ {Green, Yellow, Red} is **derived, not rated**: Red if
any unresolved High finding exists; Yellow if any unresolved Medium; Green otherwise.
The resolved/unresolved test is a total partition over Resolution values:
**resolved** = a Resolution beginning `Fixed` or `User: accepted`;
**unresolved** = everything else — an empty cell,
`Escalated` (a cell still reading Escalated records no user response; it is
rewritten when the user responds), `Orchestrator: proposed-accept — pending user
decision`, and any out-of-set value. An out-of-set value is additionally surfaced
as a Medium-floor finding per Override discipline; pre-plan legacy vocabulary
(`Noted`, `Resolved --`, free text) is a re-label, not a governance-contract
violation — it never triggers the High anchor's contract clause. The resolved-arm
prefix is a literal, case-sensitive token match on `Fixed` / `User: accepted`;
only the separator punctuation after the token varies. Health is a recomputable
function of the current merged findings and their resolution states, evaluated
fresh at each consumption point (per-phase log write, auto-continue gate,
parallel-group joint gate, final synthesis, library-mode plan-review return
(informational)) — never frozen at merge time. The rule applies identically to per-phase,
final, and plan reviews. The orchestrator computes it; review sub-agents do not
return a health rating — there is no separate health channel, so a reviewer's
residual or systemic concern must be expressed as a finding with a severity, or it
does not exist for gating purposes.

## 7) Subset declaration per call site

Each call site declares which subset of the Standards union above applies.

| Call site | Standards subset | Default effort |
|---|---|---|
| `/qdev` Step 5/9 (per-phase + final) | Plan compliance, Code quality, Test coverage, Backwards compatibility, Documentation, External dependencies, Exit-criteria integrity + Proportionality/Leanness (conditional: only when the reviewed diff touches a skill, `AGENTS.md` or prompt file; steering excluded, see below) | Standard, at every plan tier; the user may escalate a phase to Full |
| `/qplan` Step 4 (Standard/Major + Light) | Correctness, Completeness, Feasibility, Risk, External readiness, Cost impact + Proportionality/Leanness (conditional: only when the plan changes a skill, `AGENTS.md` or prompt file; steering excluded, see below) | Standard |
| `/qreview` user-invoked | Full union (all 14 standards) for completeness | Standard |

A project file's `Execution` header line, when present, sets the effort of `/qdev`'s reviews (`shared/AGENTS.md § Workflow`, One effort vocabulary); the defaults above apply without one.

`/qreview <plan-path>` reuses `/qplan Step 4 Standard/Major`'s subset (it is a plan review by another name); it is not a separate declaration. The conditional Leanness clause deliberately excludes steering diffs — steering restatement of shared content is sanctioned by the authoring boundary (`shared/AGENTS.md § Repository Layout`).

> **If this list changes, update the call site to match.** Subset declarations live in this single place — no duplication. Drift between caller prose and this table is a review finding.

## 8) Spawn brief contract

Provide the target paths, scope, expected commit or working-tree state, phase, governance paths, persona, risk question, standards subset and effort. Include the implementer's tick count when Exit-criteria integrity applies. Provide Severity anchors and Scoring discipline verbatim, plus Override discipline for project-file reviews. Include any stated delivery stage and its source.

- **Enclosing function scope**: read the enclosing function, including unchanged lines, then trace relevant callers and removed behavior. Read the diff and enclosing code before running checks. Check plan premises against the repository. For a plan with bugfix Invariants, a regression is High.
- **Silent-drop prevention**: report each candidate with a concrete failure scenario and its evidence. Distinguish a reproduced defect from a missing check and an unknown fact. When a plan names several fixtures, verify which fixture serves which criterion before claiming one is vacuous. If the mapping is unavailable, state the coverage question. Zero findings is a valid result. Revisit a path when evidence or scope is missing.
- Read governance first. Use read-only inspection and the runs required by the brief or standards. Never change HEAD in a shared checkout. In an isolated worktree select and verify the requested commit. Only a targeted temporary mutation and the assigned scratch report may be written. Restore the exact original content after a mutation. Reviewers cannot delegate.
- Return severity, location, consequence, evidence and recommendation, plus the exit-criteria audit when applicable. State coverage limits. If a scratch report cannot be written, return text for the caller to save. Apply the Light cap or Full brief additions for that effort.

## 9) Sub-agent execution

Announce effort, reviewer count and their questions. Merge duplicate findings at the highest reported severity and credit the contributing reviewers. Preserve the raw findings with the synthesis.

**Mutation-testing isolation**: when Test coverage or Completeness applies, give concurrent reviewers separate working copies pinned to the reviewed state. Run reviewers sequentially for an uncommitted diff or when isolation is unavailable. Remove any temporary review worktree and branch after review.

## 10) Verification phase

At Full effort apply the independent refutation procedure in `shared/skills/qreview/full-effort.md` to single-source findings. For a plan, give the verifier the plan and cited repository sources. Refutation requires quoted evidence that contradicts the finding, proves the scenario unreachable, already addresses it, or establishes that it has only stylistic impact. A deliberate deferral names where the decision will be made. Missing implementation alone leaves a credible design gap plausible. Keep confirmed and plausible findings.

## 11) Completeness critic

At Full effort run the advisory critic in `shared/skills/qreview/full-effort.md` after verification.

## 12) Findings table format

The standard findings table is 4 columns:

| # | Severity | Finding | Resolution |
|---|---|---|---|

Each Finding cell is one prose sentence, ≤25 words; each Resolution cell is one prose sentence, ≤25 words. If a finding needs more, move detail to the prose body below the table. Quote sub-agent prose only when the finding's wording is essential.

When 2+ personas surface findings, an optional **Persona** column may be added to attribute findings after merge (per Sub-agent execution above). Identical findings raised by multiple personas are merged into one row; record the contributing personas in the prose body below the table if it matters for traceability. 1-persona reviews omit the Persona column — attribution lives in the heading line.

## 13) Sub-agent unavailability gate

If dispatch actually fails, stop and report the failed reviewer and missing coverage. Ask Retry / Skip review for this phase / Abort. Only an explicit Skip may enter the log as `Review skipped (sub-agent unavailable, user approved) -- persona(s): [planned list].` The author cannot substitute self-review. Resolve existing legacy REVISIT markers through `/qdev` final review or `/qclose`; never create one.

## 14) Library mode contract

Before constructing briefs, have these rules in active context. The caller supplies the target, scope or phase, governance paths, persona set, standards subset and effort (default Standard). Return merged findings, derived health, the applicable exit-criteria audit and, for Standard/Major plans when requested, the cold reader’s paraphrase and gaps. The caller owns fix cycles, the project file and per-phase skip decisions.

## 15) User-invokable mode

- `/qreview` reviews changes since the merge base, including staged, unstaged and untracked paths (`git ls-files --others --exclude-standard`). Apply `--scope <path>` to all of them when supplied. Exclude credential-shaped names, generated files and binaries without opening them. Name omissions and provide remaining paths to reviewers. Review working-tree content in place, sequentially when mutation isolation requires it.
- `/qreview <plan-path>` uses the plan standards and risk-based selection above. Run the Cold read once for Standard/Major plans and report its paraphrase and gaps.

Return findings only. If nothing remains after exclusions, report “no changes to review” and the omitted paths.

## 16) Cold read (plan targets)

**Standard and Major plans only**, once, on the plan text as it stands when the caller's review loop ends. It tests whether the plan stands alone for the fresh implementer `/qdev` will give it to. Every persona can read the repository and so can fill a gap in the plan without noticing; this reader is told to read nothing but the plan.

The cold reader is one fresh sub-agent and is not a persona: it does not count toward a persona minimum or toward fan-out, and the Spawn brief contract does not apply to it. Write a copy of the plan holding only its header, Intent and planning sections (no Review Log, Progress Tracker, implementation notes or Harness section) to the session scratchpad, and send this brief with the Severity anchors and Scoring discipline appended verbatim:

```
You are a cold reader of an implementation plan. You have never seen this
project. You do know software engineering in general.

Read ONLY this file: {plan_copy_path}
Do not open any other file, search any repository, use the network or dispatch
other agents. The test is whether the plan stands on its own.

1. Paraphrase, in your own words, under two headings: "What this plan changes"
   and "How the current system works, according to this plan". Two to five
   sentences each. Name any part you cannot paraphrase.

2. List the gaps. A gap is an open choice that changes the required outcome,
   scope or risk, a contradiction (two parts of the plan
   disagree) or a missing step (a step needed to get from one stated state to
   the next is absent). A fact the implementer could find by opening a file the
   plan names is a look-up, not a gap. A choice the plan labels
   execution-contingent, or defers while naming the phase that decides it, is
   not a gap either. Leave implementation choices open when a stated constraint
   and acceptance check distinguish valid solutions. Flag a term only when it is specific to this project,
   never explained, and needed to act.

Return the gaps as a table `# | Severity | Finding | Recommendation`, one
sentence per cell, quoting the plan's words in the finding. Score with the
anchors below; an open choice is at least Medium. Report every High and Medium
gap you can name a consequence for, and at most your five most useful Low
ones, saying so if you had more. If there are none, say "no gaps found". Never
invent a gap.

Budget: about 8 tool calls. If you cannot finish, return what you have and say
which part of the plan you did not read.
```

Returns and handling:

- It returns the paraphrase and the gaps table. An open outcome, scope or risk decision that the implementer must settle is at least Medium (a class floor, per Verdict rubrics).
- Discard, and say so, any gap that cites something outside the plan copy: the reader used context it was told not to use.
- What is done with the gaps belongs to the caller. `/qplan` gives them a fix pass (its Auto-fix loop). In user-invoked mode they are reported with the paraphrase and nothing is edited.
- Whoever handles the gaps never closes one by arguing the reader should have understood, and never adds text whose only reader is the cold reader.
- Show the user the paraphrase verbatim in the report, with one line naming any difference from the Intent that you see. Do not store it in the project file.
- A failed reader follows the Sub-agent unavailability gate.
