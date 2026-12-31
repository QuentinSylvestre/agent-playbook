"""Resolve a portable explanation model to checked source excerpts and static geometry."""
import json
from pathlib import Path
import re
import subprocess

import qexplain_change_diff as qd


# A step is code that runs, a store holds data until something reads it, and outside is a person, a device or another system.
KINDS = ("step", "store", "outside")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z][\w.-]{0,79}", value, re.ASCII)
            and value not in ("prototype", "constructor", "toString", "valueOf", "hasOwnProperty"),
            "use stable ASCII ids starting with a letter")
    return value


def git(repo, *args):
    result = subprocess.run(["git", "-C", repo, "--literal-pathspecs", *args],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    require(result.returncode == 0, "cannot read snapshot or path, check revision and repository root")
    return result.stdout


def snapshots(specs):
    sources = {}
    for spec in specs:
        label, eq, rest = spec.partition("=")
        folder, sep, ref = rest.rpartition("::")
        require(eq and sep and folder and ref and not ref.startswith("-"), "expected label=repository::revision")
        require(identifier(label) not in sources, "duplicate snapshot label")
        repo = Path(folder).resolve(strict=True)
        require(not git(repo, "rev-parse", "--show-prefix").strip(), "use the repository root")
        if ref not in ("INDEX", "WORKTREE"):
            ref = git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
        sources[label] = repo, ref
    return sources


def source(repo, ref, path):
    if ref == "WORKTREE":
        file = repo / path
        require(file.resolve(strict=True) == file and file.is_file(), "expected regular worktree file")
        git(repo, "ls-files", "--error-unmatch", "--", path)
        return file.read_bytes()
    if ref == "INDEX":
        entry = git(repo, "ls-files", "--stage", "-z", "--", path)
    else:
        entry = git(repo, "ls-tree", "-z", ref, "--", path)
    fields, _, name = entry.partition(b"\t")
    require(name == path.encode() + b"\0" and fields.startswith((b"100644 ", b"100755 ")),
            "missing, ambiguous or non-regular evidence file " + qd.safe_path(path))
    return git(repo, "cat-file", "blob", fields.split()[1 if ref == "INDEX" else 2].decode())


def excerpt(item, sources, full, patterns, targets=()):
    require(set(item) <= {"id", "repo", "path", "start", "end"}, "unexpected evidence field")
    label, path = item["repo"], item["path"]
    require(label in sources, "unknown evidence repository")
    require(isinstance(path, str) and not re.search(r"[\\:\x00-\x1f]", path)
            and not set(path.split("/")) & {"", ".", ".."}, "unsafe evidence path")
    repo, ref = sources[label]
    matches = [(prefix, ends) for prefix, root, ends in targets if root == repo]
    names = [path, label + "/" + path] + [prefix + path for prefix, _ in matches]
    require(not qd.secret_named(path) and not any(qd.pattern_matches(p, pat) for pat in patterns
            for p in names), "excluded evidence file")
    links = [prefix + path for prefix, ends in matches if ref in ends]
    if len(links) == 1:
        item["diffPath"] = links[0]
    data = source(repo, ref, path)
    require(b"\0" not in data, "binary evidence is unsupported")
    lines = data.decode("utf8").replace("\r\n", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    a, b = item["start"], item["end"]
    require(type(a) is int and type(b) is int and 1 <= a <= b <= len(lines), "invalid evidence line range")
    text = "\n".join(lines if full else lines[a-1:b])
    require(not qd.scan_content_file(path, text), "credential-shaped evidence in " + qd.safe_path(path))
    return dict(item, rev=ref, start=1 if full else a, end=len(lines) if full else b, text=text)


def records(values):
    require(isinstance(values, list), "expected an array of records")
    result = {}
    for row in values:
        require(isinstance(row, dict), "expected an object")
        key = identifier(row["id"])
        require(key not in result, "duplicate id " + key)
        result[key] = row
    return result


def refs(ids, pool):
    require(isinstance(ids, list) and len(ids) == len(set(ids)) and set(ids) <= set(pool),
            "invalid, duplicate or missing reference")
    return ids


def prepare(model, specs, full, patterns, targets=()):
    require(isinstance(model, dict) and set(model) <= {"nodes", "edges", "views", "tour", "evidence", "flows"},
            "expected nodes, edges, views, tour, evidence and flows")
    require(type(model.setdefault("flows", 1)) is int and model["flows"] > 0, "flows is the number of flows followed")
    sources = snapshots(specs)
    evidence = records(model.get("evidence", []))
    views = records(model["views"])
    require(views, "provide at least one explorer view")
    # Inline records belong exclusively to this view. References share a record.
    pools, local = {}, {}
    for kind in ("nodes", "edges"):
        pool = pools[kind] = records(model.get(kind, []))
        for vid, view in views.items():
            for i, row in enumerate(view.setdefault(kind, [])):
                if isinstance(row, dict):
                    key = identifier(row["id"])
                    require(key not in pool, "duplicate inline id " + key)
                    pool[key], local[key], view[kind][i] = row, vid, key
        model[kind] = list(pool.values())
    nodes, edges = pools["nodes"], pools["edges"]
    require(nodes.keys().isdisjoint(edges), "node and edge ids must be distinct")
    used = set()
    for key, row in {**nodes, **edges}.items():
        status = row.setdefault("status", "unchanged")
        require(status in ("added", "removed", "changed", "unchanged"), "invalid status")
        require(status == "changed" or "before" not in row, "before requires changed status")
        fields = {"label", "description", "evidence", "inferred"}
        own = {"source", "target"} if key in edges else {"kind", "where", "caption"}
        require(set(row) <= fields | {"id", "status", "before"} | own, "unknown element field")
        if key in nodes:
            require(row.setdefault("kind", "step") in KINDS, "kind is one of " + ", ".join(KINDS) + " for " + key)
            for field, limit in (("where", 40), ("caption", 34)):
                require(field not in row or isinstance(row[field], str) and 0 < len(row[field].strip()) <= limit,
                        field + " is a text of at most " + str(limit) + " characters for " + key)
            require(row["kind"] != "store" or "where" in row and "caption" in row,
                    "a store needs where it lives and a caption that says what it is: " + key)
        require(isinstance(row["label"], str) and row["label"].strip(), "missing label")
        require(isinstance(row["description"], str) and row["description"].strip(), "missing description")
        require(set(row.get("before", {})) <= fields, "model a redirected edge as removal and addition")
        for version in (row, dict(row, **row.get("before", {}))):
            require(isinstance(version["label"], str) and isinstance(version["description"], str)
                    and type(version.get("inferred", False)) is bool, "invalid version")
            cited = refs(version.get("evidence", []), evidence)
            require(cited or version.get("inferred"), "cite evidence or mark inferred for " + key)
            used.update(cited)
    placed = [key for key, row in nodes.items() if "where" in row]
    require(len(placed) in (0, len(nodes)), "say where every node runs or lives, or none: "
            + ", ".join(sorted(nodes.keys() - set(placed))))
    require(used == set(evidence), "remove unused evidence before embedding")
    visible = set()
    for vid, view in views.items():
        require(isinstance(view["title"], str) and view["title"] and set(view) <= {"id", "title", "nodes", "edges", "direction", "side"},
                "invalid view")
        require(view.get("direction", "RIGHT") in ("RIGHT", "DOWN"), "invalid direction")
        require(type(view.get("side", False)) is bool, "side is true for a branch off the main flow")
        require(refs(view["nodes"], nodes), "empty view")
        for key in refs(view["edges"], edges):
            for end in (edges[key]["source"], edges[key]["target"]):
                require(end in view["nodes"], "edge endpoint missing from view")
                state = nodes[end]["status"]
                require(state not in ("added", "removed") or edges[key]["status"] == state,
                        "edge would outlive an endpoint")
        for key in view["nodes"] + view["edges"]:
            require(local.get(key, vid) == vid, "local element used in another view")
            visible.add(key)
    require(not all(view.get("side") for view in views.values()), "at least one view follows the main flow")
    require(visible == nodes.keys() | edges.keys(), "elements in no view: " + ", ".join(sorted((nodes.keys() | edges.keys()) - visible)))
    for step in records(model.setdefault("tour", [])).values():
        view = views[step["view"]]
        require(set(step) == {"id", "title", "text", "view", "target"} and isinstance(step["title"], str)
                and isinstance(step["text"], str) and step["target"] in view["nodes"] + view["edges"], "invalid tour step")
        require(all(k in visible for k in re.findall(r"\[\[([^|]+)\|", step["text"])), "unknown tour link")
    layout = Path(__file__).with_name("layout.js")
    result = subprocess.run(["node", str(layout)], input=json.dumps({k: model[k] for k in ("nodes", "edges", "views")}),
                            text=True, encoding="utf8", capture_output=True, timeout=90)
    require(not result.returncode, "ELK layout failed. Check Node and run setup. " + result.stderr[:250])
    for view, graph in zip(views.values(), json.loads(result.stdout)):
        view["layout"] = graph
    model["evidence"] = [excerpt(e, sources, full, patterns, targets) for e in evidence.values()]
    model["snapshots"] = {k: rev for k, (_, rev) in sources.items()}
    return model
