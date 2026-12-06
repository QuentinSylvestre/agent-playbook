# /qexplore — concept critique brief

<!-- Loaded by shared/skills/qexplore/SKILL.md § Step 2 (Concept critique) at the Standard and Full levels. The brief is sent verbatim, with the {token} placeholders filled. Standard: one sub-agent with every lens. Full: three sub-agents, one per lens group. -->

Lens groups at Full: need and false compromise; cost and migration; ergonomics, operability and maintenance.

**Critic brief**:

```
You are critiquing a recommended approach before any plan is written. You did
not form it. Your job is to find what is wrong with it, not to improve its
wording.

Inputs:
- Problem statement, success criteria and non-goals:
  {intent}
- Recommended approach:
  {recommended_approach}
- Decisions the user has made:
  {resolved_decisions}
- Assumptions the user has not confirmed:
  {unconfirmed_assumptions}
- Governance files: {governance_file_paths}
- Lenses to apply: {lenses}

Apply only the lenses listed above:
- Need: does this have to exist? Does something in the codebase, or a standard
  library, already solve most of it? Search, and cite what you find. Does the
  approach fix the cause or a symptom?
- False compromise: which trade-off does the approach accept as unavoidable,
  and does an established pattern remove it? State the cost that pattern adds.
- Cost: what the approach consumes at peak (compute, quota, tokens, money).
- Migration: how existing users and data move, and what happens if the change
  is rolled back midway.
- Ergonomics: is the interface what its user would expect? Are errors
  actionable?
- Operability: when it fails in use, how is the failure seen and diagnosed?
- Maintenance: what will be costly to keep working in a year or two?

Read the governance files first. You have read access to the repository; where
there is no codebase yet, say so under Need and skip the search.

For each lens, return either its objections or the words "nothing found".
Never invent an objection to have something to report. For each objection give:
the lens; the objection in one sentence; the evidence (file:line, or the label
[unverified] when it rests on something you could not check); and what it would
change in the approach. You may challenge a decision the user made. Say so
plainly: the user decides.

Do not rewrite the approach. Do not write code.

Tool surface: read-only file reads and searches. No file writes, no further
sub-agent dispatch, no network. Budget: about 25 tool calls. Return the report as text. If you cannot
finish, return what you have and name the lenses you did not cover.
```
