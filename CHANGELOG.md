# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Git guard: `shared/hooks/git-guard.py` refuses `git reset`, `commit --amend`, `commit -a`, `revert`
  and whole-tree `add`, `stash`, `restore` and `checkout` before the shell runs them. Setup offers it
  for Claude Code and Codex, and writes its hook file for Kiro.
- Store scratch folder: `store-resolver.py scratch` creates a gitignored `scratch/<name>` in the
  workspace store, or `~/.agent-playbook/scratch/<name>` for a folder with no store.
- Automatic cleanup: `/qclose` deletes a plan's scratch folder, and `/qconfig-sync` deletes
  plan-less scratch folders whose newest file is over 30 days old, without asking.
- `/qconfig-sync` warns about improvised folders directly under `~/.agent-playbook`.
- On Windows, setup at a terminal offers to add the Claude Code `settings.json` entries, and
  uninstall removes them. `/qconfig-sync` reports their state and warns when the memory hook is
  missing.
- `/qconfig-sync` and CI now run the `render.py` selftest, which the runner had left out.
- `/qwire-governance` is a shared skill for every provider: a generic flow plus one procedure per
  provider in `providers/<name>/governance-wiring.md`. Kiro keeps its steering stubs, now written
  relative to the workspace root, and no longer gets one for `AGENTS.md`, which Kiro loads itself.
- Claude Code: setup offers the setting that makes Claude Code read `AGENTS.md` beside `CLAUDE.md`.
- Codex: setup offers a `SessionStart` memory hook (the Claude Code hook with `--harness codex`) and
  `CLAUDE.md` as the fallback instructions file. `providers/codex/codex-entries.py` checks, adds and
  removes them, and `/qconfig-sync` reports them.
- Gemini CLI: setup offers `AGENTS.md` and `CLAUDE.md` as context file names.
- `/qdream` on kiro-cli runs a preflight before it dispatches: three read-only probes, checked by
  `dream-sweep.py preflight --kiro` with the code that later collects every child's return.
- A kiro sweep's cost record holds `credits` (main, delegated, auxiliary, delegated credits and
  phase-agent launches per phase), read from the Kiro session records. The sweep Report and
  `/qmemory-eval` print them.

### Changed

- `/qdev` implements every phase, and fixes review findings, in the session itself at every tier. It no
  longer starts implementation agents, so phases annotated `[P:N]` run one at a time. Per-phase
  and final reviews still go to fresh agents.
- `/qconfig-sync` can be started by the agent, not only typed by the user.
- `/qdev` runs the tests that cover a phase's changes, and the full CI test command once at the final
  review. Migrations, security gates and hard-to-reproduce bugs keep as much checking as they need.
- `/qreview` at Light and Standard effort sends a disputed High or Medium finding to one fresh
  verifier before `/qdev` escalates it.
- Skills state their rules as plain sentences instead of capitals, and `shared/AUTHORING.md` asks
  for a reason with each rule.
- The word ceiling on `shared/AGENTS.md` is 5,000, down from 6,500.
- `/qexplain` replaces `/qexplain-change`. It explains repository snapshots, changes and
  scenarios across repositories, confirms the destination and includes applicable content
  automatically. Interactive diagrams share source evidence and stable comparison views.
- `/qexplain` pages put understanding first. Tabs stand in two groups, understand and review the code,
  and each says what it is for. Data, Set up and run and Remaining work are optional tabs. Diagrams
  have one style (the sketch style is gone), open whole before their tour, mark new, changed and removed
  boxes with a sign, and list what changed. Comments follow text and diagrams that move to another tab.
- Setup is one Python implementation, `setup/setup.py`, on every platform. `setup.sh` and
  `setup.ps1` keep their names and options; each now finds Python 3.8+ and runs it, and without
  Python it stops with what to install and how to remove a deployment by hand (README,
  Uninstall). A setup run takes about 1.5 s instead of 9 to 33 s. Setup now refuses a few
  destructive steps the shell versions took: it never replaces a `.bak` folder it made earlier, an
  existing `deploy-lock.tsv.bak` or your store `.gitignore`, never writes through a link, and a link
  it cannot make or remove ends the run with exit 1.
- `deploy_model.py` holds the deploy model setup writes from and `verify-deployment.py` checks
  against; golden files written by the old shell setup pin its merge and render bytes.
- `test-parity.sh` is gone: `setup/test_setup.py` deploys into sandbox homes and checks the same
  rules in about 10 s instead of about 7 minutes.

- A store's `artifacts/` holds only files the user asked to keep. The uncommitted warning for
  that folder now says to move the file to `scratch/` or ask the user.
- Kiro generated copies no longer include `fixtures/` folders (selftest data), which cuts a
  Kiro setup run and `/qconfig-sync`'s parity check by about half. The first setup run after
  the update removes the fixture files an older setup wrote, on one summary line, and moves an
  edited one to `.bak`. `verify-deployment` reports any fixture file left in a copy as
  `ORPHAN … not-deployed=fixtures`.
- `/qdream`'s sweep Report shows the share of weighted tokens its phase agents spent, recorded
  as `phase_weighted_tokens` in the state file's cost record.

### Removed

- Kiro overlays. A shared skill is now the same file on every provider, and every Kiro skill
  deploys as a link. The 16 `OVERLAY.md` files and the `kiro-governance-discipline.md` steering
  file, which restated rules for a weaker model, are deleted. The kiro-cli mechanics they also
  held moved to two on-demand steering files: `qdream-kiro-sweep.md` (the `/qdream` full sweep)
  and `kiro-skill-mechanics.md` (reviews through `run_workflow`).
- The overlay merge and generated copies in setup, `deploy_model.py` and `verify-deployment.py`,
  with the `AMBIGUOUS_SKILL` status. The first setup run after the update retires each generated
  copy an older run wrote and links the skill; until then `verify-deployment` reports it as
  `NOT_SYMLINK`.
- The kiro-cli v2 Stop hook in `/qauto-research` (`hooks.stop` in the agent JSON). The skill
  now gives the workspace hook file `<workspace>/.kiro/hooks/qauto-research.json`.
- The Kiro rules that forced every `/qreview` to full effort and every `/qcouncil` to its Full
  pipeline. Kiro now follows the shared defaults per plan tier.
- "The weak-model provider layer" as a sanctioned consumer in `Structure Requires a Consumer`:
  two types remain, a deterministic tool and the `/qdream` consolidation sweep.

### Fixed

- Staged change explanations now use the index for callers and images, even with unstaged edits.
- A store repo created by setup now ignores `scratch/`, and no longer reserves `visualizations/`.

## [0.1.0] - 2026-11-01

First public release.

### Added

- Cross-provider governance (`shared/AGENTS.md`) and skill library for Claude Code, Codex, Gemini
  CLI and Kiro.
- Interactive, non-destructive setup:
  - `setup.sh` / `setup.ps1` detect providers and check prerequisites.
  - `--providers`, `--dry-run`, `--yes` and `--uninstall` options.
  - Store repo bootstrap.
  - One link per skill.
- Pointer file `~/.agent-playbook/config`: no location is hardcoded.
- User memory and plans live in your private store repo, never in the engine.
- The engine branch `local-improvements` for your clone's own improvements.
- README, CONTRIBUTING (DCO), architecture and glossary docs, CI on Windows and Linux.
