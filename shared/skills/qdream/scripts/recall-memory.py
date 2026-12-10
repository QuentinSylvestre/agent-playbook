#!/usr/bin/env python3
"""Search memory entries, subjects and cases across configured stores without writing."""
import argparse
import importlib.util
from pathlib import Path
import sys


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def local_path(root, path):
    """Reject redirected files and directories, including Windows junctions."""
    expected = root.resolve() / path.relative_to(root)
    if path.resolve() != expected:
        raise ValueError("redirected memory path: %s" % path)
    return path


def knowledge_matches(root, user_dir, name, terms, problems):
    """Read subject and case pages only. Sibling notes and attachments stay on demand."""
    knowledge = root / user_dir / "knowledge"
    for folder, label in (("subjects", "subject"), ("cases", "case")):
        try:
            children = list(local_path(root, knowledge / folder).iterdir())
        except FileNotFoundError:
            continue
        except (OSError, ValueError, RuntimeError) as exc:
            problems.append("%s: %s" % (name, exc))
            continue
        for child in children:
            try:
                if label == "subject":
                    if child.suffix.casefold() != ".md":
                        continue
                    page = child
                else:
                    if not local_path(root, child).is_dir():
                        continue
                    page = child / "Case.md"
                if not local_path(root, page).is_file():
                    continue
                content = page.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeError, ValueError, RuntimeError) as exc:
                problems.append("%s: %s" % (name, exc))
                continue
            line, title = next(((n, s[2:].strip()) for n, s in enumerate(content.splitlines(), 1)
                                if s.startswith("# ") and s[2:].strip()), (1, child.stem))
            names = (title + "\n" + child.stem).casefold()
            words = names + "\n" + content.casefold()
            if all(term in words for term in terms):
                # A named page is the entry point even when many memory headings mention it.
                score = sum(term in names for term in terms)
                if score == len(terms):
                    score += 1
                yield (-score, name, label, str(page), line, title)


def search(resolver, parser, terms):
    matches, problems = [], []
    for name, root in resolver.store_roots().items():
        status, stores, invalid, why = resolver.scan_stores(root)
        if status != "ok":
            problems.append("%s: %s" % (name, why))
            continue
        for directory, reason in invalid:
            problems.append("%s/%s: %s" % (name, directory.name, reason))
        matches.extend(knowledge_matches(root, resolver.USER_DIR, name, terms, problems))
        sources = [(root / resolver.USER_DIR, "user memory")]
        sources.extend((directory, resolver.store_key(identity)) for directory, identity in stores)
        for directory, label in sources:
            memory = directory / "memory"
            files = [memory / "MEMORY.md"]
            if directory == root / resolver.USER_DIR:
                files.append(memory / "HIGHER_ORDER.md")
                try:
                    topics = local_path(root, memory / "topics")
                    files.extend(sorted(p for p in topics.iterdir() if p.suffix == ".md"))
                except FileNotFoundError:
                    pass
                except (OSError, ValueError, RuntimeError) as exc:
                    problems.append("%s: %s" % (name, exc))
            for file in files:
                try:
                    content = local_path(root, file).read_text(encoding="utf-8-sig")
                except FileNotFoundError:
                    continue
                except (OSError, UnicodeError, ValueError, RuntimeError) as exc:
                    problems.append("%s: %s" % (name, exc))
                    continue
                for section, heading, body, line in parser.entries(content):
                    if section.casefold() in ("declined", "topics"):
                        continue
                    words = (heading + "\n" + "\n".join(body)).casefold()
                    if all(term in words for term in terms):
                        score = sum(term in heading.casefold() for term in terms)
                        matches.append((-score, name, label, str(file), line, heading))
    return sorted(matches), problems


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("terms", nargs="+", help="match every term in one memory entry or knowledge page, ignoring case")
    cli.add_argument("--limit", type=int, default=5)
    args = cli.parse_args(argv)
    terms = {term.casefold() for arg in args.terms for term in arg.split()}
    if not terms or args.limit < 1:
        cli.error("supply a search term and a positive limit")
    try:
        matches, problems = search(load("store-resolver"), load("memory-entries"), terms)
    except (ValueError, OSError) as exc:
        print("Recall incomplete: %s" % exc, file=sys.stderr)
        return 2
    for _, name, label, file, line, heading in matches[:args.limit]:
        print("%s | %s | %s:%d | %s" % (name, label, file, line, heading))
    print("Showing %d of %d matching entries." % (min(len(matches), args.limit), len(matches)))
    for problem in problems:
        print("Recall incomplete: %s" % problem, file=sys.stderr)
    return 2 if problems else 0


if __name__ == "__main__":
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
