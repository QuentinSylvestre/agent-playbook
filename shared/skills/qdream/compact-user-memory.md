# User memory at session start

Before answering the first request, load user and higher-order memory once. If a SessionStart hook supplied the complete text, use it. If it supplied a file path, read that file. Otherwise resolve the config repo via **Config Repo Locations**. Use the file reader to open `~/.agent-playbook/config` if a shell lookup is denied. Run the config repo's `.venv-agent-playbook` Python on `shared/skills/qdream/scripts/compact-memory.py --materialize`. On Windows use `Scripts/python.exe`, on POSIX use `bin/python`. Read the Markdown file at the returned path.

Read from the first line in pages of at most 100 lines (`limit: 100`). If the reader gives a continuation `offset`, use that exact offset for the next page. Otherwise continue from the first unread line after each full page. Before answering, reach the end of the file with no skipped lines. If a page exceeds the reader's output limit, retry that range with a smaller limit.

If the renderer or file read is unavailable, read the canonical tiers from `memory/MEMORY.md` and `memory/HIGHER_ORDER.md` in the config repo. Use those sources for provenance, declines, write-time checks and sweeps. Project memory and topic triggers follow the usual rules.
