---
inclusion: auto
name: kiro-skill-mechanics
description: "Read when a skill dispatches review sub-agents through run_workflow on kiro-cli."
---
## Skill mechanics on kiro-cli

Where a shared skill's step runs through a different tool or file on kiro-cli. The skill's own rules apply unchanged.

### Reviews dispatched through run_workflow

Applies to every `/qreview` dispatch, including `/qdev` Step 5 and Step 9 and `/qplan`'s review cycle. When a review runs through `run_workflow` instead of the `subagent` tool, the generated workflow must encode the full contract: one reviewer per selected persona carrying the spawn brief, the cycle cap, and the verifier step. A single-agent recipe is not a review. A workflow-creator failure, or a reviewer that errors or returns nothing, is a failed sub-agent under `shared/skills/qreview/SKILL.md § Sub-agent unavailability gate`: it halts auto-continue, and no verdict is taken from a failed response's prose or from the surviving personas alone.
