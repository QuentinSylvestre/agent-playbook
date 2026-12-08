"""Switch one installed provider's two managed memory links between full and compact delivery."""

import argparse
import importlib.util
import os
from pathlib import Path
import stat
import sys
import tempfile
import uuid


REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "deploy_model", REPO / "shared/skills/qconfig-sync/scripts/deploy_model.py")
dm = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(dm)


def canonical(path):
    # Compare the link's immediate absolute target. memory/ may itself link to the store.
    value = os.path.abspath(str(path))
    if value.startswith("\\\\?\\UNC\\"):
        value = "\\\\" + value[8:]
    elif value.startswith("\\\\?\\"):
        value = value[4:]
    return os.path.normcase(os.path.normpath(value))


def regular_path(path, directory=False):
    info = path.lstat()
    test = stat.S_ISDIR if directory else stat.S_ISREG
    if not test(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("refusing redirected or unexpected path: %s" % path)


def managed_target(link, sources):
    if not link.is_symlink():
        raise ValueError("expected an installed, managed symlink: %s" % link)
    target = canonical(link.parent / os.readlink(link))
    if target not in {canonical(source) for source in sources}:
        raise ValueError("refusing foreign link: %s" % link)
    return target


def replace_link(link, source):
    staged = link.with_name(".memory-delivery-" + uuid.uuid4().hex)
    os.symlink(str(source), str(staged))
    try:
        os.replace(staged, link)
    finally:
        if staged.is_symlink():
            staged.unlink()


def switch(repo, home, provider, mode, environ):
    directory = home / dm.MEMORY_DIRS[provider]
    keys = ("CLAUDE_CONFIG_DIR",) if provider == "claude" else ("KIRO_HOME", "KIRO_CLI_HOME", "KIRO_CONFIG_DIR")
    for key in keys:
        if environ.get(key) and canonical(environ[key]) != canonical(directory.parent):
            raise ValueError("%s selects a different provider home; verify its managed links first" % key)
    marker = Path(dm.memory_mode_path(str(home), provider))
    for folder in (home, marker.parent, directory.parent, directory):
        regular_path(folder, directory=True)

    with dm.memory_provider_lock(home, provider):
        selected = dm.compact_memory_selected(home, provider, check_content=mode != "full")
        entries = dm.read_manifest(repo / "inventory.tsv")
        links = []
        for name, pair in dm.MEMORY_LINKS.items():
            dest = "~/" + dm.MEMORY_DIRS[provider] + "/" + name
            rows = [row for row in entries if row.mode == provider and row.dest == dest]
            if len(rows) != 1 or dm.compact_source(rows[0]) != pair[1]:
                raise ValueError("unexpected inventory row for " + dest)
            sources = [repo / relative for relative in pair]
            desired = sources[1] if mode == "compact" else sources[0]
            if not desired.is_file():
                raise ValueError("missing memory delivery source: %s" % desired)
            link = directory / name
            previous = managed_target(link, sources)
            if previous != canonical(desired):
                links.append((link, Path(previous), desired))

        changed = []
        try:
            for link, previous, desired in links:
                managed_target(link, [previous])
                replace_link(link, desired)
                changed.append((link, previous, desired))
            if mode == "compact" and not selected:
                fd, temp = tempfile.mkstemp(dir=str(marker.parent))
                try:
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(b"compact\n")
                    os.replace(temp, marker)
                finally:
                    if os.path.exists(temp):
                        os.unlink(temp)
            elif mode == "full" and selected:
                marker.unlink()
        except BaseException as original:
            failures = []
            for link, previous, desired in reversed(changed):
                try:
                    managed_target(link, [desired])
                    replace_link(link, previous)
                except (ValueError, OSError) as exc:
                    failures.append(str(exc))
            if failures:
                raise RuntimeError("switch failed (%s); rollback failed: %s" % (original, ", ".join(failures))) from original
            raise


def selftest():
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        repo = root / "repo"
        home = root / "home"
        state_dir = home / ".agent-playbook"
        state_dir.mkdir(parents=True)
        pointer = state_dir / "config"
        pointer.write_bytes(b"providers=kiro,claude,codex\n")
        rows = []
        for provider, directory in dm.MEMORY_DIRS.items():
            folder = home / directory
            folder.mkdir(parents=True)
            for name, pair in dm.MEMORY_LINKS.items():
                for source in pair:
                    path = repo / source
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(source, encoding="utf-8")
                (folder / name).symlink_to(repo / pair[0])
                rows.append("\t".join((dm.KIND_SYMLINK_FILE, "~/" + directory + "/" + name, pair[0], provider)))
        inventory = repo / "inventory.tsv"
        inventory.write_text("\n".join(rows) + "\n", encoding="utf-8")
        for provider in dm.MEMORY_DIRS:
            override = "KIRO_HOME" if provider == "kiro" else "CLAUDE_CONFIG_DIR"
            try:
                switch(repo, home, provider, "compact", {override: str(root / "foreign-home")})
            except ValueError as exc:
                assert override in str(exc)
            else:
                raise AssertionError("switch ignored a custom provider home")
            for mode in ("compact", "full"):
                switch(repo, home, provider, mode, {})
                switch(repo, home, provider, mode, {})
                for row in dm.read_manifest(inventory, str(home)):
                    pair = dm.MEMORY_LINKS[Path(row.dest).name]
                    assert row.source == pair[row.mode == provider and mode == "compact"]
                    assert managed_target(home / row.dest[2:], [repo / row.source])
        marker = Path(dm.memory_mode_path(home, "kiro"))
        switch(repo, home, "kiro", "compact", {})
        marker.write_bytes(b"damaged")
        switch(repo, home, "claude", "compact", {})
        switch(repo, home, "kiro", "full", {})
        assert not marker.exists() and dm.compact_memory_selected(home, "claude")
        for name, pair in dm.MEMORY_LINKS.items():
            assert managed_target(home / dm.MEMORY_DIRS["kiro"] / name, [repo / pair[0]])
        switch(repo, home, "claude", "full", {})
        marker.symlink_to(pointer)
        try:
            switch(repo, home, "kiro", "full", {})
        except dm.ManifestError:
            pass
        else:
            raise AssertionError("full recovery removed a foreign marker symlink")
        assert marker.is_symlink()
        marker.unlink()
        real_replace = replace_link
        def fail_second(link, source):
            if link.name == "playbook-higher-order.md":
                raise OSError("injected second-link failure")
            real_replace(link, source)
        with patch.dict(switch.__globals__, replace_link=fail_second):
            try:
                switch(repo, home, "kiro", "compact", {})
            except OSError as exc:
                assert "injected" in str(exc)
            else:
                raise AssertionError("switch ignored injected failure")
        for row in dm.read_manifest(inventory, str(home)):
            assert managed_target(home / row.dest[2:], [repo / row.source])
        directory = home / dm.MEMORY_DIRS["kiro"]
        first = directory / "playbook-user-memory.md"
        second = directory / "playbook-higher-order.md"
        second.unlink()
        second.symlink_to(pointer)
        try:
            switch(repo, home, "kiro", "compact", {})
        except ValueError as exc:
            assert "foreign" in str(exc)
        else:
            raise AssertionError("switch replaced a foreign link")
        assert first.samefile(repo / "memory/MEMORY.md") and second.samefile(pointer)
        assert pointer.read_bytes() == b"providers=kiro,claude,codex\n"
    print("memory-delivery selftest passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=dm.MEMORY_DIRS)
    parser.add_argument("--mode", choices=("compact", "full"))
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        selftest()
        return
    if not args.provider or not args.mode:
        parser.error("--provider and --mode are required")
    home = Path.home()
    if not home.is_absolute():
        parser.error("expected an absolute home directory")
    try:
        switch(REPO, home, args.provider, args.mode, os.environ)
    except (OSError, ValueError, RuntimeError, dm.ManifestError) as exc:
        parser.exit(1, "memory-delivery: %s\n" % exc)
    print("%s memory delivery: %s" % (args.provider, args.mode))


if __name__ == "__main__":
    main()
