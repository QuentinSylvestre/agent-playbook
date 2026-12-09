# /qdev — multi-agent (parallel group) execution

<!-- Read from shared/skills/qdev/SKILL.md when the next phases form a [P:N] parallel group. Item numbers are cited from SKILL.md Steps 4-8. -->

This section holds the parallel-group execution machinery linked from Steps 4-8. It applies to **Standard/Major tier only**. When the next phase(s) form a parallel group (detected in Step 1), follow these items:

**1. Construct parallel briefs**: For each phase in the group, build the standard sub-agent brief (plan path, phase number, governance files, `<plan-slug>`, authority grant) with these additions:
- **Cross-phase context block**: For each sibling phase in the group, include:
  - Phase number and goal (from the plan's `**Goal**:` line)
  - File-scope boundary: list of files the sibling will modify (from the plan's phase description or exit criteria)
  - Instruction: "Phase {N} is being implemented concurrently and owns these files: [{list}]. Do NOT modify these files. If you discover a need that crosses into Phase {N}'s scope, flag it as a divergence rather than implementing it yourself."
- **Exit-criteria ticking suppressed**: Leave the project file untouched. Return `exit_criteria_ticked` as the count of satisfied criteria and identify the corresponding criteria and verification evidence in `change_description`. The orchestrator applies those specific ticks after all phases return.
- **Commit suppressed**: Instruct each agent to leave changes unstaged, return its changed paths and `change_description`, and leave `commit_sha` empty. The orchestrator owns all commits for the group, including fix rounds.

**2. Dispatch**: Use the `subagent` tool with one stage per phase in the group, no `depends_on` between them (they start in parallel). Each stage's `prompt_template` is the constructed brief. Because parallel sub-agents do NOT commit (item 1), there is **no git-index race regardless of the dispatch mechanism** — the orchestrator owns all commits for the group and applies them serially (items 4 and 7). This keeps parallel dispatch safe under any sub-agent runner, including ones that share a single working tree and do not serialize shell access.

**3. Await and collect**: The subagent tool returns when all stages complete. Collect each stage's structured return (JSON block + change description).

**Partial-blocked handling**: If any sub-agent returns `status: blocked` while others return `status: completed`:
- Proceed with completed phases through Steps 5-7 (reviews, fixes, plan-updates)
- Present blocked phase(s) to the user as a blocker with the sub-agent's reason
- Do NOT auto-continue past the parallel group until ALL phases (including blocked ones) are resolved — group-aware auto-continue (item 8) gates on the entire group result

**4. Consistency check**: Before proceeding to Step 5, compare the **changed-files manifests** returned by all completed parallel phases for overlap (sub-agents have not committed yet — there is nothing to `git diff-tree`; use the returned path lists):
- If ANY file path appears in more than one phase's manifest: HALT. Report the overlap to the user. Present options: (a) discard the higher-numbered phase's working-tree changes (`git restore -- <its-files>`) and re-run it with adjusted scope, (b) accept the overlap and proceed (user acknowledges risk)
- If no overlap: proceed to Step 5. (Because nothing is committed yet, an overlapping phase is resolved by discarding working-tree changes, not by reverting a commit.)

**5. Parallel review**: Collect independent Step 5 findings for each phase. Serialize mutation-capable reviews across the whole group in a shared working copy. Concurrent reviewers need separate copies containing the complete uncommitted state under review.

**6. Auto-fix**: Apply Step 6 to each phase. Disjoint fixes may run concurrently. Every mutation-capable re-review needs exclusive use of the shared working copy, including a pause in other fixes and test runs, or an isolated complete snapshot as in item 5. Fix agents leave their changes unstaged and return updated file manifests and change descriptions. The orchestrator commits the final state in item 7.

**7. Serialized commits + project-file updates**: Process Step 7 for each phase sequentially (phase-number order). Because parallel sub-agents did NOT commit (item 1), the orchestrator authors BOTH commits per phase, serially — no index race. For each phase the orchestrator:
  0. **Stages and commits that phase's code** (using the phase's changed-files manifest as the pathspec): `feat(<plan-slug>): phase N — <desc>` (or another appropriate type). The commit is orchestrator-authored but the `change_description` it summarizes is the sub-agent's. Capture the resulting `<sha>`. This is the parallel-mode substitute for the sub-agent's code commit; the same message format keeps qvalidate's `commit-pairing` check able to pair the phase's `feat`/`docs` commits.
  1. Applies the verified criteria named in the phase report and checks the total against `exit_criteria_ticked`.
  2. Adds implementation notes for Phase N (the sub-agent's `change_description`, verbatim)
  3. Applies deferred exit criteria — **cross-deferral check**: if any deferral targets a phase within the same parallel group, HALT and escalate (phases were not truly independent)
  4. Appends review log entry for Phase N
  5. Commits the project-file changes only: `docs(<plan-slug>): phase N progress (code: <sha>)` referencing the step-0 SHA
  6. Repeats for next phase in the group

  **Per-phase commit-pairing constraint**: each phase in a `[P:N]` group MUST produce its own separate `docs(<slug>): phase N progress` commit. Do not combine multiple phases into a single docs commit (e.g., "docs(<slug>): phases 2&3 progress") — `/qvalidate`'s `commit-pairing` check depends on per-phase correspondence between `feat` and `docs` commits.

**8. Group-aware auto-continue**: After Steps 5-7 complete for ALL phases in the group, evaluate auto-continue:
- If ANY phase has Red health, unresolved High findings, or pending escalations or proposed-accept proposals → STOP
- Step 8's other conditions apply to every phase in the group
- If ALL pass → auto-continue to next phase/group
- Transition summary: `Phases N,M complete (<health summary>). Continuing to Phase P...`

**9. Parallel dispatch summary** (observability): After item 3 returns, print a brief status block:
```
Parallel group [N,M] dispatch complete:
  Phase N: <status> (sha: <short>, <duration>)
  Phase M: <status> (sha: <short>, <duration>)
```
