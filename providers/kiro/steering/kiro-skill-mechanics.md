---
inclusion: auto
name: kiro-skill-mechanics
description: "Read when a skill dispatches review sub-agents through run_workflow on kiro-cli, or when /qauto-research creates, detects or removes its Stop hook on kiro-cli."
---
## Skill mechanics on kiro-cli

Where a shared skill's step runs through a different tool or file on kiro-cli. The skill's own rules apply unchanged.

### Reviews dispatched through run_workflow

Applies to every `/qreview` dispatch, including `/qdev` Step 5 and Step 9 and `/qplan`'s review cycle. When a review runs through `run_workflow` instead of the `subagent` tool, the generated workflow must encode the full contract: one reviewer per selected persona carrying the spawn brief, the cycle cap, and the verifier step. A single-agent recipe is not a review. A workflow-creator failure, or a reviewer that errors or returns nothing, is a failed sub-agent under `shared/skills/qreview/SKILL.md § Sub-agent unavailability gate`: it halts auto-continue, and no verdict is taken from a failed response's prose or from the surviving personas alone.

### /qauto-research Stop hook

`shared/skills/qauto-research/SKILL.md § Step 10: Create hook` gives the Kiro hook as `hooks.stop` in `~/.kiro/agents/<agent-name>.json`. That is the **v2** path. On kiro-cli, use the **v3 standalone file** instead — KAS loads `<workspace>/.kiro/hooks/*.json` at every `session/new`, so the hook is workspace-scoped and survives agent-definition updates without touching the global agent JSON.

**kiro-cli hook file** (place at `<workspace>/.kiro/hooks/qauto-research.json`):

```json
{
  "version": "v1",
  "hooks": [
    {
      "name": "qauto-research auto-continue",
      "trigger": "Stop",
      "action": {
        "type": "command",
        "command": "powershell -NoProfile -Command \"if (Test-Path research.md) { $branch = git branch --show-current 2>$null; if ($branch -match '^research/') { Write-Output 'AUTO-RESEARCH ACTIVE: Read research.md and the last 10 entries of research-log.jsonl, check stop conditions (max iterations, max time, objective thresholds, plateau, consecutive crashes), and if not met, continue with /qauto-research run. If stop conditions are met, remove .kiro/hooks/qauto-research.json and report final results.' } }\""
      }
    }
  ]
}
```

On Linux/macOS replace the `command` value with the bash equivalent:

```bash
bash -c 'if [ -f research.md ]; then branch=$(git branch --show-current 2>/dev/null); if [[ "$branch" == research/* ]]; then echo "AUTO-RESEARCH ACTIVE: Read research.md and the last 10 entries of research-log.jsonl, check stop conditions (max iterations, max time, objective thresholds, plateau, consecutive crashes), and if not met, continue with /qauto-research run. If stop conditions are met, remove .kiro/hooks/qauto-research.json and report final results."; fi; fi'
```

**Trigger name**: `Stop` (PascalCase) is the canonical form. The v2 alias `stop` also works via `TRIGGER_ALIAS_TABLE`, but always write `Stop` in new files.

**Hook disabling** (when stop conditions are met): delete `<workspace>/.kiro/hooks/qauto-research.json`. The hook file is workspace-local, so deletion is safe and scoped to this research run.

**Hook detection** (Step 1 and Step 5 of Setup § Setup re-runnability): check for `<workspace>/.kiro/hooks/qauto-research.json` existence. The v2 check against `~/.kiro/agents/<name>.json` is not applicable on kiro-cli v3.

**Hook recovery paths**: if installation failed, re-create the file at `<workspace>/.kiro/hooks/qauto-research.json` with the JSON above. Creating a directory with `New-Item -ItemType Directory -Force .kiro/hooks` first if absent.
