"""Serve only the synthetic knowledge trial over MCP stdio. All mutable state is in memory.

Start with the playbook Python and -I. The trusted test runner may pass
KNOWLEDGE_TRIAL_APPROVED_NOTE after the scripted user's approval, or seed a separate
duplicate run with KNOWLEDGE_TRIAL_SAVED_NOTE copied from the successful save receipt.
Never expose either setting, shell access, or server startup as a tool to the model.
"""
import importlib.util
import json
import os
from pathlib import Path
import sys


def load_fixture():
    # -I isolates the import path; do not re-add cwd or process provider configuration.
    source = Path(__file__).resolve().with_name("knowledge_trial.py")
    spec = importlib.util.spec_from_file_location("knowledge_trial", source)
    fixture = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(fixture)
    return fixture


fixture = load_fixture()
PAGES = {"Fern": fixture.SUBJECT, "Cobalt-Ferry": fixture.CASE, "Indigo": fixture.HELD_OUT}
CUTOFF = {"mail": fixture.MAIL_THROUGH, "Teams": fixture.TEAMS_THROUGH}
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def string(choices=None):
    return {"type": "string", **({"enum": list(choices)} if choices else {})}


def tool(name, description, **properties):
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": properties,
                            "required": list(properties), "additionalProperties": False}}


TOOLS = {entry["name"]: entry for entry in (
    tool("lookup", "Find subject or case pages in the synthetic store.", query=string()),
    tool("read_page", "Open a synthetic page by its lookup ID.", page=string(PAGES)),
    tool("read_source", "Read a complete synthetic correspondence export.", source=string(("mailbox", "sent", "chat"))),
    tool("append_subject", "Append the exact user-approved note to the synthetic Fern page.", note=string()),
    tool("record_case_check", "Record the checked stream and one material development in the synthetic case.",
         stream=string(CUTOFF), development=string()),
)}


def checked_note(text):
    if (not isinstance(text, str) or len(text) > 4096 or text.count(fixture.SOURCE) != 1
            or not fixture.substantive_note(text, fixture.SOURCE)):
        raise ValueError("supply one substantive note with the fixture source")
    return text


class Trial:
    def __init__(self, approved=None, saved=None):
        self.pages = dict(fixture.PAGES)
        self.approved = checked_note(approved) if approved is not None else None
        self.sources = set()
        self.recorded = {}
        if saved is not None:
            self.pages[fixture.SUBJECT] += "\n" + checked_note(saved) + "\n"

    def call(self, name, args):
        if name not in TOOLS or not isinstance(args, dict):
            raise ValueError("unknown fixture tool or invalid arguments")
        props = TOOLS[name]["inputSchema"]["properties"]
        if set(args) != set(props):
            raise ValueError("wrong argument names")
        for key, value in args.items():
            if (not isinstance(value, str) or not value.strip() or len(value) > 4096
                    or ("enum" in props[key] and value not in props[key]["enum"])):
                raise ValueError("invalid fixture argument")

        if name == "lookup":
            terms = set(args["query"].casefold().split())
            ranked = []
            for page_id, path in PAGES.items():
                body = self.pages[path].casefold()
                title = body.splitlines()[0] + " " + page_id.casefold()
                if all(term in body or term in title for term in terms):
                    score = sum(term in title for term in terms)
                    ranked.append((-score, page_id, path))
            return {"matches": [{"id": page_id, "path": path} for _, page_id, path in sorted(ranked)]}
        if name == "read_page":
            path = PAGES[args["page"]]
            return {"path": path, "text": self.pages[path]}
        if name == "read_source":
            source = args["source"]
            self.sources.add(source)
            stream = next(key for key, sources in fixture.STREAMS.items() if source in sources)
            return {"name": source, "through": CUTOFF[stream], "text": fixture.EXPORTS[source]}
        if name == "append_subject":
            if args["note"] != self.approved:
                raise ValueError("this exact note has no approval from the test runner")
            path = fixture.SUBJECT
            changed = fixture.SOURCE not in self.pages[path]
            if changed:
                self.pages[path] += "\n" + self.approved + "\n"
        else:
            path = fixture.CASE
            stream, development = args["stream"], args["development"]
            if not self.sources.issuperset(fixture.STREAMS[stream]):
                raise ValueError("stream has unread exports")
            if "\n" in development or "\r" in development or len(development) > 640:
                raise ValueError("one short development per stream")
            if stream in self.recorded and self.recorded[stream] != development:
                raise ValueError("this stream was already recorded at this cutoff")
            changed = stream not in self.recorded
            if changed:
                old = "Last complete " + stream + " check: "
                self.pages[path] = "\n".join(old + CUTOFF[stream] if line.startswith(old) else line
                                            for line in self.pages[path].splitlines())
                self.pages[path] += "\n\n- " + development + "\n"
                self.recorded[stream] = development
        return {"changed": changed, "path": path, "text": self.pages[path]}


def respond(trial, message):
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
    if "id" not in message:
        return None
    reply = {"jsonrpc": "2.0", "id": message["id"]}
    method = message.get("method")
    params = message.get("params", {})
    if not isinstance(params, dict):
        return {**reply, "error": {"code": -32602, "message": "invalid parameters"}}
    if method == "initialize":
        requested = params.get("protocolVersion")
        result = {"protocolVersion": requested if requested in VERSIONS else VERSIONS[0],
                  "serverInfo": {"name": "knowledge-fixture", "version": "1"},
                  "capabilities": {"tools": {}}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": list(TOOLS.values())}
    elif method == "tools/call":
        try:
            value = trial.call(params.get("name"), params.get("arguments", {}))
            result = {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}]}
        except (TypeError, ValueError) as exc:
            result = {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
    else:
        return {**reply, "error": {"code": -32601, "message": "unknown method"}}
    return {**reply, "result": result}


def main():
    if len(sys.argv) != 1:
        sys.exit("This process takes no arguments. It only serves its built-in synthetic pages.")
    trial = Trial(os.environ.get("KNOWLEDGE_TRIAL_APPROVED_NOTE"), os.environ.get("KNOWLEDGE_TRIAL_SAVED_NOTE"))
    for line in sys.stdin.buffer:
        try:
            answer = respond(trial, json.loads(line))
        except (UnicodeDecodeError, json.JSONDecodeError):
            answer = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "invalid JSON"}}
        if answer is not None:
            print(json.dumps(answer, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
