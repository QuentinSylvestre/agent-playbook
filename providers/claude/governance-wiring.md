# Claude Code: governance wiring

The Claude Code procedure of `/qwire-governance` (`shared/skills/qwire-governance/SKILL.md` Step 3). It writes nothing in the workspace.

## What Claude Code loads by itself

Claude Code 2.1.346 (docs at code.claude.com/docs/en/memory.md and headless `claude -p` probes, 2026-12-11):

- `CLAUDE.md` in the start folder and every folder above it, at session start; a nested `CLAUDE.md` when a file under its folder is read. `@path` imports inside them are expanded.
- `AGENTS.md`, by default only in a folder where no `CLAUDE.md`, `CLAUDE.local.md` or `.claude/CLAUDE.md` exists there or above (`~/.claude/CLAUDE.md` does not count). A root `CLAUDE.md` therefore hides every nested `AGENTS.md`.
- With the per-machine setting **Project instructions = CLAUDE.md and AGENTS.md** (`providers/claude/README.md § CLAUDE.md and AGENTS.md`): both files, everywhere. A nested `AGENTS.md` arrives when a file under its folder is read; an `AGENTS.md` that a `CLAUDE.md` imports is not read twice.
- Project memory: the `SessionStart` memory hook finds the workspace's store from the session's folder and injects its `memory/MEMORY.md` (`providers/claude/memory-load-hook.py`). It needs the store the skill's Step 3 resolved, and the hook's own setting.

## Check

Run `<python> <config-repo>/providers/claude/settings-entries.py check` (`<python>` as in the skill's Step 1) and read two of its lines:

- `agents-md`: `OK` means nested `AGENTS.md` files load. `WARN` or `INFO` means they do not wherever a `CLAUDE.md` sits at or above them.
- `memory-hook`: `OK` means the store's memory reaches Claude Code sessions here.

A missing group is added by setup at a terminal, which asks before it writes: on Windows `<config-repo>/setup.ps1`, elsewhere add the entry by hand per the README. Do not edit `~/.claude/settings.json` from this skill.

## Workspace files

None. Keep every `CLAUDE.md` bridge: a cloud session or a teammate's clone has no per-machine setting, and the bridge is what loads `AGENTS.md` there.

When the workspace keeps test fixtures named `AGENTS.md` or `CLAUDE.md`, the setting loads them as instructions when a file beside them is read. Tell the user that a `claudeMdExcludes` list in the workspace's `.claude/settings.json` keeps them out (patterns are globs matched against absolute paths, for example `"**/fixtures/**/AGENTS.md"`), and leave the edit to them: it is a file of their repository.

## Report lines

- `agents-md` and `memory-hook` states, with the setup command for a missing one.
- When `agents-md` is missing: the nested `AGENTS.md` files from Step 1 that sit below a `CLAUDE.md` and therefore do not load until it is added.
- Fixture-named governance files found, if any, and the `claudeMdExcludes` suggestion.
