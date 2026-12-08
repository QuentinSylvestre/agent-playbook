"""Print the session-start view of the two global Markdown memory tiers."""

import argparse
import hashlib
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path


TIERS = {
    "user": ("MEMORY.md", "# User memory"),
    "higher-order": ("HIGHER_ORDER.md", "# Higher-order memory (advisory)"),
}
ENTRY_SECTIONS = {"## Feedback", "## Decision", "## Pattern"}
OMITTED = {"Why", "Source", "Usage", "Support-set"}
FIELD = re.compile(r"^\*\*([^*]+)\*\*:")
INLINE_FIELD = re.compile(r"\s*\|\s*(?=\*\*[^*]+\*\*:)")
DECLINED_ROW = re.compile(r'^- ".+" — declined \d{4}-\d{2}-\d{2}(?: \(.+\))?$')
DECLINED_NOTE = "Consult the full memory file's Declined records before proposing an entry."

# Exactly the introductory prose of templates/memory/HIGHER_ORDER.md from
# the evaluated projection. An edited introduction must reach the reader.
HIGHER_INTRO_SHA256 = "ff5e4a9b360ecb031002d47d1d5f15c51c91e8da9ecc4b7dcd22b678438d252f"


def project_entry(lines):
    """Remove evidence fields. Keep new fields, operative prose and continuations."""
    result = [lines[0]]
    has_action = False
    current = None
    for line in lines[1:]:
        match = FIELD.match(line)
        if match:
            current = match.group(1)
            has_action |= current == "How to apply"
            if current in OMITTED:
                for part in INLINE_FIELD.split(line)[1:]:
                    if FIELD.match(part).group(1) not in OMITTED:
                        result.append(part)
                continue
        if current is None and not line.strip():
            continue
        if current in OMITTED and not line.strip():
            continue
        result.append(line)
    return "\n".join(result).rstrip() if has_action else None


def compact_tier(text, tier):
    """Return compact Markdown or the original tier if its format is unfamiliar."""
    _, label = TIERS[tier]
    normalized = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if re.search(r"(?m)^ {0,3}(?:`{3,}|~{3,})", normalized):
        return text
    intro, *blocks = re.split(r"(?m)(?=^#{2,3} )", normalized)
    if not blocks:
        return text
    if intro.strip() and not (
        tier == "higher-order"
        and hashlib.sha256(intro.strip().encode("utf-8")).hexdigest() == HIGHER_INTRO_SHA256
    ):
        return text

    output = [label]
    section = None
    for block in blocks:
        lines = block.rstrip().splitlines()
        heading = lines[0]
        if heading.startswith("### "):
            if section not in ENTRY_SECTIONS:
                return text
            entry = project_entry(lines)
            if entry is None:
                return text
            output.append(entry)
        elif heading == "## Topics" and tier == "user":
            section = heading
            output.append(block.rstrip())
        elif heading == "## Declined" and tier == "user":
            section = heading
            for line in lines[1:]:
                if not line.strip() or DECLINED_ROW.fullmatch(line):
                    continue
                if line.startswith("<!-- Declination records:") and line.endswith("-->"):
                    continue
                return text
            output.extend((section, DECLINED_NOTE))
        elif heading in ENTRY_SECTIONS and not any(line.strip() for line in lines[1:]):
            section = heading
            output.append(section)
        else:
            return text
    return "\n\n".join(output) + "\n"


def read_tiers(directory, tiers):
    blocks = []
    for tier in tiers:
        filename = TIERS[tier][0]
        try:
            source = (directory / filename).read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            continue
        view = compact_tier(source, tier)
        if view:
            blocks.append(view)
    return "\n".join(blocks)


def check_cache_path(path, directory, private=False):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("refusing redirected cache path: %s" % path)
    expected_type = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected_type(info.st_mode):
        raise ValueError("unexpected cache path type: %s" % path)
    if os.name == "posix":
        forbidden = 0o077 if private else 0o022
        if info.st_uid != os.getuid() or info.st_mode & forbidden:
            raise ValueError("unsafe owner or permissions on cache path: %s" % path)


def windows_powershell(script, **environment):
    executable = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    process = subprocess.run(
        [str(executable), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
        env=dict(os.environ, **environment), capture_output=True,
    )
    if process.returncode:
        raise ValueError(process.stderr.decode(errors="replace").strip() or "Windows ACL check failed")


def check_windows_cache(home, target):
    # SID-based checks work independently of the system language. Parent directories
    # may be readable, but no other principal may replace a checked child.
    windows_powershell("""
        $ErrorActionPreference = 'Stop'
        $trusted = @([Security.Principal.WindowsIdentity]::GetCurrent().User.Value,
                     'S-1-5-18', 'S-1-5-32-544')
        $path = $env:COMPACT_CHECK_HOME
        $cache = '.agent-playbook-compact-memory'
        foreach ($part in @('', $cache, $env:COMPACT_CHECK_FILE)) {
            if ($part) { $path = [IO.Path]::Combine($path, $part) }
            if ($part -eq $cache -and ![IO.Directory]::Exists($path)) {
                # Supply a protected DACL at creation, including on Python 3.8.
                # CreateDirectory leaves the ACL of an existing directory alone.
                $private = [Security.AccessControl.DirectorySecurity]::new()
                $private.SetAccessRuleProtection($true, $false)
                foreach ($id in $trusted) {
                    $sid = [Security.Principal.SecurityIdentifier]::new($id)
                    $private.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
                        $sid, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow'))
                }
                [void][IO.Directory]::CreateDirectory($path, $private)
            }
            if ($part -eq $env:COMPACT_CHECK_FILE -and ![IO.File]::Exists($path)) { continue }
            $acl = if ($part -eq $env:COMPACT_CHECK_FILE) {
                [IO.File]::GetAccessControl($path)
            } else {
                [IO.Directory]::GetAccessControl($path)
            }
            $raw = [Security.AccessControl.RawSecurityDescriptor]::new($acl.GetSecurityDescriptorBinaryForm(), 0)
            if ($raw.Owner.Value -notin $trusted -or $null -eq $raw.DiscretionaryAcl) {
                throw "Untrusted owner or unrestricted access on $path"
            }
            foreach ($ace in $raw.DiscretionaryAcl) {
                # OWNER RIGHTS represents the owner already verified above.
                if ($ace.AceQualifier -eq 'AccessDenied' -or $ace.SecurityIdentifier.Value -in $trusted -or
                    $ace.SecurityIdentifier.Value -eq 'S-1-3-4') { continue }
                # The read, execute and synchronize bits may be granted on ancestors only.
                if ($part -in @($cache, $env:COMPACT_CHECK_FILE) -or ($ace.AccessMask -band (-bnot 0x1200a9))) {
                    throw "Untrusted access ($($ace.SecurityIdentifier.Value)) on $path"
                }
            }
        }
    """, COMPACT_CHECK_HOME=str(home), COMPACT_CHECK_FILE=target.name)


def materialize(text, home, tier=None):
    """Atomically publish into one private cache slot per tier selection."""
    if tier is not None and tier not in TIERS:
        raise ValueError("unknown cache tier")
    directory = home.absolute()
    check_cache_path(directory, directory=True)
    filename = (tier or "combined") + ".md"
    if os.name == "nt":
        directory /= ".agent-playbook-compact-memory"
        target = directory / filename
        check_windows_cache(home, target)
        check_cache_path(directory, directory=True, private=True)
    else:
        for component in (".agent-playbook", "cache", "compact-memory"):
            directory /= component
            directory.mkdir(mode=0o700, exist_ok=True)
            check_cache_path(directory, directory=True, private=component == "compact-memory")
        target = directory / filename
    data = text.encode("utf-8")
    try:
        check_cache_path(target, directory=False, private=True)
        with target.open("rb") as cached:
            if cached.read(len(data) + 1) == data:
                return target
    except FileNotFoundError:
        pass
    fd, temporary = tempfile.mkstemp(dir=str(directory))
    try:
        with os.fdopen(fd, "wb") as stream:
            if os.name == "nt":
                check_windows_cache(home, Path(temporary))
            stream.write(data)
        # Windows readers may briefly hold a handle without delete sharing.
        for attempt in range(8):
            try:
                os.replace(temporary, target)
                break
            except PermissionError as exc:
                if getattr(exc, "winerror", None) not in (5, 32) or attempt == 7:
                    raise
                time.sleep(0.01 * (attempt + 1))
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
    return target


def selftest():
    from concurrent.futures import ThreadPoolExecutor
    from unittest.mock import patch
    from types import SimpleNamespace

    source = (
        "## Feedback\n\n### Example\n\n**Why**: background\n"
        "**How to apply**: keep\nsecond line\n\nthird line\n"
        "**Source**: archive | **Verified**: today | **Stale-when**: upgraded\n"
        "**Exception**: special case\nwhen requested\n"
        "**New field**: keep\n**Usage**: 3\n"
    )
    expected = (
        "## Feedback\n\n### Example\n**How to apply**: keep\nsecond line\n\nthird line\n"
        "**Verified**: today\n**Stale-when**: upgraded\n"
        "**Exception**: special case\nwhen requested\n**New field**: keep\n"
    )
    for tier, (_, title) in TIERS.items():
        assert compact_tier(source, tier) == title + "\n\n" + expected
        for unusual in ("Preamble\n" + source, source + "## New section\n", "## Pattern\n### No action\n"):
            assert compact_tier(unusual, tier) == unusual
    topics = "## Topics\n\n| File | Trigger |\n| x | y |\n"
    assert compact_tier(topics, "user") == "# User memory\n\n" + topics
    declined = '## Declined\n\n- "old" — declined 2026-01-01\n'
    assert compact_tier(declined, "user").endswith(DECLINED_NOTE + "\n")
    assert compact_tier(declined + "new guidance", "user") == declined + "new guidance"
    assert "new guidance" in compact_tier(source + "new guidance", "user")
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder)
        if os.name == "nt":
            # A shared test runner may give its normal temporary directory extra
            # access rules. Protect only this newly created test fixture.
            windows_powershell("""
                $ErrorActionPreference = 'Stop'
                $path = $env:COMPACT_TEST_HOME
                $acl = [Security.AccessControl.DirectorySecurity]::new()
                $acl.SetAccessRuleProtection($true, $false)
                $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
                $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
                    $sid, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow'))
                [IO.Directory]::SetAccessControl($path, $acl)
            """, COMPACT_TEST_HOME=str(home))
        sources = home / "memory"
        sources.mkdir()
        assert read_tiers(sources, TIERS) == ""
        (sources / "MEMORY.md").write_text(source, encoding="utf-8")
        (sources / "HIGHER_ORDER.md").write_text("unknown format\n", encoding="utf-8")
        combined = "# User memory\n\n" + expected + "\nunknown format\n"
        assert read_tiers(sources, TIERS) == combined
        command = [sys.executable, "-I", __file__, "--memory-dir", str(sources)]
        assert subprocess.check_output(command) == combined.encode("utf-8")
        target = materialize("résumé\n", home)
        if os.name == "nt":
            assert target == home / ".agent-playbook-compact-memory" / "combined.md"
        with patch.object(os, "replace", side_effect=AssertionError("identical view rewritten")):
            assert materialize("résumé\n", home) == target
        assert list(target.parent.iterdir()) == [target]
        versions = ["a" * 90000, "b" * 110000]
        observed = {"résumé\n".encode("utf-8"), *(v.encode("utf-8") for v in versions)}
        with ThreadPoolExecutor(max_workers=2) as pool:
            writers = [pool.submit(materialize, version, home) for version in versions]
            while not all(writer.done() for writer in writers):
                try:
                    assert target.read_bytes() in observed
                except PermissionError:
                    # NTFS can transiently decline a new ordinary read handle
                    # while a rename completes. Successful reads must be whole.
                    if os.name != "nt":
                        raise
                time.sleep(0.001)
            assert all(writer.result() == target for writer in writers)
        assert target.read_text() in versions
        environment = dict(os.environ, HOME=str(home), USERPROFILE=str(home))
        raw_path = subprocess.check_output(command + ["--materialize"], env=environment)
        cli_path = Path(raw_path.decode("utf-8").strip())
        assert cli_path == target and cli_path.read_bytes() == combined.encode("utf-8")
        for tier in TIERS:
            tier_path = Path(subprocess.check_output(
                command + ["--materialize", "--tier", tier], env=environment
            ).decode("utf-8").strip())
            assert tier_path == target.with_name(tier + ".md")
            assert tier_path.read_bytes() == read_tiers(sources, [tier]).encode("utf-8")
        assert len(list(target.parent.iterdir())) == 3
        target.write_bytes(b"corrupt")
        assert materialize("fresh", home).read_bytes() == b"fresh"
        target.unlink()
        target.mkdir()
        try:
            materialize("private", home)
        except ValueError:
            pass
        else:
            raise AssertionError("cache accepted a directory as a file")
        target.rmdir()
        materialize("fresh", home)
        if os.name == "nt":
            windows_powershell("""
                $ErrorActionPreference = 'Stop'
                $acl = [IO.File]::GetAccessControl($env:COMPACT_TEST_FILE)
                $everyone = [Security.Principal.SecurityIdentifier]::new('S-1-1-0')
                $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($everyone,'Read','Allow'))
                [IO.File]::SetAccessControl($env:COMPACT_TEST_FILE, $acl)
            """, COMPACT_TEST_FILE=str(target))
            try:
                materialize("fresh", home)
            except ValueError as exc:
                assert "Untrusted access" in str(exc)
            else:
                raise AssertionError("cache accepted a publicly readable file")
        if os.name == "posix":
            assert target.stat().st_mode & 0o077 == 0
            assert target.parent.stat().st_mode & 0o077 == 0
            target.unlink()
            target.symlink_to(home / "missing")
            try:
                materialize("résumé\n", home)
            except ValueError:
                pass
            else:
                raise AssertionError("cache followed a dangling symlink")
        reparse = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        with patch.object(Path, "lstat", return_value=reparse):
            try:
                materialize("private", home)
            except ValueError:
                pass
            else:
                raise AssertionError("cache followed a reparse point")
    print("compact-memory selftest passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tier", choices=TIERS)
    parser.add_argument("--memory-dir", type=Path, default=Path(__file__).resolve().parents[4] / "memory")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--materialize", action="store_true", help="print the absolute path of a private cached view")
    args = parser.parse_args()
    if args.selftest:
        selftest()
        return
    tiers = [args.tier] if args.tier else TIERS
    try:
        text = read_tiers(args.memory_dir, tiers)
        if args.materialize:
            text = str(materialize(text, Path.home(), args.tier)) + "\n"
        sys.stdout.buffer.write(text.encode("utf-8"))
    except (OSError, ValueError) as exc:
        parser.exit(1, "compact-memory: %s\n" % exc)


if __name__ == "__main__":
    main()
