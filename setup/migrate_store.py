"""Preview, move or restore one workspace store between registered local Git repositories."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

ENGINE = Path(__file__).resolve().parent.parent
RESOLVER = ENGINE / "shared/skills/qdream/scripts/store-resolver.py"
spec = importlib.util.spec_from_file_location("store_resolver", RESOLVER)
resolver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(resolver)


def git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)
    if result.returncode:
        raise ValueError("Git could not inspect %s (%s)" % (root, args[0]))
    return result.stdout


def safe_child(parent, name):
    if Path(name).name != name or name in ("", ".", "..") or any(c in name for c in "/\\:"):
        raise ValueError("expected a single local directory name")
    path = parent / name
    if path.resolve() != parent.resolve() / name:
        raise ValueError("refusing a redirected migration path: %s" % path)
    return path


def metadata(root, transaction):
    actual = Path(os.fsdecode(git(root, "rev-parse", "--show-toplevel")).strip()).resolve()
    if actual != root.resolve():
        raise ValueError("registered root must be the Git worktree root")
    gitdir = Path(os.fsdecode(git(root, "rev-parse", "--absolute-git-dir")).strip()).resolve()
    return safe_child(safe_child(gitdir, "playbook-migrations"), transaction)


def snapshot(path, omit_scratch=False):
    """Per-file digests. Never follow links or junctions or descend into omitted scratch."""
    entries = {}
    def visit(folder):
        for item in sorted(folder.iterdir()):
            attrs = item.lstat()
            if stat.S_ISLNK(attrs.st_mode) or getattr(attrs, "st_file_attributes", 0) & 0x400:
                raise ValueError("link or reparse point requires manual review: %s" % item)
            if omit_scratch and item == path / "scratch":
                continue
            if stat.S_ISDIR(attrs.st_mode):
                visit(item)
            elif stat.S_ISREG(attrs.st_mode):
                digest = hashlib.sha256()
                with item.open("rb") as src:
                    for chunk in iter(lambda: src.read(1024 * 1024), b""):
                        digest.update(chunk)
                entries[item.relative_to(path).as_posix()] = digest.hexdigest()
            else:
                raise ValueError("unsupported file: %s" % item)
    visit(path)
    return entries


def manifest(src, dst, label):
    entries = snapshot(src, omit_scratch=True)
    if "STORE" not in entries:
        raise ValueError("source has no STORE file")
    tracked = {os.fsdecode(n) for n in git(src.parent, "--literal-pathspecs", "ls-files", "-z", "--", src.name).split(b"\0") if n}
    listed = {src.name + "/" + n for n in entries}
    # Working files absent from Git or missing on disk need an explicit decision before publication.
    delta = listed.symmetric_difference({p for p in tracked if not p.startswith(src.name + "/scratch/")})
    if delta:
        raise ValueError("reconcile untracked or missing source records before migration: " + ", ".join(sorted(delta)))
    result = {"source": str(src), "destination": str(dst), "classification": label, "files": entries}
    return result


def signature(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def verify_homes(roots, primary, digest, transitional=None):
    """During cutover exactly the two reviewed paths can briefly claim the identity."""
    if hashlib.sha256((primary / "STORE").read_bytes()).hexdigest() != digest:
        raise ValueError("workspace STORE identity differs from the reviewed manifest")
    if transitional is None:
        scans = [resolver.scan_stores()]
    else:
        scans = [resolver.scan_stores(root) for root in roots.values()]
    records = []
    for status, valid, _, why in scans:
        if status != "ok":
            raise ValueError(why or "registered store scan failed")
        records.extend(valid)
    ident = next((i for d, i in records if d == primary), None)
    expected = {primary} if transitional is None else {primary, transitional}
    if ident is None or {d for d, i in records if resolver.same_identity(i, ident)} != expected:
        raise ValueError("workspace identity has missing, duplicate or unexpected homes")


def projected(data):
    return dict(data["files"], CLASSIFICATION=hashlib.sha256((data["classification"] + "\n").encode()).hexdigest())


def references(roots, src):
    """Report tracked filenames, never matching text. Human review handles unnamed or paraphrased lessons."""
    marker = (src / "STORE").read_text(encoding="utf-8").splitlines()[0]
    needles = [src.name, str(src), src.as_posix(), marker]
    hits = {}
    for name, root in roots.items():
        cmd = ["git", "-C", str(root), "grep", "-I", "-l", "-z", "-F"]
        for needle in needles:
            cmd.extend(["-e", needle])
        cmd.extend(["--", "*.md", "*.json", "*.jsonl"])
        proc = subprocess.run(cmd, capture_output=True)
        if proc.returncode not in (0, 1):
            raise ValueError("could not inventory tracked references in " + name)
        hits[name] = sorted(os.fsdecode(item) for item in proc.stdout.split(b"\0") if item)
    return hits


def generated_pointer(store):
    text = (ENGINE / "providers/kiro/skills/qwire-governance/SKILL.md").read_text(encoding="utf-8")
    template = text.split("#### Step 3b.1", 1)[1].split("\n```\n", 2)[1]
    paths = [str(store), store.as_posix()]
    try:
        rel = store.relative_to(Path.home())
    except ValueError:
        pass
    else:
        paths += ["~/" + rel.as_posix(), "~\\" + str(rel)]
    return {template.replace("<store-path>", p) + "\n" for p in paths}


def repair(checkout, old, new, check_only=False):
    steering = checkout / ".kiro" / "steering"
    if not steering.exists():
        return
    if steering.resolve() != checkout.resolve() / ".kiro" / "steering":
        raise ValueError("refusing redirected checkout steering directory")
    if resolver.find(checkout).path not in (old, new):
        raise ValueError("checkout is not served by the selected workspace store")
    pointer, link = steering / "__store__.md", steering / "__store_memory__.md"
    if pointer.is_symlink() or (os.path.lexists(pointer) and not pointer.is_file()):
        raise ValueError("unexpected Kiro pointer type")
    body = pointer.read_text(encoding="utf-8-sig") if pointer.exists() else None
    old_text, new_text = generated_pointer(old), generated_pointer(new)
    if body is not None and body not in old_text | new_text:
        raise ValueError("Kiro pointer differs from generated content; preserving it: %s" % pointer)
    old_memory, new_memory = old / "memory/MEMORY.md", new / "memory/MEMORY.md"
    if os.path.lexists(link) and (not link.is_symlink() or link.resolve() not in (old_memory, new_memory)):
        raise ValueError("Kiro memory entry differs from the generated link; preserving it: %s" % link)
    if check_only or (body is None and not link.is_symlink()):
        return
    # An already-wired checkout can have only the pointer when symlink privileges were unavailable.
    with tempfile.TemporaryDirectory(dir=steering) as tmp:
        if body in old_text and body not in new_text:
            next_pointer = Path(tmp) / "pointer"
            next_pointer.write_text(sorted(new_text, key=lambda s: (len(s), s))[0], encoding="utf-8")
            os.replace(next_pointer, pointer)
        if link.is_symlink() and link.resolve() != new_memory:
            if not new_memory.is_file():
                raise ValueError("new memory target unavailable; rerun repair after restoring memory")
            next_link = Path(tmp) / "memory"
            next_link.symlink_to(new_memory)
            os.replace(next_link, link)
        if link.is_symlink() and not link.samefile(new_memory):
            raise ValueError("Kiro memory link verification failed")


def run(args):
    roots = resolver.store_roots()
    def named(name):
        for label, root in roots.items():
            if label.casefold() == name.casefold() or (label == "Personal" and name.casefold() == "common"):
                return ("Common" if name.casefold() == "common" else label), root.resolve()
        raise ValueError("unknown store home: " + name)
    _, source_root = named(args.source)
    label, dest_root = named(args.to)
    if source_root == dest_root:
        raise ValueError("source and destination must be separate repositories")
    if args.store.startswith(".") or args.store.casefold() in ("user", "scratch"):
        raise ValueError("expected a workspace store directory")
    src, dst = safe_child(source_root, args.store), safe_child(dest_root, args.store)
    transaction = signature([str(src), str(dst)])[:32]
    source_meta, dest_meta = metadata(source_root, transaction), metadata(dest_root, transaction)
    backup = safe_child(source_meta, "source")
    withdrawn = safe_child(dest_meta, "withdrawn")
    journal = safe_child(source_meta, "manifest.json")
    checkouts = [Path(c).resolve() for c in args.checkout]
    if args.action == "preview":
        if dst.exists() or backup.exists():
            raise ValueError("a destination or prior transaction already exists")
        data = manifest(src, dst, label)
        verify_homes(roots, src, data["files"]["STORE"])
        for checkout in checkouts:
            repair(checkout, src, dst, True)
        print(json.dumps({"manifest": data, "expect": signature(data), "excluded": ["scratch/"],
                          "tracked_reference_files": references(roots, src),
                          "review": "Review listed references and mixed memories. Paraphrases and untracked notes need human review."}, indent=2))
        return
    with resolver._creation_lock(roots["Personal"]):
        if args.action == "apply":
            if not args.expect:
                raise ValueError("apply requires --expect from a reviewed preview")
            fresh = src.is_dir() and not dst.exists() and not backup.exists()
            if not fresh and not journal.is_file():
                raise ValueError("existing destination or missing source without a migration journal")
            if journal.exists() and not fresh:
                data = json.loads(journal.read_text(encoding="utf-8"))
            else:
                data = manifest(src, dst, label)
            if args.expect != signature(data) or data["source"] != str(src) or data["destination"] != str(dst):
                raise ValueError("manifest changed; review a fresh preview")
            if fresh:
                if dst.exists() or backup.exists():
                    raise ValueError("existing destination or backup: no cutover attempted")
                verify_homes(roots, src, data["files"]["STORE"])
                for checkout in checkouts:
                    repair(checkout, src, dst, True)
                source_meta.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=source_meta, delete=False, mode="w", encoding="utf-8") as f:
                    json.dump(data, f)
                os.replace(f.name, journal)
                if withdrawn.exists():
                    earlier = Path(tempfile.mkdtemp(prefix="rolled-back-", dir=dest_meta))
                    withdrawn.rename(earlier / "store")
            if not backup.exists():
                if snapshot(src, True) != data["files"]:
                    raise ValueError("source changed since preview; stop writers and reconcile")
                if not dst.exists():
                    dest_meta.mkdir(parents=True, exist_ok=True)
                    with tempfile.TemporaryDirectory(dir=dest_meta) as tmp:
                        stage = Path(tmp) / "store"
                        for rel in data["files"]:
                            out = stage / rel
                            out.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(src / rel, out)
                        (stage / "CLASSIFICATION").write_bytes((label + "\n").encode())
                        if snapshot(stage) != projected(data):
                            raise ValueError("staged content differs from preview")
                        stage.rename(dst)
                if snapshot(dst) != projected(data) or snapshot(src, True) != data["files"]:
                    raise ValueError("content changed during cutover; both copies retained")
                verify_homes(roots, src, data["files"]["STORE"], transitional=dst)
                src.rename(backup)
            if not dst.is_dir() or src.exists():
                raise ValueError("unexpected cutover state; inspect both repos")
            old, new = src, dst
        elif args.action == "rollback":
            if not journal.exists():
                raise ValueError("no saved migration manifest")
            data = json.loads(journal.read_text(encoding="utf-8"))
            if dst.exists() and snapshot(dst) != projected(data):
                raise ValueError("destination changed since cutover; reconcile its later writes before rollback")
            if backup.exists():
                if src.exists() or snapshot(backup, True) != data["files"]:
                    raise ValueError("source snapshot differs or rollback path occupied")
                backup.rename(src)
            if not src.is_dir() or snapshot(src, True) != data["files"]:
                raise ValueError("source unavailable or changed; inspect the saved migration")
            if dst.exists():
                if withdrawn.exists():
                    raise ValueError("withdrawn destination already exists")
                dst.rename(withdrawn)
            old, new = dst, src
        else:
            if not journal.is_file() or src.is_dir() == dst.is_dir():
                raise ValueError("repair requires a recorded migration with one active home")
            data = json.loads(journal.read_text(encoding="utf-8"))
            old, new = (src, dst) if dst.is_dir() else (dst, src)
        verify_homes(roots, new, data["files"]["STORE"])
        for checkout in checkouts:
            repair(checkout, old, new)
        print("Active store: %s" % new)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("preview", "apply", "rollback", "repair"))
    p.add_argument("--store", required=True)
    p.add_argument("--from", dest="source", required=True)
    p.add_argument("--to", required=True)
    p.add_argument("--checkout", action="append", default=[])
    p.add_argument("--expect")
    try:
        run(p.parse_args(argv))
        return 0
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
