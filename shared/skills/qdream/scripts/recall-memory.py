#!/usr/bin/env python3
"""Search memory entries, subjects and cases across configured stores without writing."""
import argparse
import types
from pathlib import Path
import re
import sys
from typing import NamedTuple


class Record(NamedTuple):
    home: str
    label: str
    file: Path
    line: int
    title: str
    alias: str  # Page filename or case directory; empty on a memory entry.
    text: str
    source: str = ""


def load(name):
    _path = str(Path(__file__).with_name(name + ".py"))
    with open(_path, "rb") as _fh:
        _src = _fh.read()
    module = types.ModuleType(name)
    module.__file__ = _path
    # Compiled from source: the import loader would run a matching __pycache__/*.pyc.
    exec(compile(_src, _path, "exec", dont_inherit=True), module.__dict__)
    return module


def local_path(root, path):
    """Reject redirected files and directories, including Windows junctions."""
    expected = root.resolve() / path.relative_to(root)
    if path.resolve() != expected:
        raise ValueError("redirected memory path: %s" % path)
    return path


def knowledge_records(root, user_dir, name, problems):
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
            yield Record(name, label, page, line, title, child.stem, content)


def records(resolver, parser, problems):
    for name, root in resolver.store_roots().items():
        status, stores, invalid, why = resolver.scan_stores(root)
        if status != "ok":
            problems.append("%s: %s" % (name, why))
            continue
        for directory, reason in invalid:
            problems.append("%s/%s: %s" % (name, directory.name, reason))
        yield from knowledge_records(root, resolver.USER_DIR, name, problems)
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
                    yield Record(name, label, file, line, heading, "", "\n".join(body), parser.source(body) or "")


def exact_matches(corpus, terms):
    hits = []
    for record in corpus:
        names = (record.title + "\n" + record.alias).casefold()
        words = names + "\n" + record.text.casefold()
        if all(term in words for term in terms):
            score = sum(term in names for term in terms)
            if record.alias and score == len(terms):
                score += 1
            hits.append((-score, record.home, record.label, str(record.file), record.line, record.title))
    return sorted(hits)


WORD = re.compile(r"[^\W_]+")
STOP = set(("a an and are as at be been by can could did do does for from had has have how i in "
            "into is it its me of on or our should that the their them then there these they this "
            "to was we were what when where which who why will with would you").split())
LINK = re.compile(r"\[([^\]\n]*)\]\((https?://(?:[^\s()]|\([^\s()]*\))+)\)")
URL = re.compile(r"https?://[^\s<>]+")
IDENTIFIER = re.compile(r"\b\w+(?:[-./]\w+)+\b|\b(?=\w*(?:\d|_))\w+\b")


def source_links(text):
    links = [m[0] for m in LINK.finditer(text)]
    links.extend(m[0].rstrip(".,;") for m in URL.finditer(LINK.sub("", text)))
    return list(dict.fromkeys(link for link in links if len(link) <= 320))[:3]


def passages(record):
    """Keep a wrapped paragraph together, but never join independent list items."""
    text = re.sub(r"<!--.*?-->", lambda m: "\n" * m[0].count("\n"), record.text, flags=re.S)
    first = 1 if record.alias else record.line + 1
    block = []
    for line, raw in enumerate(text.split("\n") + [""], first):
        value = raw.strip()
        heading = re.match(r"^#{1,6}\s", value)
        item = re.match(r"^(?:[-*+]\s|\d+[.)]\s|\*\*[^*]+\*\*:|\|)", value)
        if block and (not value or heading or item):
            yield start, " ".join(block)
            block = []
        if value and not heading:
            if not block:
                start = line
            block.append(value)


def ranked_passages(corpus, terms):
    """Rank passages locally using SQLite FTS5. Only build the index on an exact miss."""
    import sqlite3
    from contextlib import closing

    question = " ".join(terms)
    words = set(WORD.findall(question)) - STOP
    identifiers = set(IDENTIFIER.findall(question))
    if not words:
        return []
    # Keep known named subjects together. A hit on a common word from one
    # project cannot establish a claimed relationship with another project.
    names = set()
    for rec in corpus:
        if rec.alias:
            names.update(w.casefold() for w in WORD.findall(rec.title) if w[0].isupper())
            names.add(rec.alias.casefold())
    anchors = words & names
    refs = []
    query = " OR ".join('"' + w + '"' for w in sorted(words))
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("CREATE VIRTUAL TABLE passage USING fts5(title, body, tokenize='porter unicode61')")
        for rec in corpus:
            for line, raw in passages(rec):
                visible = LINK.sub(r"\1", raw)
                visible = URL.sub("", visible)
                db.execute("INSERT INTO passage(title,body) VALUES (?,?)", (rec.title, visible))
                refs.append((rec, line, raw))
        # Count query stems, so "pump" and "pumping" in the evidence cannot
        # count twice toward a two-term question. Use the index's own tokenizer.
        db.execute("CREATE VIRTUAL TABLE question USING fts5(words, tokenize='porter unicode61')")
        db.execute("INSERT INTO question VALUES (?)", (" ".join(words),))
        db.execute("CREATE VIRTUAL TABLE wanted USING fts5vocab(question, row)")
        db.execute("CREATE VIRTUAL TABLE locations USING fts5vocab(passage, instance)")
        eligible = {row[0] for row in db.execute("""
            SELECT doc FROM locations WHERE term IN (SELECT term FROM wanted)
            GROUP BY doc HAVING count(DISTINCT term) >= min(2, (SELECT count(*) FROM wanted))
        """)}
        rows = db.execute("""
            SELECT rowid,
                   highlight(passage, 1, char(1), char(2)), snippet(passage, 1, '', '', ' … ', 40)
            FROM passage WHERE passage MATCH ? ORDER BY bm25(passage, 2.0, 1.0), rowid
        """, (query,))
        hits = []
        seen = set()
        for rowid, body, snippet in rows:
            rec, line, raw = refs[rowid - 1]
            key = (rec.file, rec.line)
            if key in seen or rowid not in eligible or "\x01" not in body:
                continue
            plain = (rec.title + " " + body.replace("\x01", "").replace("\x02", "")).casefold()
            if identifiers and not identifiers.issubset(IDENTIFIER.findall(plain)):
                continue
            evidence = set(WORD.findall(body.casefold()))
            title_words = set(WORD.findall(rec.title.casefold()))
            if not (anchors <= evidence or anchors <= title_words):
                continue
            links = source_links(raw) or source_links(rec.source)
            snippet = snippet.strip()
            hits.append((rec, line, snippet if len(snippet) <= 400 else snippet[:399] + "…", links))
            seen.add(key)
        return hits


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("terms", nargs="+", help="search terms or a question about a remembered detail")
    cli.add_argument("--limit", type=int, help="maximum results (default: 5 exact entries or 3 ranked passages)")
    args = cli.parse_args(argv)
    terms = {term.casefold() for arg in args.terms for term in arg.split()}
    if not terms or (args.limit is not None and args.limit < 1):
        cli.error("supply a search term and a positive limit")
    try:
        problems = []
        corpus = list(records(load("store-resolver"), load("memory-entries"), problems))
        matches = exact_matches(corpus, terms)
    except (ValueError, OSError) as exc:
        print("Recall incomplete: %s" % exc, file=sys.stderr)
        return 2
    limit = args.limit or 5
    for _, name, label, file, line, heading in matches[:limit]:
        print("%s | %s | %s:%d | %s" % (name, label, file, line, heading))
    print("Showing %d of %d matching entries." % (min(len(matches), limit), len(matches)))
    if not matches:
        try:
            import sqlite3
        except ImportError as exc:
            problems.append("ranked search unavailable: %s" % exc)
        else:
            try:
                candidates = ranked_passages(corpus, terms)
            except sqlite3.Error as exc:
                problems.append("ranked search unavailable: %s" % exc)
            else:
                if candidates:
                    print("Ranked candidates. Open the passage and verify the whole claim against its source.")
                for rec, line, snippet, links in candidates[:args.limit or 3]:
                    print("%s | %s | %s:%d | %s" % (rec.home, rec.label, rec.file, line, rec.title))
                    print("  %s" % snippet)
                    if links:
                        print("  " + " ".join(links))
    for problem in problems:
        print("Recall incomplete: %s" % problem, file=sys.stderr)
    return 2 if problems else 0


if __name__ == "__main__":
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
