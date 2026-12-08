---
inclusion: auto
name: kiro-skill-mechanics
description: "Read when a skill dispatches review sub-agents through run_workflow on kiro-cli."
---
## Skill mechanics on kiro-cli

Where a shared skill's step runs through a different tool or file on kiro-cli. The skill's own rules apply unchanged.

### Reviews dispatched through run_workflow

For `/qreview`, including plan and implementation reviews, generate a `run_workflow` recipe with one independent reviewer per selected persona and its spawn brief. Use the shared effort rules for verification and the caller’s cycle cap. Workflow creation failures and errored or empty reviewer returns trigger `shared/skills/qreview/SKILL.md § Sub-agent unavailability gate`. Stop auto-continue until the missing review is resolved.
