# Gemini CLI: governance wiring

The Gemini CLI procedure of `/qwire-governance` (`shared/skills/qwire-governance/SKILL.md` Step 3). It writes nothing in the workspace.

## What Gemini CLI loads by itself

Read from the Gemini CLI 0.28.2 source (`memoryDiscovery.js`, `bfsFileSearch.js`, 2026-12-11), not run:

- Every file named in `context.fileName` of `~/.gemini/settings.json` (default `GEMINI.md`): `~/.gemini/<name>` globally, then each `<name>` in the start folder and the folders above it, then each `<name>` found by a breadth-first scan **below** the start folder (at most 200 folders, `discoveryMaxDirs`), all at session start.
- The downward scan honours `.geminiignore` but not `.gitignore`.
- `@path` imports inside those files are expanded file by file, with no de-duplication across files: a `CLAUDE.md` that imports `AGENTS.md` loads that `AGENTS.md` a second time when both names are listed.
- No playbook memory: Gemini CLI has no memory hook in this playbook, so a session there reads memory by instruction only.

## Check

Run, for each of `AGENTS.md` and `CLAUDE.md`:

`<python> <config-repo>/providers/gemini/context-filename.py check --settings <home>/.gemini/settings.json --name <name>`

`present` means Gemini CLI loads that name in every project. `absent` means it does not: setup offers both names at a terminal and backs up `settings.json` before adding them. `unreadable ...` means the settings file cannot be parsed as plain JSON (Gemini CLI also accepts comments); add the names by hand. Uninstall leaves the names in place.

## Workspace files

None. When the workspace keeps test fixtures named `AGENTS.md` or `CLAUDE.md`, the downward scan loads them at every start: tell the user that a `.geminiignore` at the workspace root keeps them out, and that Gemini applies the same file to its file tools, so a pattern there also hides the matching files from Gemini's reads and edits.

## Report lines

- The `AGENTS.md` and `CLAUDE.md` states, with the setup step for a missing one.
- With both names present, each `CLAUDE.md` from Step 1 that imports `@AGENTS.md` (a bridge): Gemini CLI loads that `AGENTS.md` twice in every session here. Name the files; the cost is context, not wrong rules.
- Fixture-named governance files found, if any, and the `.geminiignore` suggestion.
- That this workspace's store memory does not reach Gemini CLI automatically.
