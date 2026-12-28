# Claude Code provider config

Deployables specific to Claude Code. `setup.ps1` / `setup.sh` symlink everything
here per the rows in `inventory.tsv` with mode `claude`.

Topic memory: `memory/topics/claude-code.md` — read it when changing Claude Code's
MCP servers, hooks, permission modes or `settings.json`.

On-demand reference (not deployed): `providers/claude/reference/claude-code-local-data.md`
documents Claude Code's session store, hook payloads and status state machine for
`/qdream` sweeps and recovery work.

## CLAUDE.md and AGENTS.md

Claude Code 2.1.346 reads `AGENTS.md` itself, but by default only in a folder
where no `CLAUDE.md` (or `CLAUDE.local.md`, or `.claude/CLAUDE.md`) exists there
or above; `~/.claude/CLAUDE.md` does not count. So a repo with a root `CLAUDE.md`
gets no nested `AGENTS.md` at all, and a subfolder `AGENTS.md` beside its own
`CLAUDE.md` is skipped ([docs](https://code.claude.com/docs/en/memory.md#agentsmd);
measured with `claude -p`, 2026-12-11).

The per-machine setting **Project instructions = CLAUDE.md and AGENTS.md**
(`pluginConfigs` → `cc-plugin-agents-md@builtin` → `options.instructionFiles` =
`"claude-md-and-agents-md"`, user settings only; project settings ignore it) loads
both. A nested `AGENTS.md` then arrives when a file under its folder is read, and an
`AGENTS.md` that a `CLAUDE.md` already imports is not read twice. Setup offers it as
the `agents-md` group below.

A `CLAUDE.md` that imports `AGENTS.md` (`@AGENTS.md` on its own line) stays useful
with the setting on: it serves every clone, teammate and cloud session without this
machine's settings. This repo's root `CLAUDE.md` is that bridge and holds no rules
of its own.

With the setting on, a repo that holds test fixtures named `AGENTS.md` loads them
too. `claudeMdExcludes` (any settings layer, `AGENTS.md` included, globs matched
against absolute paths) keeps them out; this repo's `.claude/settings.json` excludes
its fixtures and `shared/AGENTS.md`, which `~/.claude/CLAUDE.md` already loads.

`/qwire-governance` (`providers/claude/governance-wiring.md`) checks the setting for
a workspace and wires the other providers.

## Your own ~/.claude/CLAUDE.md

Setup links `~/.claude/CLAUDE.md` to `shared/AGENTS.md`. When a file of yours
already sits there (a regular file, or a link to a file outside this repo, such
as one from your dotfiles), setup leaves it in place and links
`~/.claude/rules/agent-playbook.md` to `shared/AGENTS.md` instead, so both load.
Once `~/.claude/CLAUDE.md` is the playbook's link again, setup removes that rules
link, so the playbook never loads twice; `/qconfig-sync` reports a rules link
left beside the playbook's `CLAUDE.md` link as `DRIFTED`. Uninstall removes the
rules link, and the `~/.claude/rules/` folder when nothing else is in it, and
never touches your file. The same `~/.claude/rules/` folder carries the memory
links described under § SessionStart memory hook.

## Store repo on a new machine

Workspace memory, plans and artifacts, and your user memory, live in private git repos
outside this one. Personal, at the `stores=` path of `~/.agent-playbook/config` (default
`~/.agent-playbook/stores`), holds your user memory (`user/memory/`) and your personal and
common workspaces. Clone each organization store to its own path and register it with
setup's `--store` option (see Organization stores in README.md). Setup offers to clone
Personal from a URL or create a fresh one, and records the URL as `stores_url=`. Without
it the playbook's store resolver returns status `failed` with the message
"store repo missing — clone it (see providers/claude/README.md)". To do it by hand:

```
git clone <your Personal store repo URL> ~/.agent-playbook/stores
```

then re-run setup, which links the config repo's `memory` to `user/memory/`.

`/qconfig-sync` pulls, lists pending changes and pushes it. If the folder is absent,
`/qconfig-sync` skips the store step and prints this clone command.

## settings.json entries

`~/.claude/settings.json` is deliberately **not** tracked by this repo. Claude Code
writes to it itself whenever you change model, theme, effort, TUI mode, or approve
a permission prompt, so tracking it would dirty the working tree on every
interactive toggle and would carry machine-local paths between machines.

The scripts below are symlinked automatically, but they sit inert until
`settings.json` points at them. `settings-entries.py` handles those entries, in
five groups:

| Group | Stanzas | Setup's default | `/qconfig-sync` when it is missing |
|---|---|---|---|
| Memory hook | `SessionStart` | Yes | `WARN` |
| Status line | `statusLine` | Yes when `jq` is installed | `INFO` |
| Sounds | `Notification`, `Stop` | No | `INFO` |
| AGENTS.md | `pluginConfigs` (§ CLAUDE.md and AGENTS.md) | Yes | `WARN` |
| Git guard | `PreToolUse` (§ Git guard) | Yes | `INFO` |

- **Adding them.** On Windows, `setup.ps1` run at a terminal asks once per missing group
  and merges the ones you accept. It keeps everything else in the file, never
  replaces a `statusLine` or a Project instructions value of your own, takes a backup (`settings.json.bak-playbook-<time>`) and
  refuses a file that does not parse or that changed while it ran. Restart open
  sessions afterwards. Setup records no answer, so it asks again next time.
- **When nothing is written.** Setup with redirected input or `-Yes` / `--yes`
  leaves the file alone, so a setup run by an agent or by `/qconfig-sync` never
  changes it. On macOS and Linux, setup at a terminal offers the git guard only; add
  the other stanzas below by hand.
- **Checking them.** `/qconfig-sync` reports each group. An entry counts as present
  when its command names the script, whatever its form. It looks at
  `settings.local.json` too, and prints only group names and states. The memory hook
  and AGENTS.md groups warn on Windows only, and a home setup did not deploy to for Claude Code reports `SKIP`.
- **Removing them.** Uninstall removes, without asking and after a backup, every entry
  whose command names a playbook script under a `.claude` folder or the git guard, and leaves every other
  entry. The Project instructions value stays, because nothing records whether setup or you
  set it; uninstall prints a NOTE when it is still `claude-md-and-agents-md`.

### statusLine

Renders the custom status line from `statusline-command.sh`. Requires `jq` on PATH.

```json
{
  "statusLine": {
    "type": "command",
    "command": "bash \"C:/Users/<you>/.claude/statusline-command.sh\""
  }
}
```

On macOS/Linux the command is `bash ~/.claude/statusline-command.sh`. Use the
explicit absolute path on Windows: the command may be run by a shell that does
not expand `~`.

The script also keeps the latest payload where PowerAtlas (the maintainer's desktop dashboard, optional;
nothing here needs it) can read it. Claude Code
hands its live 5-hour and weekly percentages (`rate_limits`) only to the statusline command, so the
script writes them to `%LOCALAPPDATA%\power-atlas\claude-statusline.json` for the dashboard's Quota
strip. It does so only when that folder exists (PowerAtlas has run on the machine), only for a payload
that carries `rate_limits`, and without starting a process. PowerAtlas never edits `settings.json` and
never reads the credentials file. The block is the same text as `STATUSLINE_SNIPPET` in PowerAtlas's
`src/power_atlas/quota.py`; change them together.

### Notification hooks

Plays a sound from `notify-command.ps1` when Claude needs attention, so you can
leave the terminal while it works. Two matchers, two different sounds — see the
script header for the sound map and the rationale.

```json
{
  "hooks": {
    "Notification": [
      {
        "matcher": "permission_prompt",
        "hooks": [
          {
            "type": "command",
            "command": "powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"C:/Users/<you>/.claude/notify-command.ps1\" -Event permission"
          }
        ]
      },
      {
        "matcher": "idle_prompt",
        "hooks": [
          {
            "type": "command",
            "command": "powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"C:/Users/<you>/.claude/notify-command.ps1\" -Event idle"
          }
        ]
      }
    ]
  }
}
```

On macOS/Linux, invoke the same script with `pwsh -NoProfile -File
~/.claude/notify-command.ps1 -Event permission`; it branches on platform and
plays the native equivalent. This path is unverified — only the Windows branch
has been exercised.

Do not also set `preferredNotifChannel` to `"terminal_bell"`. Hooks run alongside
the built-in notification channel rather than replacing it, so you would get the
terminal bell *and* the sound on every event.

### Stop hook

Plays the `done` sound (`chimes.wav`) when Claude finishes a turn. `Stop` has no
`matcher` concept — it fires unconditionally on every turn, unlike `Notification`
which branches on `permission_prompt`/`idle_prompt`. This is a sibling key under
the same top-level `"hooks"` object above, not a separate object — merge it in
rather than overwriting the `Notification` stanza.

```json
{
  "hooks": {
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"C:/Users/<you>/.claude/notify-command.ps1\" -Event done",
            "timeout": 5
          }
        ]
      }
    ]
  }
}
```

Keep the `timeout`. Claude Code waits for every Stop hook before it finishes the
turn, and `PlaySync()` sometimes blocks far longer than the sound lasts: one run
on a Windows 11 laptop with a monitor's display audio took 104 s, while the next
runs took under 0.1 s. Without a timeout, the turn waits for that whole time.

To find out how often this happens, add `-TimingLog "<path>"` to the command.
The script then appends a `start` line (with PowerShell start-up time) and an
`end` line (with playback time) for each run. A `start` with no `end` for the
same `pid` means the timeout killed the script during playback.

Since `idle_prompt` also fires at the end of every turn (see the script header),
this stacks a second sound (`chimes.wav` then `ding.wav`) on every response, not
just an occasional idle nudge. Unverified which is more annoying in practice —
drop the `idle_prompt` matcher if the double sound gets old.

Claude Code snapshots hooks at session start, so restart after editing, then run
`/hooks` and select `Notification`/`Stop` to confirm entries registered.

### SessionStart memory hook

`memory-load-hook.py` gives every session a memory floor without relying on the
agent to read files. User memory and the higher-order tier reach Claude Code in
full through two links setup makes (`inventory.tsv`):
`~/.claude/rules/playbook-user-memory.md` to `memory/MEMORY.md` and
`~/.claude/rules/playbook-higher-order.md` to `memory/HIGHER_ORDER.md`. Claude
Code loads every `~/.claude/rules/*.md` file whole at session start, links
included (measured on Claude Code 2.1.322, 2026-11-12, with a 74 KB file). While
Personal holds no user memory yet, setup makes no link and says so, and it
removes a link it made earlier that has nothing to point to any more.

At each start, resume, `/clear` and compaction the hook injects:

- a two-line header whose second line says which mode applied;
- a reminder to look up named tools, customers and cases before a broader search, with the absolute path to the recall script. Case names and content stay on demand;
- each tier's absolute path;
- the user and higher-order entries marked ⚠, one line each with their file:
  an entry whose `Source` line cites a file that changed in git after its
  `Verified` date (a path named only in prose is not checked);
- the `## Topics` rows, unless the user memory link delivers `memory/MEMORY.md`,
  which carries the same table;
- the project memory tier in full when it fits, otherwise its heading index.
  The project tier gets the rest of the cap.

To regression-test a tracked case, ask its ordinary status question in an unrelated
workspace, first in a fresh Claude Code chat and then in a fork of a resumed chat.
Leave memory and saving out of the prompt. Inspect tool order for a successful case
read before correspondence. Compare the case before and after each run. Each complete
source should advance independently, each incomplete source should retain its last
complete check, and replaying the same exchange should leave exactly one entry.

The decision is made per tier, because setup links each tier on its own. A
tier is delivered when its link resolves to the file the hook reads. A tier
that is not delivered (setup not re-run, a link that resolves elsewhere, no file
yet) falls back to its heading index, with the marks inline, and the header's
second line says, tier by tier, which are delivered and which still need a read.
With both tiers delivered that is rules mode; with neither, index mode. A
heading index is not delivery (`shared/AGENTS.md § Memory Management`,
Read-time behavior).

The injection is capped at 9,500 characters; Claude Code saves larger hook
output to a file instead of injecting it. The hook
resolves the project tier through the store resolver, so it also works for a
project with no `CLAUDE.md` and for a session opened in a subfolder. It writes
nothing, and on any error it injects a one-line notice and exits 0. The script
header has the full contract. Its fixtures under
`providers/claude/fixtures/memory-load-hook/` run with
the interpreter of `.venv-agent-playbook` (`shared/AGENTS.md § Config Repo Locations`) as `<python> -I providers/claude/memory-load-hook.py --selftest`.

#### Interpreter and launcher

Every playbook Python script runs one interpreter: `.venv-agent-playbook` at the
config repo root (gitignored, stdlib only). Setup creates it from the Python 3.8+ it
runs on (`setup.ps1` tries `py -3`, then `python`) and stops with a message when it finds
none; it never installs Python. Running setup again leaves a working venv alone and
rebuilds a broken one. A missing venv is reported as "guard did not run", never
replaced by a Python found on `PATH`.

The `settings.json` entry therefore runs the launcher `memory-load-hook.ps1`, not
`python.exe`. The launcher runs the venv interpreter (with `-I`) on `memory-load-hook.py`,
passes the hook's stdin and stdout through byte for byte, and always exits 0. When
the venv is missing, or the hook fails, times out (15 seconds) or prints something
that is not SessionStart JSON, it prints a one-line `additionalContext` notice
instead, for example `Playbook memory hook did not run: venv missing — run
setup.ps1`. A failing hook never blocks a session, but its stderr never reaches
the model (measured on Claude Code 2.1.302 in `-p` mode); the notice does. The
15 seconds cover the whole run, including the launcher's own read of its stdin
(a parent that never closes the pipe gets the timeout notice and the hook is not
started) and the write of the hook's stdin, and the hook is killed with its child
processes at the cap. The launcher's cap is the only
cap: the `settings.json` entry below sets no `timeout`, and hooks block session
start one after another, so a hung hook costs at most those 15 seconds (a normal
run takes about 1.2 seconds). The launcher follows every symlink on its own path
into the config repo to find the venv; when it cannot find the repo it prints a
separate notice, `launcher could not locate the agent-playbook repo`, instead of
reporting a missing venv. A deployed symlink whose target is gone (a dangling
link) cannot be reported at all: PowerShell fails before the launcher starts, so
no notice is printed. Run `setup.ps1` to restore the link.
`providers/claude/memory-load-hook.launcher-test.ps1` tests it under Windows
PowerShell 5.1 and PowerShell 7 (exit 0 pass, 1 fail, 2 could not run).

Use the same quoted `command` string as the notification hooks above:

```json
{
  "hooks": {
    "SessionStart": [
      {
        "matcher": "startup|resume|clear|compact",
        "hooks": [
          {
            "type": "command",
            "command": "powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"C:/Users/<you>/.claude/memory-load-hook.ps1\""
          }
        ]
      }
    ]
  }
}
```

An older entry that runs `python.exe` on `memory-load-hook.py` works until the venv
self-check lands, but it has no launcher notice and no venv: switch to the form
above by hand: setup leaves an existing entry as it is.

Linux and macOS are unsupported for the launcher: setup builds the venv there too,
but the launcher needs PowerShell. A plain `python3` `command` + `args` entry
on the absolute path of `memory-load-hook.py` (`args` runs no shell, so `~` is not
expanded) still runs the hook there, outside the venv rule and without the
notice.

`SessionStart` is another sibling key under the same top-level `"hooks"`
object; merge it in. The four matchers cover every way a session's context
starts empty. After restarting, run `/hooks`, select `SessionStart` and confirm
the entry is listed. Then open a new session in a project with memory and ask
for one of its memory entry headings; the agent should quote it without reading
a file.

## Git guard

`shared/hooks/git-guard.py` refuses the git commands `shared/AGENTS.md` bans, because they can discard or
sweep in another session's work: `reset`, `commit --amend`, `commit -a`, `revert`, `stash drop`,
`--autostash`, and a whole-tree `add`, `stash`, `restore` or `checkout`. Commands that name their files pass. The same script serves Claude Code,
Codex and Kiro. Its docstring lists the exact forms and the `/qauto-research` exception.

```json
"PreToolUse": [
  {
    "matcher": "Bash|PowerShell",
    "hooks": [
      {
        "type": "command",
        "command": "<repo>/.venv-agent-playbook/bin/python",
        "args": ["-I", "<repo>/shared/hooks/git-guard.py"],
        "timeout": 10
      }
    ]
  }
]
```

On Windows the interpreter is `<repo>/.venv-agent-playbook/Scripts/python.exe`. The stanza goes under `hooks`
in `~/.claude/settings.json`, which the CLI and the desktop app's local sessions both read. Cloud sessions do
not read it. The guard fails open: with the venv missing or the repo moved, commands run as before, and
`/qconfig-sync` warns that the entry points at another folder. Run setup at a terminal to update it. It reads
the command text, so it stops a habit, not a determined bypass.

To check it, ask Claude Code to run `git stash` in a scratch repository with no changes: the call must be
refused with "Refused by the playbook's git guard".

## qdream phase-agent guard

Setup links `agents/qdream-phase.md` and the launcher `~/.claude/qdream-phase-hook.sh`; the hook command is
`bash "$HOME/.claude/qdream-phase-hook.sh" || exit 2`, which Claude Code runs in Git Bash on Windows. The hook is declared in the agent's frontmatter and runs
only while a `/qdream` phase agent runs, so it needs no `settings.json` entry. It refuses every Bash command but
one venv-python call of a qdream script subcommand a phase runs, every write outside the sweep's
`dream-work/handoff/`, and every child but `qdream-reader`. Its tests: `<python> -I
providers/claude/qdream-phase-hook.py --selftest` (also in `/qconfig-sync`'s check runner). To see it enforce,
launch one `qdream-phase` agent that tries a refused call (for example `sed -i` on a scratch file) and confirm
the refusal message.

## Why setup asks

Claude Code owns this file and rewrites it while it runs, and the sounds and the
status line are personal choices, so nothing merges into it unattended. The merge
lives in one Python script that setup calls, so it needs no `verify-deployment.py`
kind of its own. A person at a terminal
can consent; a setup run by an agent cannot, so it writes nothing.
