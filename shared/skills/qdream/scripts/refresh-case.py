#!/usr/bin/env python3
"""Apply one complete mail or Teams refresh to an explicitly tracked case."""
import argparse
from datetime import datetime
import hashlib
import types
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile


TRACKED = "<!-- tracked-case -->"
POSITION = "<!-- position:start -->"
END_POSITION = "<!-- position:end -->"
EVENTS = "<!-- events -->"
CHECKPOINTS = {"mail": "Last complete mail check: ", "teams": "Last complete Teams check: "}
KEY = r"[a-z0-9]+(?:-[a-z0-9]+)*"
RECEIPT = re.compile(r"<!-- event:(" + KEY + r") source:([0-9a-f]{64}) -->")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def instant(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z", value):
        raise ValueError("use a UTC timestamp ending in Z")
    return datetime.fromisoformat(value[:-1] + "+00:00")


def line(value, name):
    if (not isinstance(value, str) or not value.strip() or len(value.splitlines()) != 1
            or any(ord(c) < 32 for c in value) or "<!--" in value):
        raise ValueError("%s must be one nonempty line without control characters or HTML comments" % name)
    return value.strip()


def source_digest(stream, identity):
    if stream == "mail":
        # Preserve the existing receipts of mail-only pages.
        return sha(line(identity, "source").encode("utf-8"))
    if not isinstance(identity, dict) or set(identity) not in (
            {"chat_id", "message_id"}, {"chat_id", "message_id", "revision"}):
        raise ValueError("Teams source needs chat_id, message_id and optionally an edit revision")
    chat = line(identity["chat_id"], "chat_id")
    message = line(identity["message_id"], "message_id")
    source = "\0teams\0" + chat + "\0" + message
    if "revision" in identity:
        source += "\0" + line(identity["revision"], "revision")
    return sha(source.encode("utf-8"))


def render(page, update, stale):
    """Return the new page and the number of newly captured messages."""
    if not isinstance(update, dict) or set(update) - {"stream", "complete", "checked_through", "position", "events"}:
        raise ValueError("invalid refresh fields")
    stream = update.get("stream", "mail")
    if not isinstance(stream, str) or stream not in CHECKPOINTS:
        raise ValueError("stream must be mail or teams")
    checkpoint = CHECKPOINTS[stream]
    if update.get("complete") is not True:
        raise ValueError("incomplete scan: case and watermark retained")
    through = update.get("checked_through")
    when = instant(through)
    entries = update.get("events")
    if not isinstance(entries, list):
        raise ValueError("events must be a list, including for an empty refresh")
    position = line(update["position"], "position") if "position" in update else None
    lines = page.splitlines()
    for marker in (TRACKED, POSITION, END_POSITION, EVENTS):
        if lines.count(marker) != 1:
            raise ValueError("missing or ambiguous case marker: " + marker)
    start, stop, end = [lines.index(s) for s in (POSITION, END_POSITION, EVENTS)]
    if not start < stop < end or any(s.strip() for s in lines[end + 1:]):
        raise ValueError("invalid case marker order")
    checks = [i for i, s in enumerate(lines[:start]) if s.startswith(checkpoint)]
    if len(checks) != 1:
        raise ValueError("missing or ambiguous %s checkpoint before position" % stream)
    last = lines[checks[0]][len(checkpoint):]
    previous = None if last == "never" else instant(last)
    keys, sources = set(), set()
    for s in lines:
        if s.startswith("<!-- event:"):
            match = RECEIPT.fullmatch(s)
            if not match or match[1] in keys or match[2] in sources:
                raise ValueError("invalid or duplicate event receipt in case")
            keys.add(match[1])
            sources.add(match[2])
    additions = []
    for event in entries:
        if not isinstance(event, dict) or set(event) != {"key", "source", "text"}:
            raise ValueError("each event needs key, source and text")
        key = line(event["key"], "key")
        if not re.fullmatch(KEY, key):
            raise ValueError("event key must be lowercase words joined with hyphens")
        source = source_digest(stream, event["source"])
        text = line(event["text"], "text")
        if source in sources:
            continue
        if key in keys:
            raise ValueError("different source already uses event key %s: reconcile and retry" % key)
        keys.add(key)
        sources.add(source)
        additions.extend(["- " + text, "<!-- event:%s source:%s -->" % (key, source)])
    if not additions and previous and when <= previous:
        return page, 0
    if stale:
        raise ValueError("case changed since read: reopen it and reconcile the update")
    if previous and when < previous:
        raise ValueError("refresh cannot move the last complete check backward")
    lines[checks[0]] = checkpoint + through
    lines[end:end] = additions
    if additions and position:
        lines[start + 1:stop] = [position]
    newline = "\r\n" if "\r\n" in page else "\n"
    return newline.join(lines) + (newline if page.endswith("\n") else ""), len(additions) // 2


def case_root(resolver, case):
    if resolver._is_unc(str(case)) or not case.is_absolute() or ".." in case.parts:
        raise ValueError("case must be an absolute local path")
    parts = case.parts[-5:]
    if len(case.parents) < 5 or parts[:3] != ("user", "knowledge", "cases") or parts[-1] != "Case.md":
        raise ValueError("case must be a registered store's user/knowledge/cases/<case>/Case.md")
    root = case.parents[4]
    # Expand a Windows short name without resolving away a link in the case path.
    if Path(resolver._verbatim(root)) not in resolver.store_roots().values():
        raise ValueError("case is outside registered stores")
    if resolver._check_root(root):
        raise ValueError("configured store is unavailable")
    if resolver._stat_is_link(root.lstat()):
        raise ValueError("redirected store root")
    return root


def check_case_path(resolver, case, root):
    current = root
    for part in case.relative_to(root).parts:
        current = current / part
        if resolver._stat_is_link(current.lstat()):
            raise ValueError("redirected case path")
    if not case.is_file():
        raise ValueError("expected an existing case file")


def protect_windows_temp(case, tmp):
    """Protect the empty sibling before writing any case text into it."""
    import ctypes
    from ctypes import wintypes

    security = ctypes.WinDLL("advapi32", use_last_error=True)
    get = security.GetFileSecurityW
    get.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p,
                    wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
    set_acl = security.SetFileSecurityW
    set_acl.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p)
    size = wintypes.DWORD()
    dacl = 0x04  # DACL_SECURITY_INFORMATION
    get(str(case), dacl, None, 0, ctypes.byref(size))
    if ctypes.get_last_error() != 122:  # ERROR_INSUFFICIENT_BUFFER
        raise ctypes.WinError(ctypes.get_last_error())
    descriptor = ctypes.create_string_buffer(size.value)
    if not get(str(case), dacl, descriptor, size.value, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    # Never grant extra inherited access to the staged private contents.
    if not set_acl(str(tmp), dacl | 0x80000000, descriptor):  # PROTECTED_DACL_SECURITY_INFORMATION
        raise ctypes.WinError(ctypes.get_last_error())


def copy_posix_security(case, tmp):
    """Apply exact ownership, mode and xattrs (including POSIX ACLs), or refuse the update."""
    if not hasattr(os, "listxattr"):
        raise ValueError("cannot preserve extended permissions on this platform")
    original, staged = case.stat(), os.stat(tmp)
    if (original.st_uid, original.st_gid) != (staged.st_uid, staged.st_gid):
        os.chown(tmp, original.st_uid, original.st_gid)
    wanted = {name: os.getxattr(case, name) for name in os.listxattr(case)}
    staged_attrs = {name: os.getxattr(tmp, name) for name in os.listxattr(tmp)}
    for name in staged_attrs.keys() - wanted.keys():
        os.removexattr(tmp, name)
    for name, value in wanted.items():
        if staged_attrs.get(name) != value:
            os.setxattr(tmp, name, value)
    mode = stat.S_IMODE(original.st_mode)
    if stat.S_IMODE(os.stat(tmp).st_mode) != mode:
        os.chmod(tmp, mode)
    staged = os.stat(tmp)
    if (staged.st_uid, staged.st_gid, stat.S_IMODE(staged.st_mode)) != (original.st_uid, original.st_gid, mode):
        raise ValueError("cannot preserve case ownership or mode")
    if {name: os.getxattr(tmp, name) for name in os.listxattr(tmp)} != wanted:
        raise ValueError("cannot preserve case extended permissions")


def replace_case(case, tmp):
    if os.name != "nt":
        os.replace(tmp, case)
        return
    import ctypes
    from ctypes import wintypes

    replace = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
    replace.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR,
                        wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p)
    # No IGNORE_MERGE_ERRORS / IGNORE_ACL_ERRORS fallback.
    if not replace(str(case), str(tmp), None, 0, None, None):
        raise ctypes.WinError(ctypes.get_last_error())


def refresh(resolver, case, expected, update):
    if not re.fullmatch(r"[A-Fa-f0-9]{64}", expected):
        raise ValueError("expected must be the SHA-256 of the case file bytes")
    root = case_root(resolver, case)
    with resolver._creation_lock(root):
        check_case_path(resolver, case, root)
        original = case.read_bytes()
        page = original.decode("utf-8")
        result, count = render(page, update, sha(original) != expected.lower())
        if result != page:
            fd, tmp = tempfile.mkstemp(dir=case.parent, prefix=".case-", suffix=".tmp")
            try:
                with os.fdopen(fd, "wb") as f:
                    if os.name == "nt":
                        protect_windows_temp(case, tmp)
                    else:
                        copy_posix_security(case, tmp)
                    f.write(result.encode("utf-8"))
                    f.flush()
                    if os.name != "nt":
                        # A POSIX write can clear set-ID bits and file capabilities.
                        copy_posix_security(case, tmp)
                    os.fsync(f.fileno())
                if case.read_bytes() != original:
                    raise ValueError("case changed during refresh: reopen and retry")
                replace_case(case, tmp)
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
        return count


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''Example update:
  {"complete":true,"checked_through":"2026-01-02T16:00:00Z","position":"Review pending.",
   "events":[{"key":"2026-01-02-review-requested","source":"stable mail message ID",
              "text":"2026-01-02, sender to recipient: Requested review. [Message](source URL)"}]}
Group material changes from one message in one event. Use the same stable source identity
on retries (prefer an Internet Message-ID when available; otherwise follow the case's
documented identity rule). Use a dated, distinguishing event key for each message.
If a different source reuses a key, reconcile before retrying. Quote only the relevant
words. Position is optional and updates
only with new evidence. Send an empty events list for a complete scan with no changes.
Use the search start time as checked_through and include a short overlap on the next scan.
For Teams, set "stream":"teams" and use {"chat_id":"...","message_id":"..."} as each
original event's source. For a later material edit to the same message, add "revision"
to its source, give the correction its own event key and describe what changed. Use the
provider's stable edit version or a case-documented digest of the complete source text.
Reuse the same revision on retries. Skip cosmetic edits and reactions. A scan timestamp
or a paraphrase cannot identify an edit. An omitted stream means mail. Each update advances only the selected
stream. Apply completed streams separately using a freshly read case digest each time.
Keep all other sources' current findings in any replacement position.

Case page template (each marker on its own line):
  # Case title
  <!-- tracked-case -->
  Last complete mail check: never
  <!-- position:start -->
  Current position and outstanding asks.
  <!-- position:end -->
  ## Refresh
  Search scope, case aliases, stable source identity and overlap for this case.
  ## Chronology
  <!-- events -->
Omit the example indentation. To enable Teams, add "Last complete Teams check: never"
above the position marker and describe the approved chat scope under Refresh.
Keep the events marker at the end.''')
    cli.add_argument("--case", type=Path, required=True)
    cli.add_argument("--expected", required=True, help="SHA-256 of the case bytes originally read")
    cli.add_argument("--update", type=Path, required=True, help="UTF-8 JSON refresh")
    args = cli.parse_args()
    _path = str(Path(__file__).with_name("store-resolver.py"))
    with open(_path, "rb") as _fh:
        _src = _fh.read()
    resolver = types.ModuleType("resolver")
    resolver.__file__ = _path
    # Compiled from source: the import loader would run a matching __pycache__/*.pyc.
    exec(compile(_src, _path, "exec", dont_inherit=True), resolver.__dict__)
    try:
        update = json.loads(args.update.read_text(encoding="utf-8-sig"))
        print("Added %d material message(s)." % refresh(resolver, args.case, args.expected, update))
    except (OSError, UnicodeError, ValueError, RuntimeError) as exc:
        print("Case refresh refused: %s" % exc, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
