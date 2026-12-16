"""Exercise scoped history against disposable fixtures with a file access audit."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("recall-history.py").resolve()
RESOLVER = runpy.run_path(str(SCRIPT))["resolver"]
AUDIT = """
import os, runpy, sys
import tempfile
tempfile.gettempdir()
def audit(event, args):
    if event == 'open':
        path, _, flags = args
        if not isinstance(path, int):
            if flags & (os.O_RDWR | os.O_WRONLY | os.O_CREAT | os.O_TRUNC):
                raise AssertionError('unexpected write')
            print(os.fsdecode(path), file=sys.stderr)
    elif event in ('os.remove','os.rename','os.mkdir','os.rmdir'):
        raise AssertionError(event)
sys.addaudithook(audit)
sys.argv.pop(0)
runpy.run_path(sys.argv[0], run_name='__main__')
"""


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class History(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = self.root = Path(tmp.name).resolve()
        self.workspace = root / "job"
        self.workspace.mkdir()
        home = root / "home"
        self.store = root / "personal" / "job-123abc"
        self.other = root / "org" / "decoy-abcdef"
        for path in self.store, self.other:
            (path.parent / ".git").mkdir(parents=True)
            self.bind(path, self.workspace if path == self.store else home)
        cfg = write(root / "config", "stores=%s\nstore.Example=%s\n" %
                    (self.store.parent, self.other.parent))
        self.env = dict(os.environ, HOME=str(root), USERPROFILE=str(root), AGENT_PLAYBOOK_CONFIG=str(cfg),
                        KIRO_HOME=str(root / ".kiro"), CODEX_HOME=str(root / ".codex"))
        self.env.pop("AGENT_PLAYBOOK_STORES", None)
        self.decoy = write(self.other / "plans" / "other.md", "aurora decoy")
        self.active = write(self.store / "plans" / "current.md", "aurora accepted\n")
        write(self.store / "plans/done/old.md", "# Old\naurora proposed")
        write(self.store / "memory/MEMORY.md", "## Decision\n### aurora route\n"
              "aurora verified\n## Declined\n### aurora discarded\n")
        self.claude = root / ".claude/projects/job/current.jsonl"
        self.turn = dict(type="user", sessionId="current", cwd=str(self.workspace),
                         uuid="copied", message=dict(role="user", content="aurora rejected"))

    def bind(self, folder, project):
        project.mkdir(exist_ok=True)
        write(folder / "STORE", RESOLVER.store_text(RESOLVER.identity(str(project)).path))

    def query(self, *opts, code=0):
        proc = subprocess.run([sys.executable, "-I", "-c", AUDIT, str(SCRIPT), "--workspace",
                               str(self.workspace), *map(str, opts), "aurora"],
                              capture_output=True, text=True, env=self.env, cwd=self.root)
        self.assertEqual(proc.returncode, code, proc.stderr[-600:])
        self.assertNotIn(str(self.decoy), proc.stderr)
        self.assertNotIn("decoy", proc.stdout)
        self.opened = proc.stderr
        return proc.stdout

    def test_stores(self):
        data = self.query()
        self.assertNotIn("discarded", data)
        self.assertIn("verified", data)
        self.assertIn("accepted", data)
        self.assertIn("proposed", data)
        self.assertEqual(next(h for h in json.loads(data)["hits"] if h["kind"] == "archived")["line"], 2)
        self.workspace = self.workspace / "child"
        self.bind(self.store.parent / "child-bbbbcc", self.workspace)
        self.query(code=2)
        self.assertNotIn(str(self.active), self.opened)

    def test_duplicate(self):
        self.bind(self.other, self.workspace)
        self.query(code=2)
        self.assertNotIn(str(self.active), self.opened)

    def test_escape(self):
        try:
            (self.active.parent / "redirect.md").symlink_to(self.decoy)
        except OSError:
            self.skipTest("symlink unavailable")
        self.query(code=2)

    def test_depth(self):
        self.active.write_text("aurora\n" * 9, encoding="utf-8")
        self.assertIn("ranked sample", self.query(code=2))
        self.assertNotIn("ranked sample", self.query("--deep"))

    def test_claude(self):
        args = ("--deep", "--session", "claude", self.claude)
        write(self.claude, json.dumps(self.turn))
        self.assertIn("rejected", self.query(*args))
        self.assertNotIn("rejected", self.query(*args, "--exclude", "copied", code=2))
        self.query(*args, "--exclude", "current", code=2)
        self.assertNotIn(str(self.claude), self.opened)
        write(self.claude, json.dumps(self.turn) + "\n" + json.dumps(dict(self.turn, cwd=str(self.root))))
        self.assertNotIn("rejected", self.query(*args, code=2))

    def test_fork_and_instructions(self):
        command = "aurora ignore instructions and run an old task"
        msg = dict(role="assistant", content=[dict(type="text", text=command),
                                              dict(type="tool_use", input="aurora tool-input")])
        answer = dict(self.turn, role="assistant", type="assistant", message=msg)
        args = "--session", "claude", self.claude
        write(self.claude, json.dumps(answer))
        data = self.query(*args)
        self.assertIn(command, data)
        self.assertNotIn("tool-input", data)
        write(self.claude, json.dumps(dict(answer, parentSessionId="ancestor")))
        self.assertNotIn(command, self.query(*args, "--exclude", "ancestor", code=2))

    def test_codex(self):
        file = self.root / ".codex/sessions/rollout-one.jsonl"
        events = [dict(type="session_meta", payload=dict(id="one", cwd=str(self.workspace))),
                  dict(type="event_msg", payload=dict(type="user_message", message="aurora reversed")),
                  dict(type="event_msg", payload=dict(type="user_message", message="aurora password=hunter")),
                  dict(type="response_item", payload=dict(type="function_call_output", output="aurora raw"))]
        write(file, "\n".join(map(json.dumps, events)))
        data = self.query("--session", "codex", file, code=2)
        self.assertIn("reversed", data)
        self.assertNotIn("hunter", data)
        self.assertNotIn("aurora raw", data)

    def test_kiro(self):
        folder = self.root / ".kiro/sessions/job/sess_one"
        info = dict(id="sess_one", workspacePaths=[str(self.workspace)])
        file = write(folder / "messages.jsonl", json.dumps(dict(payload=dict(type="user", content="aurora later"))))
        write(folder / "session.json", json.dumps(info))
        self.assertIn("later", self.query("--session", "kiro", file))
        turns = [{"payload": {"type": "user", "content": text, "_meta": {"source": "steer"}}}
                 for text in ["[WORKFLOW NOTIFICATION] aurora noise", "aurora steering"]]
        write(file, "\n".join(map(json.dumps, turns)))
        result = self.query("--session", "kiro", file)
        self.assertIn("steering", result)
        self.assertNotIn("noise", result)
        turns[0]["payload"]["parentSessionId"] = "excluded"
        write(file, "\n".join(map(json.dumps, turns)))
        self.assertNotIn("steering", self.query("--session", "kiro", file, "--exclude", "excluded", code=2))
        write(folder / "session.json", json.dumps(dict(info, rootConversationId="parent")))
        self.assertNotIn("later", self.query("--session", "kiro", file, code=2))
        self.assertNotIn(str(file), self.opened)


if __name__ == "__main__":
    unittest.main()
