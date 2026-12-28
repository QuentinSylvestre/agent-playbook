# Kiro provider config

Deployables specific to Kiro. `setup.ps1` / `setup.sh` symlink everything
here per the rows in `inventory.tsv` with mode `kiro`, on every platform
(Windows copy mode was retired 2026-09-20; `setup.ps1` needs Developer Mode
or an elevated shell to link). See
`providers/kiro/steering/kiro-guidelines.md § Symlinks and Folder Structure
in `.kiro/``.

Skills are links too. Until 2026-12 a shared skill with a Kiro overlay was
deployed as a generated copy; setup retires such a copy on its next run, when
every file in it is one the deploy lock names and you left unchanged, and
links the skill in its place. When the folder also holds files of yours, setup
keeps it as it is and warns that the skill is no longer updated there.

Setup records the copied and rendered `kiro-always` rows in the deploy lock
(`~/.agent-playbook/deploy-lock.tsv`). A re-run writes only the files that
changed. A file you edited there is moved to `<file>.bak` before setup writes
it again. Once a source is gone, setup removes the copy it wrote, or backs it
up when you edited it. A folder of yours at a skill's name is kept, and the
skill is not deployed there.

The rendered default agent includes the installed recall helper's absolute path.
This lets a customer-status question in any workspace open its tracked case
before searching correspondence.

On-demand reference material (never deployed) lives in `providers/kiro/reference/`
and is indexed from `memory/topics/kiro-cli.md`.

## Git guard hook

Setup writes `~/.kiro/hooks/playbook-git-guard.json` from `providers/kiro/hooks/`. It runs
`shared/hooks/git-guard.py` before each shell command (`providers/claude/README.md § Git guard`
says what it refuses). It is a rendered copy, because Kiro skips a hook file that is a link
(kirodotdev/Kiro issue 12626). Uninstall removes it. Relaunch `kiro-cli` after setup writes it.

Kiro Crew documents that it runs `~/.kiro/hooks` files for every agent in every chat, so the
same file serves both. None of this has been run in a live Kiro session yet. Known limits, from
Kiro's docs and public issue reports read 2026-12-28:

- `kiro-cli chat --no-interactive` is reported not to load hooks (issue 11598).
- A hook that fails to start or times out warns, and the command still runs.
- The matcher lists every name seen for the shell tool, because the exact one a v3 session
  sends is not confirmed.

To check it, ask for `git stash` in a scratch repository with no changes, in `kiro-cli` and in
Crew: the call must be refused with "Refused by the playbook's git guard".

## Manual hooks entries required

The other hooks in `~/.kiro/hooks/` are deliberately **not** tracked by this repo, for the same
reason `~/.claude/settings.json` isn't (see `providers/claude/README.md`):
the hook's `command` field embeds an absolute, user-specific path, so
committing a literal deployed copy would carry one machine's path to every
machine. Create the file by hand after running setup on a new machine.

### Stop hook -- kiro-cli v3 only

Plays the `done` sound by calling the same `notify-command.ps1` that Claude
Code's `Stop` hook uses (`providers/claude/notify-command.ps1`, deployed to
`~/.claude/notify-command.ps1`) -- deliberately shared across both harnesses
rather than duplicated, since the script itself has no Claude-specific
logic.

**Confirmed working on kiro-cli v3**, via `~/.kiro/logs/<session>/kiro.log`:
`[KiroAgent] v2 hooks loaded 1 standalone hooks from .kiro/hooks/` at session
start, and one `ContextualHookInvoked` line per turn. (That log line's "v2"
refers to Kiro's internal hooks-schema/engine version, not the kiro-cli
product version -- coincidental naming, confirmed against a v3 CLI session.)

A hook placed at the user-global `~/.kiro/hooks/` path merges with any
project-local `<project>/.kiro/hooks/` -- confirmed by testing both a
project-local-only file (worked) and both scopes populated with the same
hook simultaneously (fired twice, once per registration). The global path
below needs no per-project file.

**Untested on kiro-cli v2** -- the hook did not fire in testing (unclear
whether v2 lacks the feature or has a different loader). **Untested on Kiro
IDE.**

Create `~/.kiro/hooks/stop-sound.json` (create the `hooks/` directory if it
doesn't already exist):

```json
{
  "version": "v1",
  "hooks": [
    {
      "name": "stop-sound",
      "trigger": "Stop",
      "action": {
        "type": "command",
        "command": "powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"C:/Users/<you>/.claude/notify-command.ps1\" -Event done"
      }
    }
  ]
}
```

Hooks load once at session start ("hooks load at session start" per
`kiro.log`). After creating or editing this file, fully exit `kiro-cli` and
relaunch it -- a new message in an already-running session will not pick up
the change.

### Session tab title hook -- Windows Terminal and kiro-cli v3

The agent sets the saved session title with `update_session_information`.
This hook displays that same title as `kiro-cli - <workspace> - <title>` in
the Windows Terminal tab. `UserPromptSubmit` restores an existing title on
resume; `Stop` applies a title chosen or changed during the agent's turn.

Create `~/.kiro/hooks/session-tab-title.json` with the absolute path to this
repo substituted for `<repo>` in both commands:

```json
{
  "version": "v1",
  "hooks": [
    {
      "name": "restore-session-tab-title",
      "trigger": "UserPromptSubmit",
      "action": {
        "type": "command",
        "command": "powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"<repo>/providers/kiro/tab-title.ps1\""
      }
    },
    {
      "name": "apply-session-tab-title",
      "trigger": "Stop",
      "action": {
        "type": "command",
        "command": "powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"<repo>/providers/kiro/tab-title.ps1\""
      }
    }
  ]
}
```

The script requires an interactive Kiro TUI inside Windows Terminal. It reads
the v3 `session.json` named by the hook event, strips control characters
from the title, and writes the terminal control sequence to `CONOUT$`.
On `UserPromptSubmit`, it also sends a short TUI runtime and title-rule
reminder to the agent through hook stdout. The `Stop` hook stays silent.
Keep `chat.terminalTitle` off so Kiro does not overwrite the convention.
Fully exit and relaunch Kiro after changing the hook file or script.
