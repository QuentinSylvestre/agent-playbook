#!/usr/bin/env python3
"""codex-entries.py -- report, add and remove the playbook's entries in Codex's user configuration.

Three groups, each read from the user's ~/.codex/:
  fallback     config.toml top-level `project_doc_fallback_filenames = ["CLAUDE.md"]`: Codex then reads a
               folder's CLAUDE.md where that folder has no AGENTS.md. Missing: INFO.
  memory-hook  hooks.json SessionStart hook running ~/.codex/memory-load-hook.ps1 --harness codex, which puts
               the user, higher-order and project memory tiers into each session. Missing: WARN. Present
               but with no trust record in config.toml: WARN, because Codex skips a hook nobody approved
               without saying so (Codex 0.175.0, 2026-12-11: `codex exec` skipped it silently until the hook
               was approved once in the interactive TUI, which wrote a `[hooks.state.'<hooks.json>:
               session_start:<group>:<hook>']` table holding `trusted_hash`). This script cannot check the
               hash, only that the table exists.
  git-guard    hooks.json PreToolUse hook running shared/hooks/git-guard.py on each shell command. Missing: INFO.
               Present but not approved: WARN, as above.

Usage:
  codex-entries.py check [--home DIR]   Report the groups. Read-only. /qconfig-sync Step 3 runs this.
  codex-entries.py offer --home DIR     Ask once per missing group, then add the accepted ones. Setup runs this
                                        at a terminal. Writes nothing without a person.
  codex-entries.py remove --home DIR    Remove the playbook's entries. Setup's uninstall runs this.
  codex-entries.py --selftest

check prints one tab-separated line per group, OK|INFO|WARN|SKIP <TAB> group <TAB> state, and never a value
from the files. A home where setup did not deploy ~/.codex/memory-load-hook.ps1 reports SKIP. Exit 0 whatever
is found; 2 on a usage error or when the venv is missing.

offer asks about every group on Windows, and elsewhere about the git guard only (the memory hook's command is
a PowerShell launcher). It writes the TOML key as the
file's first line, the one place that is always top level, with a comment marking it as setup's; every
other byte of the file is kept, and a key that already holds any value is left alone. It appends one
group per hook to hooks.json and keeps every other hook. Each write takes a backup
(`<file>.bak-playbook-<time>`), is atomic, and is refused when the file changed while it ran, does not
parse, or is a link to a missing file. remove takes out only the marked key line and the hook command this
script writes; a key the user wrote stays, and a hooks.json left empty is deleted.

Stdlib only. config.toml is read with tomllib, so on Python 3.8-3.10 the fallback group is neither offered
nor removed, and check reports that.
"""

import argparse
import contextlib
import copy
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None


# --- venv guard stub: same text as the qdream scripts', except the one line naming where venv-selfcheck.py is ---
def _require_venv(script):
    """plan 261016 Phase 5: exit 2, "guard did not run: venv missing", unless this process runs in the
    dedicated venv. A run's first action: it loads only venv-selfcheck.py (by path, no bytecode cache,
    stdlib only) before any other sibling script is imported, so a broken sibling cannot hide the guard;
    if even that load fails it exits 2 with "venv self-check unavailable". The check itself lives only in
    venv-selfcheck.py. Not called at import: the hook imports some of these files."""
    import types
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), "shared", "skills", "qdream", "scripts", "venv-selfcheck.py")
    name = os.path.basename(script or __file__)
    try:
        with open(path, "rb") as fh:
            src = fh.read()
        mod = types.ModuleType("venv_selfcheck")
        mod.__file__ = path
        exec(compile(src, path, "exec", dont_inherit=True), mod.__dict__)
    except Exception as exc:
        sys.stderr.write("%s: guard did not run: venv self-check unavailable (%s: %s)\n"
                         % (name, type(exc).__name__, exc))
        sys.exit(2)
    mod.require(script or __file__)
# --- end venv guard stub ---


IS_WINDOWS = os.name == "nt"
KEY = "project_doc_fallback_filenames"
KEY_LINE = '%s = ["CLAUDE.md"]  # added by agent-playbook setup' % KEY
LAUNCHER = "memory-load-hook.ps1"
HOOK_MARK = "memory-load-hook"
OURS_RE = {"SessionStart": re.compile(r"\.codex[\\/]memory-load-hook\.ps1(?=$|[\"'\s])"),
           "PreToolUse": re.compile(r"\.venv-agent-playbook[\\/].*[\\/]shared[\\/]hooks[\\/]git-guard\.py(?=$|[\"'\s])")}
TRUST_NAME = {"SessionStart": "session_start", "PreToolUse": "pre_tool_use"}
TRUST_RE = re.compile(r"""^\s*\[\s*hooks\.state\.(['"])(?P<key>.*?)\1\s*\]""")
HOOK_TIMEOUT = 30
GUARD_TIMEOUT = 10
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
README = "providers/codex/governance-wiring.md"


class Refused(Exception):
    """The file cannot be changed safely. The message names no value from the file."""


def paths(home):
    codex = Path(home) / ".codex"
    return codex / "config.toml", codex / "hooks.json"


def read_bytes(path):
    """-> raw bytes or None when absent. OSError is the caller's."""
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def decode(raw):
    """-> (text without BOM, bom, eol)."""
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = (raw[3:] if bom else raw).decode("utf-8")
    return text, bom, "\r\n" if "\r\n" in text else "\n"


NEEDS_TOMLLIB = "cannot be read safely before Python 3.11 (no tomllib) -- re-create the venv with Python 3.11+"


def toml_value(text):
    """-> (parsed or None, problem or None). A problem string says what to do about it."""
    if tomllib is None:
        return None, NEEDS_TOMLLIB
    try:
        return tomllib.loads(text), None
    except tomllib.TOMLDecodeError:
        return None, "does not parse as TOML -- fix the file"


def fallback_state(data):
    """-> 'ours' (CLAUDE.md is listed), 'custom' (another value) or None."""
    if not isinstance(data, dict) or KEY not in data:
        return None
    value = data[KEY]
    return "ours" if isinstance(value, list) and "CLAUDE.md" in value else "custom"


def hook_command(home):
    home = str(home).replace("\\", "/")
    return 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%s/.codex/%s" --harness codex' % (home, LAUNCHER)


def guard_command():
    """deploy_model.py's command, so Codex and Kiro run the guard the same way."""
    path = os.path.join(REPO, "shared", "skills", "qconfig-sync", "scripts", "deploy_model.py")
    mod = types.ModuleType("deploy_model")
    mod.__file__ = path
    with open(path, "rb") as handle:  # compiled from source: the import loader would run a matching .pyc
        exec(compile(handle.read(), path, "exec", dont_inherit=True), mod.__dict__)
    return mod.guard_command(REPO)


def event_groups(data, event):
    hooks = data.get("hooks") if isinstance(data, dict) else None
    groups = hooks.get(event) if isinstance(hooks, dict) else None
    return groups if isinstance(groups, list) else []


def hook_position(data, event="SessionStart"):
    """-> (group index, hook index) of the first playbook hook of the event, or None."""
    for g, group in enumerate(event_groups(data, event)):
        inner = group.get("hooks") if isinstance(group, dict) else None
        for h, hook in enumerate(inner if isinstance(inner, list) else []):
            command = hook.get("command") if isinstance(hook, dict) else None
            if isinstance(command, str) and (HOOK_MARK in command if event == "SessionStart"
                                             else OURS_RE[event].search(command)):
                return g, h
    return None


def guard_state(data):
    """-> 'ours', 'stale' (it points at another playbook folder, so it may never run) or None."""
    position = hook_position(data, "PreToolUse")
    if position is None:
        return None
    hook = event_groups(data, "PreToolUse")[position[0]]["hooks"][position[1]]
    return "ours" if hook["command"] == guard_command() else "stale"


def trusted(config_text, hooks_path, position, event="SessionStart"):
    """True when config.toml holds a hooks.state table for this hook's position in hooks.json."""
    name = ":%s:" % TRUST_NAME[event]
    want = "%s%s%d:%d" % (os.path.normcase(os.path.normpath(str(hooks_path))), name, position[0], position[1])
    for line in config_text.splitlines():
        m = TRUST_RE.match(line)
        if not m:
            continue
        key = m.group("key").replace("\\\\", "\\") if m.group(1) == '"' else m.group("key")
        head, sep, tail = key.rpartition(name)
        if sep and os.path.normcase(os.path.normpath(head)) + sep + tail == want:
            return True
    return False


def _no_duplicate_keys(pairs):
    keys = [k for k, _v in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")
    return dict(pairs)


def load_both(home):
    """-> dict with config text/data, hooks data, raw bytes and problems."""
    config_path, hooks_path = paths(home)
    out = {"config_raw": None, "config_text": "", "config": {}, "config_problem": None,
           "hooks_raw": None, "hooks": {}, "hooks_problem": None}
    try:
        out["config_raw"] = read_bytes(config_path)
    except OSError as exc:
        out["config_problem"] = "cannot be read (%s)" % type(exc).__name__
    if out["config_raw"] is not None:
        try:
            out["config_text"] = decode(out["config_raw"])[0]
            out["config"], out["config_problem"] = toml_value(out["config_text"])
        except UnicodeDecodeError:
            out["config_problem"] = "is not UTF-8"
    try:
        out["hooks_raw"] = read_bytes(hooks_path)
    except OSError as exc:
        out["hooks_problem"] = "cannot be read (%s)" % type(exc).__name__
    if out["hooks_raw"] is not None:
        try:
            data = json.loads(out["hooks_raw"].decode("utf-8-sig"), object_pairs_hook=_no_duplicate_keys)
            if isinstance(data, dict):
                out["hooks"] = data
            else:
                out["hooks_problem"] = "is not a JSON object"
        except UnicodeDecodeError:
            out["hooks_problem"] = "is not UTF-8"
        except ValueError as exc:
            out["hooks_problem"] = "has a duplicate key" if str(exc) == "duplicate key" else "does not parse as JSON"
    return out


def check(home):
    config_path, hooks_path = paths(home)
    if not os.path.lexists(str(Path(home) / ".codex" / LAUNCHER)):
        print("SKIP\tcodex-settings\tnot deployed for Codex in this home")
        return 0
    s = load_both(home)
    if s["config_problem"]:
        print("WARN\tfallback\tconfig.toml %s" % s["config_problem"])
    else:
        state = fallback_state(s["config"])
        how = "run setup at a terminal to add it" if IS_WINDOWS else "add it by hand"
        print({"ours": "OK\tfallback\tpresent", "custom": "OK\tfallback\tyour own project_doc_fallback_filenames"}.get(
            state, "INFO\tfallback\tnot set, so Codex ignores CLAUDE.md -- %s (%s)" % (how, README)))
    if s["hooks_problem"]:
        print("WARN\tmemory-hook\thooks.json %s -- fix the file" % s["hooks_problem"])
        print("WARN\tgit-guard\thooks.json %s -- fix the file" % s["hooks_problem"])
        return 0
    position = hook_position(s["hooks"])
    if position is None:
        if IS_WINDOWS:
            print("WARN\tmemory-hook\tnot set, so Codex sessions start without playbook memory -- run setup at a "
                  "terminal to add it (%s)" % README)
        else:
            print("SKIP\tmemory-hook\tnot set; its launcher is not supported on this platform (%s)" % README)
    elif not trusted(s["config_text"], hooks_path, position):
        print("WARN\tmemory-hook\tpresent but not approved, so Codex skips it -- start codex in a terminal once "
              "and approve the hook it lists for review")
    else:
        print("OK\tmemory-hook\tpresent and approved")
    position = hook_position(s["hooks"], "PreToolUse")
    if position is None:
        print("INFO\tgit-guard\tnot set -- run setup at a terminal to add it (%s)" % README)
    elif guard_state(s["hooks"]) == "stale":
        print("WARN\tgit-guard\tpoints at another playbook folder -- run setup at a terminal to update it")
    elif not trusted(s["config_text"], hooks_path, position, "PreToolUse"):
        print("WARN\tgit-guard\tpresent but not approved, so Codex skips it -- start codex in a terminal once "
              "and approve the hook it lists for review")
    else:
        print("OK\tgit-guard\tpresent and approved")
    return 0


def write_file(path, original, payload):
    """Back up, then replace atomically, or delete when payload is None. Refuses when the file changed
    since `original` was read, or when it is a link to a missing file."""
    if os.path.islink(str(path)) and not os.path.exists(str(path)):
        raise Refused("it is a link to a missing file")
    target = Path(os.path.realpath(str(path)))
    current = read_bytes(target)
    if current != original:
        raise Refused("it changed while this ran, so nothing was written; run again")
    target.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if current is not None:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = target.with_name("%s.bak-playbook-%s" % (target.name, stamp))
        serial = 1
        while backup.exists():
            serial += 1
            backup = target.with_name("%s.bak-playbook-%s-%d" % (target.name, stamp, serial))
        shutil.copy2(str(target), str(backup))
    if payload is None:
        os.unlink(str(target))
        return backup
    fd, tmp = tempfile.mkstemp(prefix=target.name + ".tmp-", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
        if current is not None:
            shutil.copymode(str(target), tmp)
        os.replace(tmp, str(target))
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    return backup


def with_key(raw):
    """-> new bytes of config.toml with the key line above the first table."""
    if raw is None:
        return (KEY_LINE + "\n").encode("utf-8")
    text, bom, eol = decode(raw)
    out = KEY_LINE + eol + text  # line one is top level whatever follows, so the file stays valid
    return (b"\xef\xbb\xbf" if bom else b"") + out.encode("utf-8")


def without_key(raw):
    """-> new bytes with setup's marked key line removed, or None when it is not there."""
    text, bom, eol = decode(raw)
    lines = text.split(eol)
    for i, line in enumerate(lines):
        if line.strip() == KEY_LINE:
            out = eol.join(lines[:i] + lines[i + 1:])
            try:
                if fallback_state(tomllib.loads(out)) is not None:
                    raise Refused("the key is set twice; remove it by hand")
            except tomllib.TOMLDecodeError:
                raise Refused("removing the key would break the file")
            return (b"\xef\xbb\xbf" if bom else b"") + out.encode("utf-8")
    return None


def with_hook(data, home, event="SessionStart"):
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise Refused("its hooks key is not an object")
    groups = hooks.setdefault(event, [])
    if not isinstance(groups, list):
        raise Refused("its %s hooks are not a list" % event)
    if guard_state(data) == "stale" and event == "PreToolUse":
        g, h = hook_position(data, event)
        groups[g]["hooks"][h]["command"] = guard_command()
    elif event == "PreToolUse":
        groups.append({"matcher": "Bash",
                       "hooks": [{"type": "command", "command": guard_command(), "timeout": GUARD_TIMEOUT}]})
    else:
        groups.append({"hooks": [{"type": "command", "command": hook_command(home), "timeout": HOOK_TIMEOUT}]})
    return data


def strip_hook(data, event="SessionStart"):
    """Remove the playbook's hooks of one event. -> (changed, moved): moved is True when another
    hook of that event changed position, which Codex's approval record is keyed by."""
    hooks = data.get("hooks")
    groups = hooks.get(event) if isinstance(hooks, dict) else None
    if not isinstance(groups, list):
        return False, False
    changed, moved, kept_groups = False, False, []
    for group in groups:
        inner = group.get("hooks") if isinstance(group, dict) else None
        if not isinstance(inner, list):
            moved = moved or changed
            kept_groups.append(group)
            continue
        kept = [h for h in inner if not (isinstance(h, dict) and isinstance(h.get("command"), str)
                                         and OURS_RE[event].search(h["command"]))]
        if len(kept) != len(inner):
            moved = moved or any(inner.index(h) != k for k, h in enumerate(kept))
            changed = True
            group["hooks"] = kept
        elif changed and kept and len(kept_groups) != groups.index(group):
            moved = True
        if kept or len(kept) == len(inner):  # a group the user left empty keeps its place
            kept_groups.append(group)
    if kept_groups:
        hooks[event] = kept_groups
    else:
        del hooks[event]
    if not hooks:
        del data["hooks"]
    return changed, moved


def json_bytes(data, raw=None):
    """Serialize, keeping the BOM and line ending of `raw` when given."""
    bom, eol = False, "\n"
    if raw:
        bom = raw.startswith(b"\xef\xbb\xbf")
        eol = "\r\n" if b"\r\n" in raw else "\n"
    text = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").replace("\n", eol)
    return (b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8")


def offer(home, ask=None, tty=None):
    """Interactive merge. `ask` and `tty` exist for the selftest."""
    if not IS_WINDOWS:
        print("  NOTE: add the other Codex entries by hand on this platform: see %s" % README)
    if tty is None:
        tty = sys.stdin.isatty() and sys.stdout.isatty()
    if not tty:
        print("  NOTE: this terminal cannot prompt, so the Codex configuration was not changed. Run setup "
              "yourself at a terminal (on Windows, setup.ps1 from PowerShell) to add the Codex entries, or see %s." % README)
        return 0
    config_path, hooks_path = paths(home)
    s = load_both(home)
    questions = []
    if not IS_WINDOWS:
        pass
    elif s["config_problem"]:
        print("  NOTE: config.toml %s; the fallback key was not offered" % s["config_problem"])
    elif fallback_state(s["config"]) == "custom":
        print("  KEPT: your own project_doc_fallback_filenames")
    elif fallback_state(s["config"]) is None:
        questions.append(("fallback", "CLAUDE.md as Codex's fallback instructions file, for folders without an AGENTS.md"))
    if s["hooks_problem"]:
        print("  WARN: hooks.json %s; its hooks were not offered" % s["hooks_problem"])
    else:
        if IS_WINDOWS and hook_position(s["hooks"]) is None:
            questions.append(("memory", "the SessionStart memory hook, which loads playbook memory into each Codex session"))
        if guard_state(s["hooks"]) != "ours":
            questions.append(("guard", "the git guard (it points at another playbook folder now)" if guard_state(s["hooks"]) else
                              "the git guard, which refuses git commands that can discard or sweep in other "
                              "sessions' work (reset, amend, revert, whole-tree add, stash and restore)"))
    if not questions:
        print("  OK: the Codex entries are present")
        return 0
    ask = ask or input
    chosen = []
    print("Codex entries in ~/.codex/:")
    for group, what in questions:
        try:
            answer = ask("  Add %s? [Y/n] " % what).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("")
            print("  NOTE: the Codex configuration was not changed")
            return 0
        if answer in ("", "y", "yes"):
            chosen.append(group)
    if not chosen:
        print("  NOTE: the Codex configuration was not changed. Setup asks again next time; see %s." % README)
        return 0
    for group in chosen:
        try:
            if group == "fallback":
                backup = write_file(config_path, s["config_raw"], with_key(s["config_raw"]))
                name = "config.toml"
            else:
                data = with_hook(copy.deepcopy(s["hooks"]), home, "PreToolUse" if group == "guard" else "SessionStart")
                payload = json_bytes(data, s["hooks_raw"])
                backup = write_file(hooks_path, s["hooks_raw"], payload)
                s["hooks"], s["hooks_raw"] = data, payload  # a second hook is added to what this write left
                name = "hooks.json"
        except (Refused, OSError, UnicodeError) as exc:
            reason = str(exc) if isinstance(exc, Refused) else type(exc).__name__
            print("  WARN: %s was not changed: %s" % ("config.toml" if group == "fallback" else "hooks.json", reason))
            continue
        if backup:
            print("  BACKUP: ~/.codex/%s" % backup.name)
        print("  ADDED: %s (%s)" % (group, name))
        if group != "fallback":
            print("  NOTE: Codex runs a new hook only after you approve it: start codex in a terminal and accept "
                  "the hook it lists for review. Until then it is skipped without a message.")
    return 0


def remove(home):
    config_path, hooks_path = paths(home)
    s = load_both(home)
    if s["config_raw"] is not None and s["config_problem"]:
        print("  KEPT: ~/.codex/config.toml %s; remove the line ending in '# added by agent-playbook setup' by hand"
              % s["config_problem"])
    elif s["config_raw"] is not None:
        try:
            new = without_key(s["config_raw"])
            if new is not None:
                backup = write_file(config_path, s["config_raw"], new)
                print("  REMOVED: the fallback key from ~/.codex/config.toml (backup: %s)" % backup.name)
            elif fallback_state(s["config"]) is not None:
                print("  KEPT: your own project_doc_fallback_filenames in ~/.codex/config.toml")
        except (Refused, OSError, UnicodeError) as exc:
            print("  KEPT: ~/.codex/config.toml: %s" % (str(exc) if isinstance(exc, Refused) else type(exc).__name__))
    if s["hooks_problem"]:
        print("  KEPT: ~/.codex/hooks.json %s; remove the playbook's hook by hand" % s["hooks_problem"])
        return 0
    changed = moved = False
    for event in OURS_RE if s["hooks_raw"] is not None else ():
        result = strip_hook(s["hooks"], event)
        changed, moved = changed or result[0], moved or result[1]
    if changed:
        try:
            payload = json_bytes(s["hooks"], s["hooks_raw"]) if s["hooks"] else None
            backup = write_file(hooks_path, s["hooks_raw"], payload)
            print("  REMOVED: the playbook's hooks from ~/.codex/hooks.json%s (backup: %s)"
                  % ("" if payload else ", now empty and deleted", backup.name))
            if moved:
                print("  NOTE: other hooks in ~/.codex/hooks.json moved up one place. Codex records a "
                      "hook's approval by its place, so approve them again in an interactive codex session.")
        except (Refused, OSError, UnicodeError) as exc:
            print("  KEPT: ~/.codex/hooks.json: %s" % (str(exc) if isinstance(exc, Refused) else type(exc).__name__))
    return 0


# --- selftest ---------------------------------------------------------------

def _capture(func, *args, **kwargs):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = func(*args, **kwargs)
    return code, out.getvalue()


def _put(home, name, content):
    path = Path(home) / ".codex" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    return path


def _get(home, name):
    return (Path(home) / ".codex" / name).read_bytes()


def _answers(*replies):
    queue = list(replies)
    return lambda prompt: queue.pop(0) if queue else "n"


CONFIG = 'model = "m"\r\nnotify = [ "a" ]\r\n\r\n[projects.\'C:\\x\']\r\ntrust_level = "trusted"\r\n'


def _case_not_deployed_skips(home):
    assert _capture(check, home)[1].startswith("SKIP\tcodex-settings")


def _case_missing_groups_reported(home):
    _put(home, LAUNCHER, "x")
    out = _capture(check, home)[1]
    assert "INFO\tfallback" in out and ("WARN\tmemory-hook" if IS_WINDOWS else "SKIP\tmemory-hook") in out, out


def _case_key_inserted_above_first_table_keeping_bytes(home):
    _put(home, "config.toml", CONFIG)
    _capture(offer, home, ask=_answers("y", "n"), tty=True)
    text = _get(home, "config.toml").decode("utf-8")
    assert text == KEY_LINE + "\r\n" + CONFIG, repr(text)
    assert tomllib.loads(text)[KEY] == ["CLAUDE.md"]
    assert len(list((Path(home) / ".codex").glob("config.toml.bak-playbook-*"))) == 1


def _case_key_with_bom_and_no_table(home):
    _put(home, "config.toml", b'\xef\xbb\xbfmodel = "m"\n')
    _capture(offer, home, ask=_answers("y", "n"), tty=True)
    raw = _get(home, "config.toml")
    assert raw == b'\xef\xbb\xbf' + KEY_LINE.encode() + b'\nmodel = "m"\n', raw


def _case_key_in_absent_file(home):
    _capture(offer, home, ask=_answers("y", "n"), tty=True)
    assert _get(home, "config.toml") == (KEY_LINE + "\n").encode()


def _case_key_only_inside_a_table_is_not_top_level(home):
    _put(home, "config.toml", '[profiles.x]\n%s\n' % KEY_LINE)
    assert fallback_state(tomllib.loads(_get(home, "config.toml").decode())) is None
    _capture(offer, home, ask=_answers("y", "n"), tty=True)
    data = tomllib.loads(_get(home, "config.toml").decode())
    assert data[KEY] == ["CLAUDE.md"] and data["profiles"]["x"][KEY] == ["CLAUDE.md"], data


def _case_other_value_kept(home):
    original = 'project_doc_fallback_filenames = ["NOTES.md"]\n'
    _put(home, "config.toml", original)
    out = _capture(offer, home, ask=_answers("y", "y"), tty=True)[1]
    assert "KEPT: your own" in out and _get(home, "config.toml").decode() == original, out
    _capture(remove, home)
    assert _get(home, "config.toml").decode() == original


def _case_unparseable_toml_untouched(home):
    _put(home, "config.toml", "model = \n")
    out = _capture(offer, home, ask=_answers("y", "n"), tty=True)[1]
    assert _get(home, "config.toml") == b"model = \n" and "does not parse" in out, out


def _case_hook_appended_beside_others(home):
    other = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine"}]}],
                       "SessionStart": [{"hooks": [{"type": "command", "command": "theirs"}]}]}}
    _put(home, "hooks.json", json.dumps(other))
    _capture(offer, home, ask=_answers("n", "y"), tty=True)
    data = json.loads(_get(home, "hooks.json"))
    assert data["hooks"]["Stop"] == other["hooks"]["Stop"], data
    groups = data["hooks"]["SessionStart"]
    assert groups[0]["hooks"][0]["command"] == "theirs" and len(groups) == 2, groups
    ours = groups[1]["hooks"][0]
    assert ours["command"].endswith('/.codex/memory-load-hook.ps1" --harness codex') and ours["timeout"] == HOOK_TIMEOUT
    assert ours["command"].startswith("powershell.exe "), ours


def _case_trust_record_read(home):
    _put(home, LAUNCHER, "x")
    _put(home, "hooks.json", json.dumps(with_hook({}, home)))
    hooks = str(Path(home) / ".codex" / "hooks.json")
    _put(home, "config.toml", "model = 1\n")
    assert "WARN\tmemory-hook\tpresent but not approved" in _capture(check, home)[1]
    _put(home, "config.toml", "model = 1\n\n[hooks.state.'%s:session_start:0:0']\ntrusted_hash = \"sha256:x\"\n" % hooks)
    assert "OK\tmemory-hook\tpresent and approved" in _capture(check, home)[1]
    _put(home, "config.toml", "[hooks.state.'%s:session_start:1:0']\ntrusted_hash = \"x\"\n" % hooks)
    assert "not approved" in _capture(check, home)[1], "a record for another position is not ours"


def _case_second_offer_changes_nothing(home):
    _put(home, "config.toml", CONFIG)
    _capture(offer, home, ask=_answers("y", "y", "y"), tty=True)
    before = (_get(home, "config.toml"), _get(home, "hooks.json"))
    out = _capture(offer, home, ask=_answers(), tty=True)[1]
    assert "OK: the Codex entries are present" in out and (_get(home, "config.toml"), _get(home, "hooks.json")) == before, out


def _case_remove_restores_files(home):
    _put(home, "config.toml", CONFIG)
    other = {"hooks": {"Stop": [{"hooks": [{"command": "mine"}]}]}}
    _put(home, "hooks.json", json.dumps(other))
    _capture(offer, home, ask=_answers("y", "y"), tty=True)
    _capture(remove, home)
    assert _get(home, "config.toml").decode() == CONFIG, repr(_get(home, "config.toml"))
    assert json.loads(_get(home, "hooks.json")) == other


def _case_without_tty_writes_nothing(home):
    out = _capture(offer, home, ask=_answers(), tty=False)[1]
    assert "cannot prompt" in out and not (Path(home) / ".codex" / "config.toml").exists(), out


def _case_declined_writes_nothing(home):
    _put(home, "config.toml", CONFIG)
    _capture(offer, home, ask=_answers("n", "n"), tty=True)
    assert _get(home, "config.toml").decode() == CONFIG and not (Path(home) / ".codex" / "hooks.json").exists()


def _case_key_safe_beside_multiline_values(home):
    original = ('developer_instructions = \"\"\"\nRead the docs.\n[Style guide](https://x)\n\"\"\"\n'
                'x = [\n  [1, 2],\n]\n')
    _put(home, "config.toml", original)
    _capture(offer, home, ask=_answers("y", "n"), tty=True)
    data = tomllib.loads(_get(home, "config.toml").decode())
    assert data[KEY] == ["CLAUDE.md"] and data["developer_instructions"] == "Read the docs.\n[Style guide](https://x)\n", data
    assert data["x"] == [[1, 2]], data
    _capture(remove, home)
    assert _get(home, "config.toml").decode() == original


def _case_users_own_plain_key_survives_remove(home):
    original = 'project_doc_fallback_filenames = ["CLAUDE.md"]\nmodel = "m"\n'
    _put(home, "config.toml", original)
    out = _capture(remove, home)[1]
    assert _get(home, "config.toml").decode() == original and "KEPT: your own" in out, out


def _case_no_tomllib_neither_offers_nor_removes(home):
    global tomllib
    _put(home, LAUNCHER, "x")
    _put(home, "config.toml", KEY_LINE + "\nmodel = 1\n")
    saved = tomllib
    tomllib = None
    try:
        assert "3.11" in _capture(check, home)[1]
        out = _capture(remove, home)[1]
        assert "KEPT" in out and _get(home, "config.toml").decode() == KEY_LINE + "\nmodel = 1\n", out
        _put(home, "config.toml", "model = 1\n")
        _capture(offer, home, ask=_answers("y", "n"), tty=True)
        assert _get(home, "config.toml").decode() == "model = 1\n"
    finally:
        tomllib = saved


def _case_concurrent_change_refused(home):
    path = _put(home, "config.toml", "model = 1\n")
    try:
        write_file(path, b"model = 0\n", b"x")
    except Refused:
        assert _get(home, "config.toml") == b"model = 1\n"
        return
    raise AssertionError("a file that changed after it was read was overwritten")


def _case_remove_keeps_foreign_session_hooks(home):
    ours = {"type": "command", "command": hook_command(home), "timeout": HOOK_TIMEOUT}
    mine = {"type": "command", "command": "mine.ps1"}
    other = {"type": "command", "command": "other.ps1"}
    _put(home, "hooks.json", json.dumps({"hooks": {"SessionStart": [{"hooks": [ours, mine]}, {"hooks": [other]}]}}))
    out = _capture(remove, home)[1]
    groups = json.loads(_get(home, "hooks.json"))["hooks"]["SessionStart"]
    assert groups == [{"hooks": [mine]}, {"hooks": [other]}], groups
    assert "moved up" in out, out


def _case_remove_keeps_a_similarly_named_user_hook(home):
    mine = {"type": "command", "command": "pwsh -File C:/tools/memory-load-hook.ps1"}
    _put(home, "hooks.json", json.dumps({"hooks": {"SessionStart": [{"hooks": [mine]}]}}))
    _capture(remove, home)
    assert json.loads(_get(home, "hooks.json"))["hooks"]["SessionStart"] == [{"hooks": [mine]}]


def _case_remove_last_hook_deletes_empty_file(home):
    _put(home, "hooks.json", json.dumps(with_hook({}, home)))
    out = _capture(remove, home)[1]
    assert not (Path(home) / ".codex" / "hooks.json").exists() and "deleted" in out and "moved" not in out, out
    assert list((Path(home) / ".codex").glob("hooks.json.bak-playbook-*"))


def _case_hooks_bom_crlf_kept_and_duplicates_refused(home):
    _put(home, "hooks.json", b'\xef\xbb\xbf{\r\n  "a": 1\r\n}\r\n')
    _capture(offer, home, ask=_answers("n", "y"), tty=True)
    raw = _get(home, "hooks.json")
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b""), raw
    _put(home, "hooks.json", '{"a": 1, "a": 2}')
    out = _capture(offer, home, ask=_answers("n", "y"), tty=True)[1]
    assert "duplicate key" in out and _get(home, "hooks.json") == b'{"a": 1, "a": 2}', out


def _case_dangling_link_refused(home):
    codex = Path(home) / ".codex"
    codex.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(str(Path(home) / "missing.json"), str(codex / "hooks.json"))
    except (OSError, NotImplementedError):
        return  # no symlink privilege here: the case cannot be set up
    out = _capture(offer, home, ask=_answers("n", "y"), tty=True)[1]
    assert "link to a missing file" in out and not (Path(home) / "missing.json").exists(), out


def _case_git_guard_added_checked_and_removed(home):
    _put(home, LAUNCHER, "x")
    mine = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "mine"}]}]}}
    _put(home, "hooks.json", json.dumps(mine))
    _capture(offer, home, ask=_answers("n", "y", "y"), tty=True)
    data = json.loads(_get(home, "hooks.json"))
    assert len(data["hooks"]["SessionStart"]) == 1 and len(data["hooks"]["PreToolUse"]) == 2, data
    assert "WARN\tgit-guard\tpresent but not approved" in _capture(check, home)[1]
    hooks = str(Path(home) / ".codex" / "hooks.json")
    _put(home, "config.toml", "[hooks.state.'%s:pre_tool_use:1:0']\ntrusted_hash = \"x\"\n" % hooks)
    assert "OK\tgit-guard\tpresent and approved" in _capture(check, home)[1]
    _capture(remove, home)
    assert json.loads(_get(home, "hooks.json")) == mine


def _case_git_guard_of_another_repo_is_stale_and_updated(home):
    _put(home, LAUNCHER, "x")
    good = with_hook({}, home, "PreToolUse")
    old = json.loads(json.dumps(good).replace(json.dumps(guard_command())[1:-1],
                                              '/gone/.venv-agent-playbook/bin/python -I /gone/shared/hooks/git-guard.py'))
    _put(home, "hooks.json", json.dumps(old))
    assert "WARN\tgit-guard\tpoints at another" in _capture(check, home)[1]
    _capture(offer, home, ask=_answers("n", "n", "y"), tty=True)
    assert json.loads(_get(home, "hooks.json")) == good


def _case_failed_first_write_does_not_reach_the_second(home):
    global write_file
    real, calls = write_file, []

    def flaky(*args):
        calls.append(1)
        if len(calls) == 1:
            raise Refused("forced")
        return real(*args)
    write_file = flaky
    try:
        _capture(offer, home, ask=_answers("n", "y", "y"), tty=True)
    finally:
        write_file = real
    assert list(json.loads(_get(home, "hooks.json"))["hooks"]) == ["PreToolUse"]


def _case_remove_keeps_a_users_empty_group(home):
    mine = {"hooks": [{"type": "command", "command": "mine"}]}
    data = {"hooks": {"PreToolUse": [{"hooks": []}, mine]}}
    _put(home, "hooks.json", json.dumps(with_hook(copy.deepcopy(data), home, "PreToolUse")))
    _capture(remove, home)
    assert json.loads(_get(home, "hooks.json")) == data


def _case_git_guard_command_refuses_in_each_shell(home):
    payload = json.dumps({"tool_input": {"command": "git stash"}, "cwd": str(home)}).encode("utf-8")
    shells = [None]  # the system shell: cmd.exe on Windows, sh elsewhere
    if os.name == "nt":  # Codex appends an exit-code line like this one under PowerShell
        shells.append(["powershell.exe", "-NoProfile", "-Command", guard_command() + "\nexit $LASTEXITCODE"])
    for argv in shells:
        done = subprocess.run(argv or guard_command(), shell=argv is None, input=payload,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert done.returncode == 2 and b"git guard" in done.stderr, (argv, done)


def _case_non_windows_offers_the_git_guard_only(home):
    global IS_WINDOWS
    IS_WINDOWS = False
    try:
        _capture(offer, home, ask=_answers("y", "y"), tty=True)
    finally:
        IS_WINDOWS = True
    assert list(json.loads(_get(home, "hooks.json"))["hooks"]) == ["PreToolUse"]
    assert not (Path(home) / ".codex" / "config.toml").exists()


def _case_values_never_printed(home):
    _put(home, LAUNCHER, "x")
    _put(home, "config.toml", 'api_key = "secret-marker"\n%s\n' % KEY_LINE)
    assert "secret-marker" not in _capture(check, home)[1]


def selftest():
    global IS_WINDOWS
    cases = [(n[len("_case_"):], f) for n, f in sorted(globals().items()) if n.startswith("_case_")]
    failed = 0
    saved = IS_WINDOWS
    IS_WINDOWS = True  # most groups are Windows-only, and every OS tests them
    try:
        for name, func in cases:
            with tempfile.TemporaryDirectory(prefix="ce-") as home:
                try:
                    func(home)
                except Exception as exc:  # a selftest reports every case, whatever went wrong in one
                    failed += 1
                    print("FAIL %s: %s: %s" % (name, type(exc).__name__, exc))
                else:
                    print("PASS %s" % name)
    finally:
        IS_WINDOWS = saved
    print("selftest: %d case(s), %d failed" % (len(cases), failed))
    return 1 if failed else 0


def main(argv=None):
    _require_venv(__file__)
    for s in (sys.stdout, sys.stderr):
        if s is not None and hasattr(s, "reconfigure"):
            with contextlib.suppress(OSError, ValueError):
                s.reconfigure(encoding="utf-8")
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["--selftest"]:
        return selftest()
    ap = argparse.ArgumentParser(description="Report, add and remove the playbook's Codex entries.")
    ap.add_argument("action", choices=("check", "offer", "remove"))
    ap.add_argument("--home")
    args = ap.parse_args(argv)
    if args.action != "check" and not args.home:
        ap.error("%s needs --home" % args.action)
    home = Path(args.home) if args.home else Path(os.environ.get("USERPROFILE") or Path.home()) if IS_WINDOWS \
        else Path(os.environ.get("HOME") or Path.home())
    return {"check": check, "offer": offer, "remove": remove}[args.action](home)


if __name__ == "__main__":
    sys.exit(main())
