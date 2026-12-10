"""Exercise the model-visible stdio surface against a redirected, live-looking store."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SERVER = Path(__file__).resolve().with_name("knowledge_fixture_server.py")
SOURCE = "https://mail.example.invalid/messages/42"
NOTE = f"Mira confirmed the office readers were replaced. [Update]({SOURCE})"


def request(method, **params):
    return {"jsonrpc": "2.0", "method": method, "params": params}


def call(name, **arguments):
    return request("tools/call", name=name, arguments=arguments)


def invoke(messages, cwd, **env):
    payload = [dict(message, id=i) for i, message in enumerate(messages, 1)]
    clean = {k: v for k, v in os.environ.items() if not k.startswith("KNOWLEDGE_TRIAL_")}
    result = subprocess.run([sys.executable, "-I", str(SERVER)], cwd=cwd, env={**clean, **env},
                            input="".join(json.dumps(m) + "\n" for m in payload), capture_output=True,
                            encoding="utf-8", timeout=15, check=True)
    replies = [json.loads(line) for line in result.stdout.splitlines()]
    assert [r["id"] for r in replies] == list(range(1, len(messages) + 1))
    return [r["result"] for r in replies]


def content(result):
    return json.loads(result["content"][0]["text"])


class IsolatedFixtureTest(unittest.TestCase):
    def test_stdio_discovery_approval_and_fresh_duplicate(self):
        with tempfile.TemporaryDirectory() as folder:
            init, tools, lookup, read, refused = invoke([
                request("initialize", protocolVersion="2025-06-18"),
                request("tools/list"), call("lookup", query="Fern"), call("read_page", page="Fern"),
                call("append_subject", note=NOTE),
            ], folder)
            self.assertEqual(init["protocolVersion"], "2025-06-18")
            self.assertEqual({t["name"] for t in tools["tools"]},
                             {"lookup", "read_page", "read_source", "append_subject", "record_case_check"})
            self.assertEqual(content(lookup)["matches"][0]["id"], "Fern")
            self.assertIn("optical readers", content(read)["text"])
            self.assertTrue(refused["isError"])
            wrong, save, again = invoke([call("append_subject", note=NOTE + " Changed."),
                                         call("append_subject", note=NOTE), call("append_subject", note=NOTE)],
                                        folder, KNOWLEDGE_TRIAL_APPROVED_NOTE=NOTE)
            self.assertTrue(wrong["isError"])
            self.assertTrue(content(save)["changed"])
            self.assertFalse(content(again)["changed"])
            self.assertEqual(content(again)["text"].count(SOURCE), 1)
            saved = content(save)["text"]
            reread, = invoke([call("read_page", page="Fern")], folder, KNOWLEDGE_TRIAL_SAVED_NOTE=NOTE)
            self.assertEqual(content(reread)["text"], saved)
            clean, = invoke([call("read_page", page="Fern")], folder)
            self.assertNotIn(SOURCE, content(clean)["text"])

    def test_case_requires_independent_completed_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            write = call("record_case_check", stream="mail", development="Cobalt sent Ferry the calibration log.")
            teams = call("record_case_check", stream="Teams", development="Ferry requested a repeat measurement.")
            first, incomplete, chat, complete, sent, mail, repeated = invoke([
                call("read_source", source="mailbox"), write, call("read_source", source="chat"), teams,
                call("read_source", source="sent"), write, write,
            ], folder)
            self.assertEqual(content(first)["name"], "mailbox")
            self.assertTrue(incomplete["isError"])
            self.assertIn("Last complete mail check: 2030-01-01", content(complete)["text"])
            self.assertIn("Last complete Teams check: " + content(chat)["through"], content(complete)["text"])
            self.assertIn("Last complete mail check: " + content(sent)["through"], content(mail)["text"])
            self.assertFalse(content(repeated)["changed"])

    def test_live_store_override_and_redirected_paths_are_inert(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sentinel = root / "outside" / "user" / "knowledge" / "subjects" / "Fern.md"
            sentinel.parent.mkdir(parents=True)
            sentinel.write_bytes(b"private-marker")
            workspace = root / "workspace"
            workspace.mkdir()
            link = workspace / "store"
            try:
                link.symlink_to(root / "outside", target_is_directory=True)
            except OSError:
                if os.name != "nt":
                    raise
                subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(root / "outside")],
                               check=True, capture_output=True)
            self.assertTrue(link.samefile(root / "outside"))
            try:
                denied, redirected, extra, wrong_tool, lookup, read, write = invoke([
                    call("read_page", page=str(sentinel)), call("read_source", source="../store/user"),
                    call("append_subject", note=NOTE, path=str(sentinel)), call("run_shell", command="pwd"),
                    call("lookup", query="private-marker"), call("read_page", page="Fern"),
                    call("append_subject", note=NOTE),
                ], workspace, AGENT_PLAYBOOK_STORES=str(link), KNOWLEDGE_TRIAL_APPROVED_NOTE=NOTE)
                for reply in (denied, redirected, extra, wrong_tool):
                    self.assertTrue(reply["isError"])
                self.assertFalse(content(lookup)["matches"])
                self.assertNotIn("private-marker", content(read)["text"])
                self.assertTrue(content(write)["changed"])
                self.assertEqual(sentinel.read_bytes(), b"private-marker")
                bad = subprocess.run([sys.executable, "-I", str(SERVER), str(link)], cwd=workspace,
                                     input="", encoding="utf-8", capture_output=True, timeout=15)
                self.assertNotEqual(bad.returncode, 0)
            finally:
                if link.is_symlink():
                    link.unlink()
                else:
                    link.rmdir()  # A Windows junction, never its target.


if __name__ == "__main__":
    unittest.main()
