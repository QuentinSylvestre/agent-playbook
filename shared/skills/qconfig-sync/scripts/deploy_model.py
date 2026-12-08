#!/usr/bin/env python3
"""deploy_model.py -- the agent-playbook deploy model, in one place.

Setup (setup/setup.py) writes from it and verify-deployment.py checks a deployed tree against it;
verify-mass.py reads the manifest through it. It owns:

  - inventory.tsv parsing (read_manifest) and destination expansion (expand_dest, kiro_ide_user_dir)
  - template rendering (render_template_bytes)
  - the no-follow file walk of a deployed folder (files_no_follow)
  - the deploy-lock grammar (LOCK_HEADER, is_lock_row, read_lock_lines, parse_lock, lock_bytes)

Stdlib only, Python 3.8+. Callers run under `-I`, which keeps this folder off sys.path, so they load
this file by path (importlib), never by `import deploy_model`.

Byte contract (render; the retired setup.ps1's, kept on every platform):
  - a source is read as [IO.File]::ReadAllText reads it: a BOM is detected and dropped, the rest is
    decoded as UTF-8 (invalid bytes become U+FFFD);
  - trailing CR and LF characters are stripped, interior line endings are kept;
  - render = body with {{USER_HOME}} and {{PLAYBOOK_ROOT}} replaced by forward-slash roots, + "\\n";
    written as UTF-8 without a BOM.

The Kiro overlay merge was removed 2026-12: every skill deploys as a link. The lock kinds
copy-dir-recursive and merge-file stay valid in a deploy lock, so that setup can still retire the
generated copies an older run wrote.

The golden files under fixtures/deploy-model/ were produced by the retired setup twins, never by this
module; `--selftest` checks the module against them. Changing this module's bytes and a golden file in
the same commit needs a `Golden-reviewed:` line in the commit message (`--check-golden-history`).

Usage:
  python -I deploy_model.py --selftest
  python -I deploy_model.py --check-golden-history [--repo <path>] [--since <rev>]
"""

from contextlib import contextmanager
import hashlib
import os
import re
import stat
import sys

# --- manifest -----------------------------------------------------------------

KIND_SYMLINK_FILE = "symlink-file"
KIND_SYMLINK_DIR = "symlink-dir"
KIND_COPY_FILE = "copy-file"
KIND_COPY_DIR_RECURSIVE = "copy-dir-recursive"
KIND_MERGE_FILE = "merge-file"
KIND_TEMPLATE_FILE = "template-file"
KIND_SEED_FILE = "seed-file"
VALID_KINDS = (KIND_SYMLINK_FILE, KIND_SYMLINK_DIR, KIND_COPY_FILE, KIND_COPY_DIR_RECURSIVE,
               KIND_TEMPLATE_FILE, KIND_SEED_FILE)   # merge-file: a legacy lock kind only
KIRO_IDE_TOKEN = "<KIRO_IDE_USER>"


class ManifestError(Exception):
    """inventory.tsv is missing or malformed; the message is the line setup and the verifier print."""


class Entry(tuple):
    """One manifest row: (kind, dest, source, mode)."""
    __slots__ = ()

    def __new__(cls, kind, dest, source, mode):
        return tuple.__new__(cls, (kind, dest, source, mode))

    kind = property(lambda self: self[0])
    dest = property(lambda self: self[1])
    source = property(lambda self: self[2])
    mode = property(lambda self: self[3])


_COMMENT_RE = re.compile(r"^\s*#")
_BLANK_RE = re.compile(r"^\s*$")


MEMORY_LINKS = {
    "playbook-user-memory.md": ("memory/MEMORY.md", "shared/skills/qdream/compact-user-memory.md"),
    "playbook-higher-order.md": ("memory/HIGHER_ORDER.md", "shared/skills/qdream/compact-higher-order.md"),
}
MEMORY_DIRS = {"claude": ".claude/rules", "kiro": ".kiro/steering"}


def memory_mode_path(home, provider):
    return os.path.join(home, ".agent-playbook", "compact-memory-" + provider)


def compact_memory_selected(home, provider, check_content=True):
    marker = memory_mode_path(home, provider)
    try:
        info = os.lstat(marker)
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ManifestError("ERROR: unexpected memory delivery marker: " + marker)
    if check_content:
        with open(marker, "rb") as fh:
            if fh.read(9) != b"compact\n":
                raise ManifestError("ERROR: invalid memory delivery marker: " + marker)
    return True


@contextmanager
def memory_provider_lock(home, provider):
    lock = memory_mode_path(home, provider) + ".lock"
    try:
        info = os.lstat(lock)
    except FileNotFoundError:
        pass
    else:
        if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ManifestError("ERROR: unexpected memory delivery lock: " + lock)
    flags = os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(lock, flags, 0o600), "wb") as stream:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX)
        yield  # Closing the handle releases the lock, including after a process exit.


def compact_source(entry):
    folder = MEMORY_DIRS.get(entry.mode)
    name = entry.dest.rsplit("/", 1)[-1]
    sources = MEMORY_LINKS.get(name)
    if (folder and sources and entry.kind == KIND_SYMLINK_FILE
            and entry.dest == "~/" + folder + "/" + name and entry.source == sources[0]):
        return sources[1]
    return None


def read_manifest(path, home=None):
    """-> [Entry]; ManifestError for a missing file, a row without 4 columns or an unknown kind.
    Lines split on CRLF, LF or CR; a last line without a newline counts; a UTF-8 BOM is dropped."""
    if not os.path.isfile(path):
        raise ManifestError("ERROR: manifest not found: %s" % path)
    with open(path, "rb") as fh:
        entries = parse_manifest(decode_net(fh.read()))
    if home is None:
        return entries
    selected = {p for p in MEMORY_DIRS if compact_memory_selected(home, p)}
    for index, entry in enumerate(entries):
        source = compact_source(entry) if entry.mode in selected else None
        if source:
            entries[index] = Entry(entry.kind, entry.dest, source, entry.mode)
    return entries


def parse_manifest(text):
    """read_manifest's rules on the decoded text of an inventory.tsv."""
    lines = re.split(r"\r\n|\n|\r", text)
    if lines and lines[-1] == "":
        lines.pop()
    entries = []
    for num, line in enumerate(lines, 1):
        if _COMMENT_RE.match(line) or _BLANK_RE.match(line):
            continue
        cols = line.split("\t")
        if len(cols) != 4:
            raise ManifestError("ERROR: manifest line %d has %d columns (expected 4): %s" % (num, len(cols), line))
        if cols[0] not in VALID_KINDS:
            raise ManifestError("ERROR: manifest line %d has unknown kind '%s': %s" % (num, cols[0], line))
        entries.append(Entry(*cols))
    return entries


def native_join(base, rel, windows):
    """base + rel with the platform's separator (Windows: Join-Path's form, every / turned to \\)."""
    if windows:
        base, rel = base.replace("/", "\\"), rel.replace("/", "\\")
        if not base:
            return rel
        return base.rstrip("\\") + "\\" + rel.lstrip("\\")
    return base.rstrip("/") + "/" + rel.lstrip("/")


def kiro_ide_user_dir(environ, home, windows):
    """The Kiro IDE per-user config folder: %APPDATA%\\Kiro\\User on Windows,
    ${XDG_CONFIG_HOME:-~/.config}/Kiro/User elsewhere."""
    if windows:
        appdata = environ.get("APPDATA") or ""
        return native_join(appdata, "Kiro/User", True)
    base = environ.get("XDG_CONFIG_HOME") or (home.rstrip("/") + "/.config")
    return base.rstrip("/") + "/Kiro/User"


def expand_dest(dest, home, kiro_ide, windows):
    """A manifest destination as a path: ~ is home, <KIRO_IDE_USER> the Kiro IDE folder."""
    if dest.startswith(KIRO_IDE_TOKEN + "/") or (windows and dest.startswith(KIRO_IDE_TOKEN + "\\")):
        return native_join(kiro_ide, dest[len(KIRO_IDE_TOKEN) + 1:], windows)
    if dest.startswith("~/") or (windows and dest.startswith("~\\")):
        return native_join(home, dest[2:], windows)
    return dest


# --- text and render ------------------------------------------------------------

def decode_net(data):
    """Bytes decoded as [IO.File]::ReadAllText does: BOM detected and dropped, else UTF-8."""
    if data[:3] == b"\xef\xbb\xbf":
        return data[3:].decode("utf-8", "replace")
    if data[:4] == b"\xff\xfe\x00\x00":
        return data[4:].decode("utf-32-le", "replace")
    if data[:2] == b"\xff\xfe":
        return data[2:].decode("utf-16-le", "replace")
    if data[:2] == b"\xfe\xff":
        return data[2:].decode("utf-16-be", "replace")
    if data[:4] == b"\x00\x00\xfe\xff":
        return data[4:].decode("utf-32-be", "replace")
    return data.decode("utf-8", "replace")


def read_text(path):
    with open(path, "rb") as fh:
        return decode_net(fh.read())


def forward_root(path):
    """A root in the form templates take: forward slashes, no trailing one."""
    p = path.replace("\\", "/")
    return p.rstrip("/") if len(p) > 1 else p


def render_text(body, user_home, playbook_root):
    body = body.rstrip("\r\n")
    body = body.replace("{{USER_HOME}}", forward_root(user_home))
    body = body.replace("{{PLAYBOOK_ROOT}}", forward_root(playbook_root))
    return body + "\n"


def render_template_bytes(source, user_home, playbook_root):
    """The bytes setup writes for a template-file or seed-file row. playbook_root must be the long
    form (no 8.3 short names) on Windows."""
    return render_text(read_text(source), user_home, playbook_root).encode("utf-8")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# --- the no-follow file walk ----------------------------------------------------

COPY_SKIP_DIRS = ("__pycache__",)   # skipped in any letter case on Windows, as setup.ps1 -ne does
COPY_SKIP_DIR_EXACT = "fixtures"   # selftest data, read only from the repo (case-sensitive)


def _scandir_sorted(path):
    with os.scandir(path) as it:
        return list(it)


def _entry_is_reparse(e):
    if e.is_symlink():
        return True
    try:
        attrs = getattr(e.stat(follow_symlinks=False), "st_file_attributes", 0)
    except OSError:
        return False
    return bool(attrs & 0x400)


def files_no_follow(root, windows, listdir=None):
    """The regular files under root, recursively, never entering a link, a __pycache__ folder or a
    fixtures folder. Paths are built from root as given (an 8.3 short name stays short). listdir(path)
    -> scandir entries lists a folder (default os.scandir); its OSError propagates."""
    out = []
    stack = [root]
    while stack:
        d = stack.pop()
        for e in (listdir or _scandir_sorted)(d):
            if _entry_is_reparse(e):
                continue
            full = native_join(d, e.name, windows) if windows else d.rstrip("/") + "/" + e.name
            if e.is_dir(follow_symlinks=False):
                low = e.name.lower() if windows else e.name
                if low not in COPY_SKIP_DIRS and e.name != COPY_SKIP_DIR_EXACT:
                    stack.append(full)
            else:
                out.append(full)
    return out


SKILL_CACHE_NAMES = (".trash", "synced")   # the Claude Code app's skill-sync cache, never a skill


def is_skill_cache(name):
    low = name.lower()
    return low in SKILL_CACHE_NAMES or low.startswith(".bucket-")


# --- deploy lock ------------------------------------------------------------------

LOCK_HEADER = "# agent-playbook deploy lock v1 (written by setup; kind<TAB>path<TAB>sha256)"
LOCK_FILE_KINDS = (KIND_COPY_DIR_RECURSIVE, KIND_MERGE_FILE, KIND_COPY_FILE, KIND_TEMPLATE_FILE)
LOCK_SETTING_KEY = "kiro-cli/chat.defaultAgent"
LOCK_GEMINI_KEY = "gemini/context.fileName"
_SHA_RE = re.compile(r"^[0-9a-f]{64}\Z")


def is_lock_row(c):
    """One row of the lock format: kind, ~/ path (no .., \\ or :) and sha256 (backup of a folder: -);
    setting rows name one of the two setting keys and a non-empty value."""
    if len(c) != 3:
        return False
    kind, key, val = c
    if kind == "setting":
        return key in (LOCK_SETTING_KEY, LOCK_GEMINI_KEY) and val != ""
    if kind not in LOCK_FILE_KINDS + ("backup",):
        return False
    if not key.startswith("~/") or "/../" in "/" + key + "/" or "\\" in key or ":" in key:
        return False
    if kind == "backup" and val == "-":
        return True
    return bool(_SHA_RE.match(val))


def read_lock_lines(path):
    """A lock-format file's lines (UTF-8, LF), without the empty last one. UnicodeDecodeError on
    bytes that are not UTF-8 (the caller treats it as an unreadable lock)."""
    with open(path, "rb") as fh:
        text = fh.read().decode("utf-8")
    if not text:
        return []
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    return lines


def parse_lock(lines):
    """-> [[kind, key, value]] or None when the header or any row is not the lock format."""
    if not lines or lines[0] != LOCK_HEADER:
        return None
    rows = []
    for line in lines[1:]:
        c = line.split("\t")
        if not is_lock_row(c):
            return None
        rows.append(c)
    return rows


def read_lock_rows(path):
    """The rows of a lock file, or None when it is missing, unreadable or not the lock format."""
    try:
        return parse_lock(read_lock_lines(path))
    except (OSError, UnicodeDecodeError):
        return None


def lock_class(kind):
    return kind if kind in ("backup", "setting") else "file"


def lock_bytes(lines):
    """The lock file's bytes for these rows ("kind\\tkey\\tvalue" strings): one row per path and kind
    class, the first one winning; sorted by code point (= UTF-8 byte order); LF; no BOM."""
    seen = set()
    rows = []
    for line in lines:
        if not line:
            continue
        c = line.split("\t")
        k = (lock_class(c[0]), c[1])
        if k in seen:
            continue
        seen.add(k)
        rows.append(line)
    rows.sort()
    return rows, (LOCK_HEADER + "\n" + "".join(r + "\n" for r in rows)).encode("utf-8")


# --- selftest -----------------------------------------------------------------------

HERE = os.path.dirname(os.path.abspath(__file__))
GOLDEN_DIR = os.path.join(HERE, "fixtures", "deploy-model")
GOLDEN_HOME = "C:\\Users\\example"     # a leak-scan placeholder name
GOLDEN_ROOT = "C:\\Users\\example\\agent-playbook"
GOLDEN_MARKER = "Golden-reviewed:"


def _golden_cases():
    """[(name, kind, inputs, expected_path)] from fixtures/deploy-model/cases.tsv."""
    cases = []
    with open(os.path.join(GOLDEN_DIR, "cases.tsv"), "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            c = line.split("\t")
            cases.append((c[0], c[1], [os.path.join(GOLDEN_DIR, p) for p in c[2].split(",")],
                          os.path.join(GOLDEN_DIR, c[3])))
    return cases


def _golden_real_pairs():
    """[(label, kind, input paths (repo-relative), input sha256s, expected sha256)] from real.tsv."""
    rows = []
    with open(os.path.join(GOLDEN_DIR, "real.tsv"), "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            c = line.split("\t")
            rows.append((c[0], c[1], c[2].split(","), c[3].split(","), c[4]))
    return rows


def _compute(kind, inputs, root=None):
    if kind == "render":
        return render_template_bytes(inputs[0], GOLDEN_HOME, GOLDEN_ROOT)
    raise ValueError(kind)


def golden_failures(repo):
    """-> (failures, real_checked, real_total): every golden case and every real pair whose inputs
    are still the ones the goldens were made from must reproduce the twins' bytes."""
    fails = []
    for name, kind, inputs, expected in _golden_cases():
        with open(expected, "rb") as fh:
            want = fh.read()
        got = _compute(kind, inputs)
        if got != want:
            fails.append("golden %s: module bytes differ from the twins' (%d vs %d bytes)" % (name, len(got), len(want)))
    checked = 0
    real = _golden_real_pairs()
    for label, kind, rels, in_shas, out_sha in real:
        paths = [os.path.join(repo, r) for r in rels]
        if not all(os.path.isfile(p) for p in paths) or [sha256_file(p) for p in paths] != in_shas:
            continue
        checked += 1
        got = sha256_bytes(_compute(kind, paths))
        if got != out_sha:
            fails.append("real pair %s: module bytes differ from the twins'" % label)
    return fails, checked, len(real)


def _selftest_lock(check):
    sha = "a" * 64
    rows = ["copy-file\t~/.kiro/a\t" + sha, "backup\t~/.kiro/a\t-", "copy-file\t~/.kiro/a\t" + "b" * 64,
            "setting\t" + LOCK_SETTING_KEY + "\t-", "merge-file\t~/.kiro/A\t" + sha]
    kept, data = lock_bytes(rows)
    check(kept == sorted([rows[0], rows[1], rows[3], rows[4]]), "lock: one row per path and class, first wins")
    check(data.startswith((LOCK_HEADER + "\n").encode()) and data.endswith(b"\n") and b"\r" not in data,
          "lock: header, LF, trailing newline")
    check(parse_lock(data.decode().split("\n")[:-1]) == [r.split("\t") for r in kept], "lock: round trip")
    for bad in (["copy-file", "~/../x", sha], ["copy-file", "~/a\\b", sha], ["copy-file", "/abs", sha],
                ["copy-file", "~/a", "XYZ"], ["setting", "other", "v"], ["setting", LOCK_GEMINI_KEY, ""],
                ["symlink-file", "~/a", sha], ["copy-file", "~/a:b", sha]):
        check(not is_lock_row(bad), "lock: rejects %r" % (bad,))
    check(is_lock_row(["backup", "~/a", "-"]) and not is_lock_row(["copy-file", "~/a", "-"]),
          "lock: - only for a backup")
    check(parse_lock(["# other header"]) is None and parse_lock([]) is None, "lock: wrong header -> None")
    srt, _ = lock_bytes(["copy-file\t~/\u00e9\t" + sha, "copy-file\t~/z\t" + sha, "copy-file\t~/Z\t" + sha])
    check([r.split("\t")[1] for r in srt] == ["~/Z", "~/z", "~/\u00e9"], "lock: sorted by code point")


def _selftest_manifest(check, tmp):
    p = os.path.join(tmp, "inv.tsv")
    with open(p, "wb") as fh:
        fh.write(b"\xef\xbb\xbf# c\r\n\r\ncopy-file\t~/a\tsrc/a\tclaude\r\n  # indented\nseed-file\t~/b\tsrc/b\tkiro")
    e = read_manifest(p)
    check(e == [("copy-file", "~/a", "src/a", "claude"), ("seed-file", "~/b", "src/b", "kiro")]
          and e[0].dest == "~/a", "manifest: BOM, CRLF, comments, last line without newline")
    for body, frag in ((b"copy-file\t~/a\tsrc\n", "has 3 columns"), (b"weird\t~/a\ts\tclaude\n", "unknown kind 'weird'")):
        with open(p, "wb") as fh:
            fh.write(body)
        try:
            read_manifest(p)
            check(False, "manifest: %s raises" % frag)
        except ManifestError as exc:
            check(frag in str(exc) and str(exc).startswith("ERROR: manifest line 1 "), "manifest: %s" % frag)
    try:
        read_manifest(os.path.join(tmp, "absent.tsv"))
        check(False, "manifest: missing raises")
    except ManifestError as exc:
        check("manifest not found" in str(exc), "manifest: missing file")
    check(expand_dest("~/.kiro/x", "C:\\H", "C:\\A\\Kiro\\User", True) == "C:\\H\\.kiro\\x", "expand ~ (Windows)")
    check(expand_dest("<KIRO_IDE_USER>/mcp.json", "C:\\H", "C:\\A\\Kiro\\User", True) == "C:\\A\\Kiro\\User\\mcp.json",
          "expand <KIRO_IDE_USER> (Windows)")
    check(expand_dest("~/.kiro/x", "/h", "/h/.config/Kiro/User", False) == "/h/.kiro/x", "expand ~ (POSIX)")
    check(kiro_ide_user_dir({}, "/h", False) == "/h/.config/Kiro/User"
          and kiro_ide_user_dir({"XDG_CONFIG_HOME": "/x/"}, "/h", False) == "/x/Kiro/User"
          and kiro_ide_user_dir({"APPDATA": "C:\\A"}, "C:\\H", True) == "C:\\A\\Kiro\\User", "Kiro IDE folder")


def _selftest_walk(check, tmp):
    win = os.name == "nt"
    src = os.path.join(tmp, "shared", "beta")
    for d in (os.path.join(src, "scripts", "__pycache__"), os.path.join(src, "fixtures")):
        os.makedirs(d)
    for rel, data in (("SKILL.md", b"# Beta\n"), ("scripts/x.py", b"x\n"), ("scripts/__pycache__/x.pyc", b"c"),
                      ("fixtures/f.txt", b"f")):
        with open(os.path.join(src, *rel.split("/")), "wb") as fh:
            fh.write(data)
    got = sorted(f[len(src) + 1:].replace("\\", "/") for f in files_no_follow(src, win))
    check(got == ["SKILL.md", "scripts/x.py"], "walk: __pycache__ and fixtures skipped")
    check(KIND_MERGE_FILE not in VALID_KINDS and KIND_MERGE_FILE in LOCK_FILE_KINDS,
          "merge-file: no manifest kind, still a lock kind")


def _mutation_check(check, repo):
    """The golden check must fail on a broken render."""
    global render_text
    real_render = render_text
    try:
        render_text = lambda b, h, r: real_render(b, h, r).replace(forward_root(r), r)
        check(any(f.startswith("golden render") for f in golden_failures(repo)[0]),
              "mutation: a render with backslash roots fails the golden check")
    finally:
        render_text = real_render


def selftest():
    import tempfile
    import shutil
    results = []

    def check(cond, label):
        results.append((bool(cond), label))

    repo = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
    tmp = tempfile.mkdtemp(prefix="deploy-model-")
    try:
        _selftest_lock(check)
        _selftest_manifest(check, tmp)
        _selftest_walk(check, tmp)
        check(render_text("{{USER_HOME}}|{{PLAYBOOK_ROOT}}\n\n", "C:\\U\\x\\", "/r") == "C:/U/x|/r\n", "render: tokens")
        fails, checked, total = golden_failures(repo)
        check(not fails, "golden: module reproduces the twins' bytes%s" % ("" if not fails else ": " + "; ".join(fails)))
        check(len(_golden_cases()) >= 3, "golden: edge cases present")
        _mutation_check(check, repo)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [l for ok, l in results if not ok]
    for ok, label in results:
        print("%s: %s" % ("PASS" if ok else "FAIL", label))
    print("real template sources still at their golden inputs: %d of %d (pinned when the setup twins retired; a pair"
          " whose inputs changed since is covered by the synthetic cases only)" % (checked, total))
    print("deploy_model selftest: %d checks, %d failed" % (len(results), len(bad)))
    return 1 if bad else 0


# --- golden history guard -------------------------------------------------------------

def check_golden_history(repo, since):
    """Every commit (since `since`, or all) that changes both this module and a golden file names
    the review in a `Golden-reviewed:` line. -> exit code."""
    import subprocess
    rel_mod = "shared/skills/qconfig-sync/scripts/deploy_model.py"
    rel_gold = "shared/skills/qconfig-sync/scripts/fixtures/deploy-model/"
    try:
        shallow = subprocess.run(["git", "-C", repo, "rev-parse", "--is-shallow-repository"], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL).stdout.decode("utf-8", "replace").strip() == "true"
    except OSError:
        shallow = False
    if shallow:
        # the oldest commit of a shallow clone lists every file as changed, so its verdict would be noise
        print("SKIP: deploy_model golden history: a shallow clone (CI's checkout) has no history to check")
        return 0
    acknowledged = set()
    ack = os.path.join(repo, rel_gold, "acknowledged.tsv")
    if os.path.isfile(ack):
        with open(ack, "r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip() and not line.startswith("#"):
                    acknowledged.add(line.split("\t")[0].strip())
    rng = ["%s..HEAD" % since] if since else ["HEAD"]
    try:
        out = subprocess.run(["git", "-C", repo, "log", "--format=%x00%H%x00%B%x00", "--name-only"] + rng
                             + ["--", rel_mod, rel_gold], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             check=True).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.CalledProcessError) as exc:
        print("deploy_model: could not read git history (%s)" % exc, file=sys.stderr)
        return 2
    # one commit: \0 sha \0 body \0 \n names; split -> ["", sha, body, names, sha, body, names, ...]
    parts = out.split("\x00")
    bad = []
    for i in range(1, len(parts) - 1, 3):
        sha, body = parts[i], parts[i + 1]
        names = parts[i + 2] if i + 2 < len(parts) else ""
        files = [n for n in names.split("\n") if n]
        if (rel_mod in files and any(f.startswith(rel_gold) for f in files) and GOLDEN_MARKER not in body
                and not any(sha.startswith(a) for a in acknowledged if len(a) >= 7)):
            bad.append(sha[:12])
    for sha in bad:
        print("FAIL: commit %s changes deploy_model.py and a golden file without a '%s' line (after reviewing it,"
              " add '<sha><TAB><why>' to fixtures/deploy-model/acknowledged.tsv)" % (sha, GOLDEN_MARKER))
    print("deploy_model golden history: %d commit(s) without a review marker" % len(bad))
    return 1 if bad else 0


def main(argv):
    if argv[:1] == ["--selftest"]:
        return selftest()
    if argv[:1] == ["--check-golden-history"]:
        repo = os.path.normpath(os.path.join(HERE, "..", "..", "..", ".."))
        since = None
        rest = argv[1:]
        while rest:
            if rest[0] == "--repo" and len(rest) > 1:
                repo, rest = rest[1], rest[2:]
            elif rest[0] == "--since" and len(rest) > 1:
                since, rest = rest[1], rest[2:]
            else:
                print("usage: deploy_model.py --check-golden-history [--repo PATH] [--since REV]", file=sys.stderr)
                return 2
        return check_golden_history(repo, since)
    print(__doc__.strip().split("\n\n")[-1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
