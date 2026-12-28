# Codex: governance wiring

The Codex procedure of `/qwire-governance` (`shared/skills/qwire-governance/SKILL.md` Step 3), and the reference for the Codex entries setup offers. It writes nothing in the workspace.

## What Codex loads by itself

Codex 0.175.0, measured on Windows 2026-12-11 (`codex exec` probes, and its `config.toml` keys); `/qconfig-sync`'s client-load check saw 0.177.1 the same day.

- `AGENTS.md` in each folder from the git root down to the folder Codex starts in, joined in that order, up to `project_doc_max_bytes` (32 KiB by default). An `AGENTS.md` **below** the start folder is never loaded: start Codex in the folder whose rules apply, or at the root when the root's rules are enough.
- With `project_doc_fallback_filenames = ["CLAUDE.md"]` at the top of `~/.codex/config.toml`: a folder's `CLAUDE.md` in place of its `AGENTS.md`, only where that folder has no `AGENTS.md`, so a `CLAUDE.md` beside an `AGENTS.md` is never read (the key's documented meaning; not measured).
- Playbook memory: only through the `SessionStart` hook below. Codex has no rules folder and keeps only about 10 KB of a hook's context, so the hook names the memory files with their heading indexes and Codex reads them itself.

## The entries

`<python> <config-repo>/providers/codex/codex-entries.py check` reports all three. Setup offers each missing one at a terminal (on Windows; elsewhere it offers the git guard only, so add the others by hand from this section), with a backup before each write, and uninstall removes what setup wrote.

- **Fallback** (`fallback`): the line `project_doc_fallback_filenames = ["CLAUDE.md"]  # added by agent-playbook setup`, written as the first line of `~/.codex/config.toml`, the one place that is always top level. Uninstall removes only that marked line; a value of your own is kept. The venv needs Python 3.11 or later (`tomllib`) for this entry: on an older one it is neither offered nor removed.
- **Memory hook** (`memory-hook`): one `SessionStart` group in `~/.codex/hooks.json`:

  ```json
  {"hooks": [{"type": "command", "timeout": 30,
    "command": "powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"C:/Users/<you>/.codex/memory-load-hook.ps1\" --harness codex"}]}
  ```

  Uninstall removes only this hook. Codex records each hook's approval by its place in the file, so a hook after it that moves up must be approved again; uninstall says when that happens.

  `~/.codex/memory-load-hook.ps1` is a link setup makes to `providers/claude/memory-load-hook.ps1`; with `--harness codex` the hook writes at most 7,000 characters of `additionalContext`: heading indexes of the user and higher-order tiers, the project tier in full only when it fits, and a last line telling Codex to read each file listed as a heading index. Codex 0.177.1 keeps about 2,460 tokens (about 10 KB) of a hook's context and cuts the middle out of anything longer (measured from Codex's session records, 2026-12-12; one run with `-c tool_output_token_limit=30000` was cut the same way). A probe marker at the end of the text survives that cut, so check what arrived in the middle. A command that starts with a quoted program path failed in Codex's hook runner, so the command starts with the bare `powershell.exe`.

- **Git guard** (`git-guard`): one `PreToolUse` group in `~/.codex/hooks.json`, running the guard described in `providers/claude/README.md § Git guard`:

  ```json
  {"matcher": "Bash", "hooks": [{"type": "command", "timeout": 10,
    "command": "cmd.exe /d /c call \"C:\\<repo>\\.venv-agent-playbook\\Scripts\\python.exe\" -I \"C:/<repo>/shared/hooks/git-guard.py\""}]}
  ```

  Codex names its shell tool `Bash` on every platform (read in its source, 2026-12-28). On macOS and Linux the command is `"<repo>/.venv-agent-playbook/bin/python" -I "<repo>/shared/hooks/git-guard.py"`. The desktop app reads the same file. Not yet run in a live Codex session: public issue reports describe trust and hook dispatch failing in the Windows desktop app, so check it there by asking for a `git stash` in a scratch repository with no changes.

**Approval.** Codex runs a new or changed hook only after the user approves it once in an interactive `codex` session, which lists it as needing review; `codex exec` skips an unapproved hook without a message. The approval is a `[hooks.state.'<hooks.json path>:session_start:<group>:<hook>']` table in `config.toml` holding `trusted_hash` (`pre_tool_use` in place of `session_start` for the git guard). `check` reports `present but not approved` when that table is missing; it cannot check the hash, so after any edit to the hook's command, approve it again.

## Workspace files

None. Report what Codex will not see in this workspace:

- each nested `AGENTS.md` from Step 1, with the folder to start Codex in to get it;
- each `CLAUDE.md` with rules of its own that sits beside an `AGENTS.md` (Codex reads the `AGENTS.md` only), or that is not loaded because the fallback entry is missing.

## Report lines

- `fallback`, `memory-hook` and `git-guard` states from `check`, with the action for each one that is not `OK`: run setup at a terminal, or start `codex` once and approve the hook.
- The nested files Codex does not load from the workspace root, as above.
