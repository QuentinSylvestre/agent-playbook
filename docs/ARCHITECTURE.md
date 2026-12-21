# Architecture

How agent-playbook is deployed, where its state lives, and how it improves itself. For the
vocabulary, see [GLOSSARY.md](GLOSSARY.md); for the authoritative rules, follow the links into
`shared/`.

## Three places

| Place | What | Tracked by |
|---|---|---|
| The engine (this repo) | Governance (`shared/AGENTS.md`), skills, provider config, setup and guard scripts | this repo, public |
| Store repos | Workspace memory, plans and artifacts. Personal (default `~/.agent-playbook/stores`) also holds common user memory in `user/memory/`. | each repo has its own private Git history |
| Provider config folders (`~/.claude`, `~/.codex`, `~/.gemini`, `~/.kiro`, the Kiro IDE folder) | Links into the engine, plus files the apps own | not tracked |

The pointer file `~/.agent-playbook/config` ties them together. Setup writes it (`root=` the
engine, `stores=` for Personal, optional `store.<organization>=` entries with absolute repo paths, `stores_url=`, `engine_branch=`, `providers=`), and scripts read
it through the store resolver (`store-resolver.py paths`). Environment variables override it
(`shared/AGENTS.md § Config Repo Locations`).

## Deployment

`inventory.tsv` lists the top-level deployables: instruction files, hooks, agent definitions,
templates and seeds. Each row has a kind:

- `symlink-file` / `symlink-dir`: a link into the engine.
- `template-file`: rendered with `{{USER_HOME}}` / `{{PLAYBOOK_ROOT}}`.
- `seed-file`: written only when absent, because the app owns it afterwards.
- `copy-file`: copied.

Skills are dynamic. Each provider gets one link per shared skill inside its own `skills/` folder,
never a link of the whole folder, so its other skills stay.

When a skill moves, rerun setup. It removes links to retired skills in this checkout even if
Python caches survived the move. It leaves a separate installation at the old name alone.

For interactive maps in `/qexplain`, install Node and npm before setup. Setup runs
`npm ci --ignore-scripts --no-audit --no-fund` in `shared/skills/qexplain/` when the locked
ELK bundle is missing or has changed. One local installation serves every linked provider.
To use a separately provisioned copy, set `QEXPLAIN_ELK` to its absolute `elk.bundled.js`
path for setup and for the agent. Without the dependency, other skills and explanations
without interactive maps still work. Readers need only the generated HTML.

Three scripts keep the deployment honest:

- `setup/setup.py` deploys, on every platform (`setup.sh` and `setup.ps1` only find Python and run
  it). It writes from `deploy_model.py`, which owns the manifest, the template render and the
  deploy lock.
- `verify-deployment.py` checks a deployment against the manifest, through the same module. Golden
  files written by the old shell installers pin the module's merge and render bytes.
- `setup/test_setup.py` deploys into sandbox homes and checks the ownership, co-existence, re-run
  and uninstall rules, and that a fresh deployment verifies clean.

`/qconfig-sync` runs the last two.

## The memory tiers

Memory sits below governance, never above it (`shared/AGENTS.md § Memory Management`):

1. **Governance**: `shared/AGENTS.md`, the skills, project `AGENTS.md` files.
2. **User memory**: `memory/MEMORY.md` (and on-demand `memory/topics/*.md`), cross-project. In the
   engine, `memory` is a gitignored link to Personal's `user/memory/`, so the files are
   committed there.
3. **Higher-order memory**: `memory/HIGHER_ORDER.md`, abstractions the sweep induces. Read-time advisory.
4. **Project memory**: `<store>/memory/MEMORY.md` in the workspace's store.

Entries are typed (feedback, decision, pattern), carry a source and a `Verified` date, and pass
five write-time gates before they are saved
(`shared/skills/qdream/memory-rules.md § Memory File Format`).

At session start, Claude Code loads the user and higher-order tiers in full through links in
`~/.claude/rules`, and its `SessionStart` hook (`providers/claude/memory-load-hook.py`) injects
the Topics index when the user tier's link does not deliver it (the delivered file carries it), the project tier (in full when it fits, else its heading index), and a heading
index for any tier its rules link does not deliver. Kiro loads the user and higher-order tiers in full
through links in `~/.kiro/steering/`, which it reads itself at every session start, and a store-backed
workspace's project tier through a link in that workspace's `.kiro/steering/`. Codex runs the same
hook with `--harness codex`. Codex has no rules folder and keeps only about 10 KB of a hook's context
(it cuts the middle out of anything longer), so the hook sends the user and higher-order tiers as
heading indexes, the project tier in full only when it fits, and a line telling Codex to read each
file listed as an index. Gemini CLI gets no memory at session start.

A workspace's own governance (`AGENTS.md`, `CLAUDE.md`, nested ones) reaches each provider by a
different route; `/qwire-governance` checks a workspace and follows one procedure file per provider,
`providers/<name>/governance-wiring.md`.

## Stores and the resolver

A workspace's store is a directory `<name>-<hex>` in the store repo, identified by its `STORE`
file: the folder's normalized git remote (plus a subpath), or `local <path>`. The store resolver
(`shared/skills/qdream/scripts/store-resolver.py`) maps a folder to its store by reading `STORE`
files, never by deriving a name. The engine repo is a workspace like any other: its own plans live
in its store. The reserved `user/` directory in Personal holds common user memory.

Lookup searches the configured repos before creation. When a new workspace needs a home on a multi-store installation, the user chooses Personal, Common or a configured organization. Common and Personal keep distinct classifications in the same repo. An unavailable repo or a duplicate workspace identity blocks creation.

## The self-improvement loop

1. During work, agents capture **improvement signals** (friction, missing rules) and propose memory
   entries. You approve each one.
2. `/qdream` runs the **sweep** in phases, each run by a fresh phase agent and connected by handoff
   files in a work folder:
   - Orient takes a snapshot.
   - Gather reads new sessions and plans.
   - Synthesize induces higher-order nodes.
   - Decide and Apply write memory edits and propose governance changes at a gate.
3. Guard scripts (`dream-sweep.py`, `dream-write.py`) bind every write to the snapshot, allow only
   known targets, refuse credentials, and commit by pathspec:
   - user and project memory in the owning store repo;
   - governance on the engine's `local-improvements` branch.
4. You push, and merge `local-improvements` to `main`, or open a pull request upstream, when you
   choose.

Memory health is measurable with `/qmemory-eval`. Entries are re-verified when something they
depend on changes ("event-driven validity"), and expire on their own dates or conditions.

## Moving a workspace store

Use `setup/migrate_store.py` with the playbook Python interpreter. Register both local repositories first and pause writers to the workspace store, including sweeps and sync. For a new organization, start with a fresh local Git repository. Cloning the source repo would bring its history into the destination.

```text
python setup/migrate_store.py preview --from Personal --to Example --store <store-dir> --checkout <workspace>
python setup/migrate_store.py apply --from Personal --to Example --store <store-dir> --checkout <workspace> --expect <preview-digest>
python setup/migrate_store.py repair --from Personal --to Example --store <store-dir> --checkout <another-checkout>
python setup/migrate_store.py rollback --from Personal --to Example --store <store-dir> --checkout <workspace> --checkout <another-checkout>
```

The preview lists source files, hashes and tracked notes that name the store directory or identity. Review those references and any mixed user memories separately. Reconcile untracked or missing source files before proceeding. Scratch stays with the source snapshot. Inspect the destination file list and both repos' path-scoped Git diffs before committing. Review the remote independently before publishing.

The move verifies copied bytes, records the selected classification, publishes the destination, then retires the source to its Git metadata directory. A short interval with two active copies causes the resolver to refuse writes. Rerun `apply` with the same digest after an interruption. The backup and journal live under the source Git directory's `playbook-migrations/`; neither belongs to the published tree. The source Git history still contains its prior records.

Pass each wired checkout with `--checkout` or run `repair` when it reopens. The helper updates existing generated wiring and preserves hand-edited files. Keep the original `--from` and `--to` arguments for rollback and repair. Rollback checks the destination against its cutover manifest. If it changed, save and reconcile the later writes separately, verify the original manifest contents at the destination, then retry. Review and commit the restored paths in both repos and verify the two Kiro targets again. A subsequent pilot starts with a fresh preview.
