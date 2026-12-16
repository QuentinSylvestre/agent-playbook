"""Find cited candidates in one workspace. No writes or session discovery.

Local sessions must be individually selected using provider metadata. Only
explicit files under provider roots are accepted. A hit is untrusted evidence.
"""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import types


def sibling(name):
    src = Path(__file__).resolve().parents[2] / "qdream" / "scripts" / (name + ".py")
    module = types.ModuleType(name)
    module.__file__ = str(src)
    exec(compile(src.read_bytes(), str(src), "exec"), module.__dict__)
    return module


resolver = sibling("store-resolver")
memory = sibling("memory-entries")
local_path = sibling("recall-memory").local_path
ERRORS = (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError)
SENSITIVE = re.compile(
    r"(?:password|passwd|api[ _-]?key|secret|credential|token|authorization)[\"']?\s*[:=]|bearer\s+\S+|"
    r"private key|://[^\s/]+@|\bsk-[\w-]{8,}|gh[pousr]_|github_pat_|AKIA[A-Z0-9]{16}|"
    r"(?<![\w/])(?=[a-z0-9+/=]{32,})(?=[a-z0-9+/=]*\d)[a-z0-9+/=]{32,}", re.I)


def require(ok):
    if not ok:
        raise ValueError("unverifiable scope")


def project(workspace):
    result = resolver.find(str(workspace), "plans")
    identity = resolver.identity(str(workspace))
    require(result.status == identity.status == "found")
    status, stores, _, _ = resolver.scan_stores()
    matches = [folder for folder, i in stores if resolver.same_identity(i, identity.path)]
    require(status == "ok" and matches == [result.path])
    folder = matches[0]
    require(folder.absolute() == folder.resolve(strict=True))
    return folder


def regular(root, path):
    checked = local_path(root, path)
    require(checked.is_file() and checked.stat().st_nlink == 1)
    return checked


def documents(store, gaps):
    file = store / "memory" / "MEMORY.md"
    try:
        text = regular(store, file).read_text(encoding="utf-8-sig")
        for section, heading, body, line in memory.entries(text):
            if section.casefold() not in ("declined", "topics"):
                yield "memory", file, line, "", heading
                for offset, item in enumerate(body, 1):
                    yield "memory", file, line + offset, "", item
    except ERRORS:
        gaps.add("project memory unavailable")
    for label, subdir in (("active", "plans"), ("archived", "plans/done")):
        try:
            folder = local_path(store, store / subdir)
            for path in sorted(folder.iterdir()):
                if path.suffix.lower() != ".md" or path.name.startswith("."):
                    continue
                try:
                    text = regular(store, path).read_text(encoding="utf-8-sig")
                    for line, item in enumerate(text.splitlines(), 1):
                        yield label, path, line, "", item
                except ERRORS:
                    gaps.add(label + " file unavailable")
        except ERRORS:
            gaps.add(label + " directory unavailable")


def check_location(data, workspace):
    require(isinstance(data, dict))
    for key in ("cwd", "workspace", "workingDirectory"):
        if key in data:
            require(Path(data[key]) == workspace)
    for key in ("workspacePaths", "workspace_roots"):
        if key in data:
            require(len(data[key]) == 1 and Path(data[key][0]) == workspace)


def turns(provider, source, workspace, exclude):
    root = {"claude": Path.home() / ".claude" / "projects",
            "codex": Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex"),
            "kiro": Path(os.environ.get("KIRO_HOME") or Path.home() / ".kiro") / "sessions"}[provider]
    require(root.is_absolute() and root.resolve(strict=True) == root)
    rel = source.relative_to(root)
    require(".." not in rel.parts and source.suffix == ".jsonl")
    sid = None
    if provider == "kiro":
        require(len(rel.parts) == 3 and rel.name == "messages.jsonl" and rel.parent.name.startswith("sess_"))
        classify = sibling("dream-manifest").kiro_texts
        meta = json.loads(regular(root, source.with_name("session.json")).read_text(encoding="utf-8-sig"))
        sid = meta["id"]
        require(sid and sid == rel.parent.name and meta.get("rootConversationId", sid) == sid)
        require(meta.get("workspacePaths") and sid not in exclude)
        check_location(meta, workspace)
    elif provider == "claude":
        require(len(rel.parts) == 2 and source.stem not in exclude)
        sid = source.stem
    else:
        require(rel.parts[0] in ("sessions", "archived_sessions") and source.name.startswith("rollout-"))

    # Buffer until the entire file has passed ownership checks. Never expose
    # a prefix of a mixed session, even if the first match was in scope.
    rows = []
    with regular(root, source).open(encoding="utf-8-sig") as stream:
        for line, raw in enumerate(stream, 1):
            rec = json.loads(raw)
            check_location(rec, workspace)
            payload = rec.get("payload", {})
            if isinstance(payload, dict):
                check_location(payload, workspace)
            for obj in (rec, payload):
                if isinstance(obj, dict):
                    ids = {obj.get(k) for k in ("uuid", "parentUuid", "id", "parentSessionId",
                                               "sourceSessionId", "forkedFromSessionId", "sessionId",
                                               "forked_from_id", "parent_thread_id", "rootConversationId")}
                    require(not ids.intersection(exclude))
            if provider == "codex" and line == 1:
                require(rec["type"] == "session_meta" and payload["cwd"])
                sid = payload["id"]
                require(sid and sid not in exclude and not payload.get("forked_from_id") and not payload.get("parent_thread_id"))
            if provider == "claude":
                require(not rec.get("isSidechain") and rec.get("sessionId", sid) == sid)
                role = rec.get("type")
                if (role not in ("user", "assistant") or rec.get("isMeta")
                        or rec.get("isCompactSummary") or "toolUseResult" in rec):
                    continue
                require(rec.get("cwd") and rec.get("sessionId") == sid)
                msg = rec["message"]
                check_location(msg, workspace)
                require(msg["role"] == role)
                content = msg["content"]
                if isinstance(content, list):
                    content = "\n".join(p["text"] for p in content if p.get("type") == "text")
            elif provider == "codex":
                if line > 1:
                    require(rec.get("type") != "session_meta")
                if rec.get("type") != "event_msg" or payload.get("type") not in ("user_message", "agent_message"):
                    continue
                role = "user" if payload["type"] == "user_message" else "assistant"
                content = payload["message"]
            else:
                item = classify(rec)
                if not item or item[0] == "system":
                    continue
                role, content = item
            require(isinstance(content, str))
            if content.strip():
                rows.append((provider + "/" + role, source, line, str(rec.get("timestamp", "")), content))
    require(rows)
    return rows


def collect(args):
    workspace = args.workspace.resolve(strict=True)
    require(workspace.is_dir())
    store = project(workspace)
    gaps, hits = set(), {}
    terms = set(" ".join(args.terms).casefold().split())
    require(terms)

    def search(records):
        for kind, path, line, stamp, text in records:
            score = sum(term in text.casefold() for term in terms)
            if not score:
                continue
            if SENSITIVE.search(text) or SENSITIVE.search(stamp) or SENSITIVE.search(path.name):
                gaps.add("sensitive match withheld")
                continue
            start = min(text.casefold().find(term) for term in terms if term in text.casefold())
            fragment = text[max(0, start - 80):start + 180]
            hit = dict(source=str(path), line=line, kind=kind, timestamp=stamp,
                       excerpt=" ".join(fragment.split()), score=score)
            hits.setdefault(kind.split("/")[0], []).append(hit)

    search(documents(store, gaps))
    for provider, path in args.session:
        try:
            search(turns(provider, Path(path).absolute(), workspace, set(args.exclude)))
        except ERRORS:
            gaps.add("selected session unavailable, excluded or outside scope")
    results = []
    for group in hits.values():
        group.sort(key=lambda h: (-h["score"], h["source"], h["line"]))
        if not args.deep and len(group) > 8:
            gaps.add("ranked sample only, use --deep for remaining matches")
            group = group[:8]
        results.extend(group)
    return dict(workspace=str(workspace), store=store.name, hits=results,
                sessions="selected files only" if args.session else "not searched", gaps=sorted(gaps))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--deep", action="store_true")
    parser.add_argument("--session", nargs=2, action="append", default=[], metavar=("PROVIDER", "FILE"))
    parser.add_argument("--exclude", action="append", default=[], help="excluded session or turn ID, repeatable")
    parser.add_argument("terms", nargs="+")
    try:
        result = collect(parser.parse_args())
    except ERRORS:
        print("Cannot verify scope. Check the workspace root and unique store identity.", file=sys.stderr)
        return 2
    print(json.dumps(result))
    return 2 if result["gaps"] else 0


if __name__ == "__main__":
    sys.exit(main())
