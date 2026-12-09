"""Fresh, tool-free CLI sessions for paired playbook comparisons."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


DRIVER = (Path(__file__).resolve().parents[1] / "shared" / "skills" /
          "qkiro-delegate" / "scripts" / "acp-driver.py")


def run_claude(model, effort, prompt, cwd):
    cli = shutil.which("claude")
    if not cli:
        raise RuntimeError("Claude Code CLI is unavailable")
    args = [cli, "-p", "--model", model, "--effort", effort, "--tools", "",
            "--safe-mode", "--setting-sources", "project", "--permission-mode", "dontAsk",
            "--strict-mcp-config", "--disable-slash-commands",
            "--no-session-persistence", "--max-turns", "1",
            "--output-format", "stream-json", "--verbose"]
    env = dict(os.environ, CLAUDE_CODE_DISABLE_AUTO_MEMORY="1",
               CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
    process = subprocess.run(args, input=prompt, capture_output=True, cwd=cwd, env=env,
                             timeout=300, encoding="utf-8", errors="replace")
    events = [json.loads(line) for line in process.stdout.splitlines() if line.strip()]
    result = next((e for e in reversed(events) if e.get("type") == "result"), {})
    if process.returncode or result.get("is_error") or result.get("subtype") != "success":
        raise RuntimeError("Claude Code failed (exit {}, {}). {}".format(
            process.returncode, result.get("subtype", "no result"),
            str(result.get("result") or "")[:300]))
    init = next((e for e in events if e.get("subtype") == "init"), {})
    if init.get("tools") != [] or init.get("model") != model:
        raise RuntimeError("Claude did not confirm the requested model and empty tool list")
    if any(part.get("type") == "tool_use" for e in events if e.get("type") == "assistant"
           for part in e["message"]["content"]):
        raise RuntimeError("Claude attempted a tool call during a tool-free test")
    usage = {k: v for k, v in (result.get("usage") or {}).items()
             if k in ("input_tokens", "cache_read_input_tokens",
                      "cache_creation_input_tokens", "output_tokens")}
    if result.get("total_cost_usd") is not None:
        usage["api_equivalent_usd"] = result["total_cost_usd"]
    return {"answer": result["result"], "usage": usage}


KIRO_AGENT = """---
description: Tool-free playbook evaluation
tools: []
resources: []
includeMcpJson: false
includePowers: false
permissions:
  rules:
    - capability: "*"
      effect: deny
---

Answer using only the supplied task. No tool calls.
"""


def kiro_usage(home, work):
    # Read only the journal of the fresh session inside this fixture home.
    sid = (work / "session.txt").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"sess_[\w-]+", sid):
        return {}
    journals = list((home / "sessions").glob("*/" + sid + "/messages.jsonl"))
    if len(journals) != 1:
        return {}
    receipts = []
    with journals[0].open(encoding="utf-8") as stream:
        for line in stream:
            event = json.loads(line).get("payload", {})
            if event.get("type") == "session_start" and event.get("steeringDocuments"):
                raise RuntimeError("Unexpected steering loaded in isolated Kiro session")
            if event.get("type") == "usage_summary" and event.get("status") == "success":
                receipts.extend(event.get("promptTurnSummaries") or [])
    if len(receipts) == 1 and receipts[0].get("unit") == "credit":
        value = receipts[0].get("usage")
        if isinstance(value, (int, float)) and value >= 0:
            return {"credits": value}
    return {}


def run_kiro(model, effort, prompt, cwd):
    if not shutil.which("kiro-cli"):
        raise RuntimeError("Kiro CLI is unavailable")
    root = Path(cwd).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        # KIRO_HOME owns agents, steering and sessions. The OS user profile
        # still locates the CLI login. Replacing USERPROFILE breaks ACP startup.
        home = folder / "kiro-home"
        agent = home / "agents" / "playbook_eval.md"
        agent.parent.mkdir(parents=True)
        agent.write_text(KIRO_AGENT, encoding="utf-8")
        env = dict(os.environ, KIRO_HOME=str(home))
        work = folder / "driver"
        inbox = work / "in"
        inbox.mkdir(parents=True)
        (work / "policy.json").write_text('{"default":"reject"}', encoding="utf-8")
        (inbox / "001.txt").write_text(prompt, encoding="utf-8")
        driver = [sys.executable, "-I", "-X", "utf8", str(DRIVER)]
        args = [*driver, "run", "--work", str(work), "--cwd", str(root),
                "--mode", "playbook_eval", "--model", model, "--effort", effort,
                "--startup-timeout", "75", "--turn-timeout", "240", "--total-timeout", "360"]
        proc = subprocess.Popen(args, cwd=root, env=env, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        try:
            wait = subprocess.run([*driver, "wait", "--work", str(work), "--turn", "1",
                                   "--timeout", "355"], cwd=root, env=env,
                                  capture_output=True, timeout=365)
        finally:
            (inbox / "stop").touch()
            try:
                rc = proc.wait(timeout=90)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
                raise RuntimeError("Kiro driver did not stop in time")
        if rc or wait.returncode:
            failure = work / "FAILED"
            reason = failure.read_text(encoding="utf-8") if failure.exists() else "no completed turn"
            raise RuntimeError("Kiro failed: " + reason[:350])
        events = (work / "events.log").read_text(encoding="utf-8")
        if re.search(r"^\S+ (?:TOOL |PERMISSION )", events, re.MULTILINE):
            raise RuntimeError("Kiro attempted a tool call during a tool-free test")
        stop = (work / "out" / "001.done").read_text(encoding="utf-8")
        if stop != "end_turn":
            raise RuntimeError("Kiro ended without a complete answer: " + stop)
        output = (work / "out" / "001.txt").read_text(encoding="utf-8")
        answer = output.rsplit("[end of turn: end_turn]", 1)[0].strip()
        if not answer:
            raise RuntimeError("Kiro returned an empty answer")
        return {"answer": answer, "usage": kiro_usage(home, work)}


def run(provider, model, effort, prompt, cwd):
    """Run one turn inside the caller's new, empty, disposable workspace."""
    if any(Path(cwd).iterdir()):
        raise ValueError("Model runner requires an empty workspace")
    if not model or not effort:
        raise ValueError("Model and effort must both be set")
    if provider == "claude":
        return run_claude(model, effort, prompt, cwd)
    if provider == "kiro":
        return run_kiro(model, effort, prompt, cwd)
    raise ValueError("Unsupported provider: " + provider)
