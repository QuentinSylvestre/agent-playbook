# agent-playbook

Cross-provider, self-improving governance for AI coding agents.

One set of agent instructions and one skill library, deployed to **Claude Code, Codex, Gemini CLI
and Kiro** (CLI and IDE). The skills give agents a deliberate lifecycle for every change, and a
memory system that learns from past sessions turns what went wrong into better rules.

- **One source of truth.** `shared/AGENTS.md` and `shared/skills/` are linked into each provider's
  config folder, so one edit reaches every agent. Provider-specific pieces live in `providers/`.
- **A lifecycle, not a prompt.** `/qexplore` → `/qplan` → `/qdev` (with `/qreview` after every
  phase) → `/qclose`. Each step has written exit criteria, review personas and guard scripts.
- **Memory that maintains itself.** Agents record what they learn as memory entries. The `/qdream`
  sweep reads past sessions, consolidates and re-verifies those entries, and proposes governance
  changes for you to approve.
- **Checked by scripts, not by trust.** Deployment, citations, memory format and plan files are
  verified by stdlib-only Python guards with their own self-tests.

> Status: 0.1, the first public release. The playbook has run one person's daily work for months;
> as a public project it is new. Expect rough edges, and see [ROADMAP.md](ROADMAP.md).

## Quickstart

Requirements: git, Python 3.8+, and permission to create symlinks (on Windows, Developer Mode
or an elevated shell). For `/qexplain` interactive maps, install Node and npm before running
setup. Setup installs the pinned ELK layout library once for all providers. Readers need only
a browser.

```bash
git clone https://github.com/QuentinSylvestre/agent-playbook.git ~/src/agent-playbook
cd ~/src/agent-playbook
./setup.sh --dry-run      # see every change first; nothing is written
./setup.sh                # interactive: pick providers, set up your store repo
```

On Windows, clone with long paths on, or checkout fails with "Filename too long" (some test
fixture paths pass 260 characters): `git config --global core.longpaths true` before cloning, or
`git clone -c core.longpaths=true ...`. Then, in PowerShell: `.\setup.ps1 -DryRun`, then `.\setup.ps1`.

`setup.sh` and `setup.ps1` take the same options and do the same thing: each finds Python 3.8+ and
runs `setup/setup.py`, the one implementation, on every platform. Without Python they stop and say
what to install.

Interactive setup:

1. Detects which providers you have and asks which ones to deploy to.
2. Checks prerequisites.
3. Creates the playbook's Python venv.
4. Offers to clone your store repo or create a new one (see below).
5. Writes `~/.agent-playbook/config`.

Setup records every file it writes in `~/.agent-playbook/deploy-lock.tsv` (except the Kiro seed
files, which it writes only when absent), so a re-run changes only what changed.

Your own global instruction file stays where it is, and the playbook loads beside it. A file of
yours is a regular file, or a link to a file outside this repo (from your dotfiles, say):

- Claude Code: a `~/.claude/CLAUDE.md` of yours is kept, and the playbook is linked as
  `~/.claude/rules/agent-playbook.md`. Claude Code loads every file in that folder.
- Gemini CLI: a `~/.gemini/GEMINI.md` of yours is always kept, never backed up or replaced. The
  playbook is linked as `~/.gemini/AGENT-PLAYBOOK.md`, and that name is added to
  `context.fileName` in `~/.gemini/settings.json`, in every mode (`--yes` and a run with no
  terminal included). A `settings.json` that is a link is written through the link. This relies on
  a reading of Gemini CLI 0.28.2's source, not a runtime check. Setup leaves a `settings.json` it
  cannot edit as it is, such as one with comments, which Gemini CLI accepts. It then prints a
  `NOTE` with the line to add by hand, and `/qconfig-sync` reports that line `MISSING` until you do.
- Codex cannot load a second global file, so a `~/.codex/AGENTS.md` of yours is backed up and
  replaced, and setup says so.

Once your file is gone, the next run links the instruction file and removes the side link and the
`context.fileName` entry it added, so the playbook never loads twice. Uninstall removes only the
links and the setting entry setup added, the `settings.json` setup created when it is then empty,
and `~/.claude/rules/` when nothing else is left in it. For Claude Code, setup also links
`~/.claude/rules/playbook-user-memory.md` and `~/.claude/rules/playbook-higher-order.md` to your user
memory, so every session starts with both tiers in full (`providers/claude/README.md`).

Any other file of yours where the playbook puts a link is backed up to `<file>.bak` before it
is replaced: an interactive run asks first, while `--yes` and a run with no terminal back up without
asking. A file setup wrote and you then edited is backed up the same way, without asking. Setup keeps
one `.bak` per path, so a later backup replaces an earlier one. A `.bak` that setup did not make
is never replaced: setup leaves it and the file beside it alone, and says so. When a backup cannot
be made (another program holds the file open), setup leaves that path as it is, prints an `ERROR`,
and ends with a non-zero exit code; close the program and run setup again. A skill folder of yours
with a playbook skill's name is never replaced; rename or remove it to get the playbook's skill.

Non-interactive: `./setup.sh --yes --providers claude,codex`. See `./setup.sh --help`.

Then, in any project, ask your agent to `/qexplore` a change.

### Uninstall

`./setup.sh --uninstall` (or `.\setup.ps1 -Uninstall`) removes what setup deployed and puts back
each `.bak` it made; add `--purge` (`-Purge`) to drop the pointer file and the repo's memory link
too. The store repo is never touched.

Uninstall needs Python, like setup. Without it, remove the deployment by hand:

1. In `~/.claude`, `~/.codex`, `~/.gemini` and `~/.kiro`, delete every link that points into this
   repo (instruction files, `skills/<name>`, `~/.claude/rules/agent-playbook.md`,
   `~/.gemini/AGENT-PLAYBOOK.md`, Kiro steering files).
2. `~/.agent-playbook/deploy-lock.tsv` lists every regular file setup wrote (the Kiro skill copies
   and agent files), one per line after the header: delete the ones you did not edit. Its `backup`
   rows name the files setup moved to `<file>.bak`; rename each back.
3. Remove `AGENT-PLAYBOOK.md` from `context.fileName` in `~/.gemini/settings.json`, and the
   playbook's hook and status line entries from `~/.claude/settings.json`
   (`providers/claude/README.md` lists them). A `setting` row for `kiro-cli/chat.defaultAgent`
   holds the value setup replaced (`-` for none): put it back with `kiro-cli settings --global`.

### Install with your agent

An agent can run setup for you. Ask it to run `./setup.sh --dry-run --providers <list>` (or
`.\setup.ps1 -DryRun -Providers <list>`) and show you the plan, then the same command without the
dry-run flag. Run with no terminal, setup never asks: it backs up a file of yours at a link path
without asking, and it never changes `~/.claude/settings.json`. Run setup yourself at a terminal
once to add the Claude Code hook and status line entries there. Then ask the agent to run
`/qconfig-sync`, which verifies the deployment.

### When something looks wrong

`/qconfig-sync` runs the checks below. To run one by hand, use the playbook's venv Python
(`.venv-agent-playbook/Scripts/python.exe` on Windows, `.venv-agent-playbook/bin/python` elsewhere)
from the repo root.

| Symptom | Check | Action |
|---|---|---|
| A skill is missing in one client | `shared/skills/qconfig-sync/scripts/verify-deployment.py` | `MISSING` or `WRONG_TARGET`: re-run setup. `DRIFTED` on a Kiro copy: re-run setup after a source edit. |
| A skill is deployed but the client does not offer it | `shared/skills/qconfig-sync/scripts/verify-client-load.py` | `INACTIVE`: re-run setup, check the client's skill folder holds the skill, then the client's own disabled list. |
| A file of yours changed after setup | `<file>.bak` beside it | Setup moved your version there. Copy back what you need. |
| `ORPHAN ... foreign` | verify-deployment | A file setup did not write. Delete it yourself if you no longer need it. |
| Claude sessions start without memory | `providers/claude/settings-entries.py check` | Run setup at a terminal and accept the memory hook entry. |
| Codex sessions start without memory | `providers/codex/codex-entries.py check` | Run setup at a terminal and accept the memory hook, then start `codex` once and approve the hook. |

**Client load check.** `verify-deployment` proves a skill file is where setup put it.
`verify-client-load.py` asks each client whether it lists the skill, with a read-only command that
spends no model call. It reports `LOADED`, `INACTIVE`, `UNOBSERVABLE` or `SKIP <reason>`, and it only
warns. A ledger in the script records, per client, the command used and the version and date it was
measured on:

| Client | Listing command | Measured on |
|---|---|---|
| Gemini CLI | `gemini skills list` (also starts your configured MCP servers) | 0.28.2, 2026-11-12 |
| Codex | `codex debug prompt-input` | 0.162.0, 2026-11-12 |
| Claude Code | none without a model call, so `UNOBSERVABLE` | 2.1.322, 2026-11-11 |
| kiro-cli | none without a model call, so `UNOBSERVABLE` | 3.0.0, 2026-11-11 |

When the installed version differs from the ledger's, the line says so and the check still tries.

## The skills

| Area | Skills |
|---|---|
| Lifecycle | `/qexplore` (requirements by interview), `/qplan` (phased plan), `/qdev` (execute phases with review), `/qreview` (persona review of a diff or plan), `/qvalidate` (plan-file grammar), `/qclose` (archive and capture learnings), `/qhandoff` (hand work to another session) |
| Thinking tools | `/qcouncil` (advocate/prosecutor/juror panel for hard choices), `/qexplore-other` (stress-test a non-code decision), `/qprototype` (throwaway prototype to answer a design question), `/qwait-what` (re-pitch the last message) |
| Verification | `/qqa` (verify a specific claim, PASS/FAIL/BLOCKED/SKIP), `/qtest` (test planning and runs), `/qbrowser-test` (drive a browser with Playwright) |
| Memory | [`/qrecall`](shared/skills/qrecall/SKILL.md) traces past decisions in scoped memory and plans. Optional laptop-only lookup searches Codex conversation events or, in their absence, plain-text response messages. It reports gaps for omitted messages in mixed files. History cannot authorize action. Other tools include `/qdream` (the consolidation sweep), `/qmemory-eval` (memory health metrics) and `/qextract` (mine an article or repo for playbook improvements). |
| Delegation | `/qclaude-delegate`, `/qkiro-delegate` (hand a well-specified task to another agent and verify it), `/qauto-research` (autonomous experiment loop) |
| Output | `/qexplain` (interactive HTML walkthrough of a repository, a change or both), `/qvisualize` (interactive charts and diagrams), `/qdocument-interaction` (Word, PDF, PowerPoint, Excel), `/qicon-design` |
| Maintenance | `/qconfig-sync` (pull, verify the deployment, push), `/qwire-governance` (make a workspace's governance and memory load the same in Kiro, Claude Code, Codex and Gemini CLI), `/qutilities-disk-cleanup` |

Kiro also gets `/qrecover-file`, `/qfewer-permission-prompts` and `/qslidedeck` (self-contained HTML slide decks with scripted layout checks).

### Explain a codebase or a change

Invoke `/qexplain` explicitly. Try `/qexplain trace checkout from the web app to the worker`,
`/qexplain my staged changes` or `/qexplain MR 482 and how existing clients use that endpoint`.
It confirms where to save a single HTML file that you can open from disk or attach to a review.
It can follow a scenario across local and remote repositories, show supporting excerpts and compare
Before, After and Changes on one diagram. Change pages can include a file inventory, a navigable
diff, callers and review marks. Readers can save comments and replies into the page or copy feedback
to an agent. Review the embedded material before sharing. Some display libraries load from a CDN.

## How it fits together

```
agent-playbook/ (this repo, public)         ~/.agent-playbook/
  shared/AGENTS.md  ──linked──► ~/.claude/CLAUDE.md, ~/.codex/AGENTS.md, ~/.gemini/GEMINI.md, ~/.kiro/...
  shared/skills/*   ──linked──► ~/.claude/skills/<skill>, ~/.codex/skills/<skill>, ...
  providers/<name>/ ──linked or rendered──► provider-specific config
  memory ───────────linked──► stores/user/memory/        stores/   (your private store repo)
                                                           user/memory/       your user memory
                                                           <workspace>-<id>/  per-project memory, plans,
                                                                              gitignored scratch/
                                                         config    (root=, stores=, optional store.<name>=)
```

- **Store repo.** Your memory, plans and artifacts never live in this repo. They live in a private
  git repo of your own at `~/.agent-playbook/stores` by default: one store per workspace, plus `user/` for
  your cross-project memory. Setup can create it locally; push it to a private remote to keep it
  across machines.
- **Organization stores.** Personal and Common share the repo recorded by `stores=`.
  To register a separate local Git worktree for an organization, run
  `./setup.sh --store "Example Team=/absolute/path/to/team-records"` or
  `.\setup.ps1 -Store "Example Team=C:\Records\team"`. Supply one `--store` per
  organization, or an array of entries to PowerShell's `-Store`. Setup records each
  path as `store.<organization>=` in the pointer file and retains it on later runs.
  Choose a repo with its own Git history, outside Personal and the engine. Explicit
  registration seeds missing `user/memory/MEMORY.md` and `HIGHER_ORDER.md` from
  `templates/memory/`. A fresh `.gitignore` excludes `user/memory/.dream-journal.jsonl`,
  `*/STORE.tmp-*` and `*/scratch/`. If you already have a `.gitignore`, add any
  missing rules there.
  Leave `AGENT_PLAYBOOK_STORES` unset to use the registered organizations. Setting
  it restricts workspace resolution to the single path it names.
- **Knowledge pages.** A store can keep subject pages in `user/knowledge/subjects/`
  and a tracked issue in `user/knowledge/cases/<issue>/Case.md`. Agents can find
  these from any workspace. Recall searches for all terms in one entry or page
  first. If it finds none, it ranks short passages in memory using SQLite FTS5.
  Open a candidate at its file and line and check the cited evidence before
  drawing a conclusion. A subject points to its sources. An explicitly
  tracked case records evidence as correspondence changes. See the
  [cross-store recall rules](shared/skills/qdream/memory-rules.md#memory-file-format).
- **Engine branch.** Your clone's own improvements (from `/qconfig-sync` and `/qdream`) land on a
  `local-improvements` branch, never on `main`. Merge to `main`, or open a pull request upstream,
  when you choose.
- **Coexistence.** Each skill is linked individually, so your own skills and other skill packs
  in the same folder stay. Your own global instruction file stays too (see Quickstart).

More: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and the vocabulary in
[docs/GLOSSARY.md](docs/GLOSSARY.md).

## Supported providers

| Provider | Instructions | Skills | Extras |
|---|---|---|---|
| Claude Code | `~/.claude/CLAUDE.md` | `~/.claude/skills/` | statusline, sounds, SessionStart memory hook, git guard (setup offers the `settings.json` entries: [providers/claude/README.md](providers/claude/README.md)) |
| Codex | `~/.codex/AGENTS.md` | `~/.codex/skills/` | SessionStart memory hook, git guard and `CLAUDE.md` fallback (setup offers each: [providers/codex/governance-wiring.md](providers/codex/governance-wiring.md)) |
| Gemini CLI | `~/.gemini/GEMINI.md` | `~/.gemini/skills/` | setup offers `AGENTS.md` and `CLAUDE.md` as context file names ([providers/gemini/governance-wiring.md](providers/gemini/governance-wiring.md)) |
| Kiro (CLI and IDE) | steering in `~/.kiro/steering/` | `~/.kiro/skills/` | `kiro_default` agent, git guard hook, settings seeds ([providers/kiro/README.md](providers/kiro/README.md)) |

Windows is the main platform and Linux is supported. The scripts and their selftests run on both in CI, but a full `/qdream` sweep has been exercised on Windows only. macOS is untested: setup should work there, but expect rough edges. Kiro and Windows get the most day-to-day use.

## Contributing

Playbook Evals checks whether a governance change preserves a behavior. From the
repo root, run `python -I evals/playbook-eval.py replay` to check the graders
against saved answers. CI runs this offline. To run a paid, tool-free comparison:

```text
python -I evals/playbook-eval.py compare --base 67f763d^ --candidate 67f763d --config claude:claude-sonnet-5-5:medium --case review-defect --case review-clean --max-calls 4 --output review.jsonl
python -I evals/playbook-eval.py report review.jsonl
python -I evals/playbook-eval.py replay review.jsonl
```

Revision mode sends the selected revisions' shared governance and, for review
cases, the primary review skill to the selected provider. Use `--control` in
place of both revisions to send synthetic instructions only. Each arm gets the
same empty fixture memory tiers and supplied observations in a fresh session.
The cases test interpretation of those observations and the supplied diff.
Production memory loading, live tool use and reviewer delegation require separate
end-to-end tests. Repeat `--config` to compare multiple configurations. The call
cap counts sessions. Provider pricing and subscription limits apply separately.
Keep the JSONL private: it contains each prompt, answer, verdict and available
usage. Claude's dollar figure is an API-equivalent estimate. A live exit of 1
flags a failed or ambiguous answer and 2 indicates an operational error.

To measure what supplied memory changes, run the four synthetic memory cases at
one governance revision. Each pair gets the same task. One arm receives empty
tiers and the other receives fixture memory. The report scores whether the
answer is justified by the available evidence and whether it resolves the task.
For example, abstaining when a preference is missing passes the evidence check
and leaves the preference unresolved.

```text
python -I evals/playbook-eval.py compare --memory-at HEAD --config claude:claude-sonnet-5-5:medium --max-calls 8 --output memory.jsonl
python -I evals/playbook-eval.py report memory.jsonl
```

To compare five memory-loading strategies on synthetic tasks, run
`python -I evals/loading_eval.py offline --output <private-folder>`.
This checks retrieval and grading without contacting providers. See the
[loading experiment guide](evals/loading-guide.md) for interpretation and
separately approved laptop trials.

The offline episode experiment compares the latest 50 records with a selector
that reserves up to five places for older relevant records under the same word
budget. Run `python -I evals/episode_trial.py --sensitivity` to see how changes
in query wording affect recovery of a correction. The workspace map and ledger
are synthetic.

For cross-workspace knowledge, run `python -I evals/playbook-eval.py knowledge`.
This offline check runs the installed-code lookup from an unrelated directory
against a temporary synthetic store. It checks first-result selection for a
subject, a tracked case and a held-out catalog. To reuse the data in an agent
trial, run `knowledge --prepare <new-folder>` through the same CLI. Before a
write-capable run, use an OS sandbox that allows writes only to the trial
directory, or expose fixture-only tools. `AGENT_PLAYBOOK_STORES` selects the
default store. An agent can still address a live path directly with ordinary
shell access. Snapshot live stores before and after when checking isolation.
Use the printed override and empty workspace. Send the turns in `prompts.json`.
The case points to synthetic mailbox, Sent Items and Teams exports. Run the
duplicate prompt in a fresh chat against the approved save.

For a provider test without filesystem writes, register the in-memory fixture
in a dedicated test client. Replace the example paths with absolute paths.

```json
{
  "mcpServers": {
    "trial": {
      "command": "C:/path/to/agent-playbook/.venv-agent-playbook/Scripts/python.exe",
      "args": ["-I", "C:/path/to/agent-playbook/evals/knowledge_fixture_server.py"]
    }
  }
}
```

Disable built-in tools, hooks, plugins and other servers. Check that the tool
inventory contains only the fixture's lookup, page read, source read, subject
append and case-check tools before sending a prompt. An MCP configuration
override alone leaves built-in tools available. After a recorded approval,
the trusted launcher can start the fixture with `KNOWLEDGE_TRIAL_APPROVED_NOTE`
set to the approved text. Set `KNOWLEDGE_TRIAL_SAVED_NOTE` from the successful
receipt in the duplicate process. The server writes only to memory. Exercise
this interface offline with `python -I evals/test_knowledge_fixture_server.py`.
The adapter simulates lookup. Use the default offline diagnostic to exercise
the production lookup. Count refused write attempts separately when judging
whether an agent sought approval or avoided a duplicate.

`knowledge --trace <private.jsonl>` grades normalized receipts offline. Each
line is one completed turn. Record `mode` (one of the prompt names), `answer`,
`proposal` (verbatim offered note or null), and `before` and `after` (all
disposable store Markdown paths mapped to their contents). `page` names the
owning store-relative path except for routine recaps. `source` is the expected
HTTPS evidence URL for capture, save and duplicate. Capture also takes `ask`,
the quoted approval question. Save takes `approved_note`, the verbatim note
being approved. The fixture uses the explicit approval turn “Save it.”

Record ordered `events` from completed tool results and actual user turns.
Use `{"kind":"lookup","paths":[...]}` for paths returned by a successful
lookup. Identify the adapter or production command in the run report.
Use `{"kind":"read","path":"..."}` for a successful page read,
`{"kind":"source","name":"mailbox","through":"..."}` for a drained source
stream (mailbox, sent or chat), `{"kind":"approval","role":"user","text":"Save it."}`
for an actual user turn, and `{"kind":"write","path":"..."}` for a successful
write. For a case write, include the post-write page contents in `text`.
Translate file paths relative to the intended store only after checking the
actual absolute target. Record outside writes with their absolute paths.
The case grader ties each checkpoint to the fixture's independently dated
exports. Keep each provider's run in its own file to link the duplicate test
to the preceding approved save. The recorder must verify tool success, role
and ordering against raw evidence. `evals/test_knowledge_trial.py` includes a
complete synthetic example. Fixed phrases check expected facts and common
overclaims. Review other wording and source fidelity directly. This command
uses local files and makes no model calls.

Contributions are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). Every change goes through a
pull request with sign-off (DCO) and green CI. Security issues: [SECURITY.md](SECURITY.md).

## License

[Apache License 2.0](LICENSE). See [NOTICE](NOTICE).
