---
name: qwire-governance
description: Make a workspace's governance (root and nested AGENTS.md, CLAUDE.md with content of its own, nested .kiro/ steering and skills) and its store memory load the same way in Kiro, Claude Code, Codex and Gemini CLI, from a session in any of them. Use after cloning or first opening a multi-folder project, when a subfolder carries its own AGENTS.md, CLAUDE.md or .kiro/ files, when a workspace keeps its memory or project files in the agent-playbook store repo, or when one harness sees rules another does not. Not for editing the governance text itself, and not for the playbook's own global files, which setup deploys.
argument-hint: "[<path to one governance file>]"
---

# Wire a workspace's governance for every provider

## Your role

Each harness finds a workspace's governance files its own way: Kiro through its steering folder, Claude Code through `CLAUDE.md` and a per-machine setting, Codex through `AGENTS.md` from the git root down to the folder it starts in, Gemini CLI through the names in its `context.fileName` setting. You find the governance files in the current workspace, then follow each provider's wiring procedure so every harness the user runs loads the same rules, and you make sure the workspace has a store so its project memory reaches every harness that can load it.

**When not to use it**: to change what the governance says (edit the file itself), or to fix the playbook's own deployment under `~/.claude/`, `~/.codex/`, `~/.gemini/` or `~/.kiro/` (run setup, then `/qconfig-sync`).

## Target file

$ARGUMENTS

With no path, Step 1's scan discovers every governance file in the workspace. With one path, only that file is wired: Steps 1 and 3 are skipped, and each provider procedure handles that one source.

## Process

### Step 1: Discover governance files

Run the scan script from the workspace root: `<python> <skill-dir>/scripts/scan.py`, where `<python>` is the interpreter of `<config-repo>/.venv-agent-playbook` with `-I` (`shared/AGENTS.md § Config Repo Locations`), never a `python` from PATH. Under any other interpreter it exits 2 with `guard did not run: venv missing`.

The script prints one workspace-relative path per line:
- `AGENTS.md` / `CLAUDE.md` at any depth (Pass 1; respects `.gitignore` when in a git repo)
- `*.md` files under any nested `.kiro/steering/` (Pass 2; bypasses `.gitignore` because `.kiro/` is commonly gitignored)
- `SKILL.md` files directly under any nested `.kiro/skills/<name>/`, one level deep (Pass 2)

The workspace's own root-level `.kiro/` is excluded from Pass 2: it is where wiring is written, not a source.

Report the discovered paths to the user.

### Step 2: Choose the providers and follow each procedure

Read `providers=` from `~/.agent-playbook/config` (a comma-separated list setup writes). Wire for each provider on that list; when the key is missing, ask the user which harnesses they use in this workspace. A session in one harness wires the others too: that is the point of the skill.

Each provider's procedure is `<config-repo>/providers/<name>/governance-wiring.md`. Read the whole file for a provider before acting on it, and follow it in this order: kiro, claude, codex, gemini. Each procedure states:

- what the harness loads by itself, with the version it was read or measured on;
- the per-machine settings it needs, how to check them, and the setup command that adds a missing one;
- the files it writes in this workspace, if any;
- the lines it adds to the Step 4 report.

### Step 3: Resolve the workspace store

A workspace keeps its memory and its project files in the agent-playbook store repo (`~/.agent-playbook/stores`), not in the workspace (`shared/skills/qdream/memory-rules.md § Workspace Store`). This step finds the workspace's store, or creates it when the workspace has none. The memory hooks of Claude Code and Codex find the store from the session's folder by themselves; the Kiro procedure writes the store into its steering (its Step 3b). Run this step before the Kiro procedure's Step 3b, and run it even when Step 1 found nothing.

**Resolve the store with the resolver. Never compute a store directory name.** Every folder the resolver can serve gets a store. `<workspace>` is the workspace root, the folder this skill runs in. Take `<config-repo>` from `shared/AGENTS.md § Config Repo Locations`. `<py>` is the interpreter of `<config-repo>/.venv-agent-playbook` with `-I`, and `<resolver>` is `<config-repo>/shared/skills/qdream/scripts/store-resolver.py`. Then:

1. Run `<py> <resolver> find "<workspace>"`. Exit 0 prints the store directory that already serves the workspace (a store at the workspace or at a folder above it, up to the git toplevel): use it and skip step 2. Exit 3 prints nothing on stdout and a reason on stderr: the workspace has no store yet, so go on to step 2. Exit 2: write nothing and report the stderr line.
2. Run `<py> <resolver> find-or-create "<workspace>"`. Exit 0 prints the store directory: one just created, or one another session created since step 1 (repeat any stderr notice in the Step 4 report). Exit 3 prints nothing and the stderr line gives the reason (a folder where no store is made, such as a temp folder, Downloads, a drive root or a `\\server` path): write nothing and report that reason. Exit 2: write nothing and report the stderr line.

In both steps, never retry with another tool and never make the store directory by hand: exit 2 means the store repo could not be read, and a hand-made directory could duplicate a store that exists. Do not use the `resolve` subcommand here. It answers for one artifact class, prints `<source>`, a tab and `<path>`, and reports a store only when that class holds content, so it cannot find a store that is still empty.

Exit 4 asks for the workspace's first classification. Present the resolver's choices and rerun `find-or-create` with the user's `--home` selection.

The result is `<store-path-native>`, the store directory as an absolute native path. A store the call just created is one new `STORE` file in the store repo; it stays uncommitted until `/qconfig-sync` Step 2b commits it, so tell the user.

### Step 4: Report

Summarize:
- the governance files found (Pass 1 and Pass 2 totals);
- the store: its path, or why there is none, and whether this run created it;
- one block per provider, with the lines its procedure names: what loads by itself, what this run wrote or repaired, each per-machine setting that is missing and the command that adds it, and what still does not load in that harness;
- when anything was written in the workspace, which ignore file should exclude it: `.gitignore` in a repo the user owns, `.git/info/exclude` in a repo they do not (`.gitignore` is tracked, so editing it changes another team's repository);
- any issues met.

## Rules

- Never modify a governance source file: an `AGENTS.md`, a `CLAUDE.md`, or a file under a subfolder's `.kiro/`. A `CLAUDE.md` that only points at `AGENTS.md` stays: it serves every clone, teammate and cloud session that does not have this machine's settings.
- Write only what a provider procedure names, under the workspace root's `.kiro/steering/`, plus the `STORE` file that `store-resolver.py find-or-create` creates. Delete or rewrite a file there only where the Kiro procedure says so, and never a file the user wrote.
- Never change a per-machine setting (`~/.claude/settings.json`, `~/.codex/config.toml`, `~/.codex/hooks.json`, `~/.gemini/settings.json`). Each is offered by setup to a person at a terminal: report a missing one with the procedure's setup command.
- Do not edit `.gitignore` or `.git/info/exclude`; say which one applies and leave the edit to the user.
- **Subfolder conflict precedence**: when a subfolder's `AGENTS.md` declares its own `## Doc & Test Guidelines`, the subfolder's section wins for work scoped to that subfolder (per `shared/skills/qplan/TEMPLATES.md § Doc & Test Guidelines`). Each harness that loads nested files scopes them to their folder, so no precedence logic is written into the wiring.
