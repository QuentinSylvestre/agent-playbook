"""Exercise named-store recall from fresh processes and the Claude startup delivery boundary."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parent
ENGINE = SCRIPTS.parents[3]


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class RecallTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.personal = self.root / "first"
        self.org = self.root / "second"
        self.pointer = self.root / "config"
        self.work = self.root / "workspace-a"
        self.private = self.root / "workspace-b"
        for directory in (self.personal, self.org):
            (directory / ".git").mkdir(parents=True)
        for directory in (self.work, self.private):
            directory.mkdir()
        write(self.pointer, "stores=%s\nstore.Example=%s\n" % (self.personal, self.org))
        env = patch.dict(os.environ, {"AGENT_PLAYBOOK_CONFIG": str(self.pointer)})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("AGENT_PLAYBOOK_STORES", None)
        spec = importlib.util.spec_from_file_location("resolver", SCRIPTS / "store-resolver.py")
        resolver = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(resolver)
        for store, workspace in ((self.personal / "alpha-123abc", self.private),
                                 (self.org / "beta-456def", self.work)):
            write(store / "STORE", resolver.store_text(resolver.identity(str(workspace)).path))
        self.add_memory(self.personal / "alpha-123abc", "Retry billing", "Use an idempotency key")
        self.add_memory(self.org / "beta-456def", "Corpus batching", "Wait for the flush marker")
        self.add_memory(self.personal / "user", "Approved convention", "Verify the correction")
        write(self.org / "user/memory/topics/recovery.md", "## Pattern\n### Bounded retries\nWatch the queue\n")

    @staticmethod
    def add_memory(base, heading, body):
        write(base / "memory/MEMORY.md", "## Pattern\n### %s\n%s\n" % (heading, body))

    def recall(self, cwd, *args):
        return subprocess.run([sys.executable, "-I", str(SCRIPTS / "recall-memory.py"), *args],
                              cwd=cwd, capture_output=True, text=True)

    def test_both_directions_and_common(self):
        for cwd, query, source, workspace in (
                (self.work, "idempotency key", "Personal", "alpha-123abc"),
                (self.private, "flush marker", "Example", "beta-456def"),
                (self.work, "verify correction", "Personal", "user"),
                (self.private, "retries queue", "Example", "topics")):
            with self.subTest(query=query):
                result = self.recall(cwd, query)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(source + " |", result.stdout)
                self.assertIn(workspace, result.stdout)
                self.assertIn(":2 |", result.stdout)
                self.assertIn("1 of 1", result.stdout)

    def test_incomplete_coverage_and_explicit_override(self):
        write(self.pointer, self.pointer.read_text() + "store.Offline=%s\n" % (self.root / "absent"))
        result = self.recall(self.private, "flush marker")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Offline", result.stderr)
        self.assertIn("Corpus batching", result.stdout)
        with patch.dict(os.environ, {"AGENT_PLAYBOOK_STORES": str(self.personal)}):
            result = self.recall(self.private, "flush marker")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("0 of 0", result.stdout)

    def test_unicode_heading_survives_a_legacy_output_encoding(self):
        self.add_memory(self.personal / "user", "Review → approval", "Record the transition")
        # Reproduce a Windows pipe on every platform. Isolated mode ignores PYTHONIOENCODING.
        result = subprocess.run([sys.executable, str(SCRIPTS / "recall-memory.py"), "transition"],
                                cwd=self.private, env=dict(os.environ, PYTHONIOENCODING="cp1252"),
                                capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Review → approval", result.stdout)

    def test_subject_and_case_discovery_from_unrelated_workspace(self):
        knowledge = self.org / "user/knowledge"
        subject = knowledge / "subjects/Workbench.md"
        case = knowledge / "cases/supplier-followup/Case.md"
        write(subject, "# Workbench\nSee the workspace's release notes.\n")
        self.add_memory(self.personal / "user", "Workbench preference", "Retain the old UI")
        write(case, "# Northwind supplier review\nAwaiting approval for the inventory script.\n")
        write(case.with_name("Notes.md"), "# Notes\nAn unrelated invoice\n")
        for query, label, page in (("workbench", "subject", subject), ("northwind script", "case", case)):
            hit = self.recall(self.private, "--limit", "1", query)
            self.assertEqual(hit.returncode, 0, hit.stderr)
            self.assertIn("Example | %s | %s:1 |" % (label, page.resolve()), hit.stdout)
        self.assertIn("0 of 0", self.recall(self.private, "unrelated invoice").stdout)

    def test_redirected_case_does_not_publish_an_external_result(self):
        outside = self.root / "external-case"
        write(outside / "Case.md", "# External results\n")
        alias = self.org / "user/knowledge/cases/shortcut"
        alias.parent.mkdir(parents=True)
        try:
            alias.symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            if os.name != "nt":
                raise
            linked = subprocess.run(["cmd", "/c", "mklink", "/J", str(alias), str(outside)],
                                    capture_output=True)
            if linked.returncode:
                self.skipTest("directory links unavailable: %s" % exc)
        self.addCleanup(os.rmdir if os.name == "nt" else os.unlink, alias)
        result = self.recall(self.private, "external results")
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("0 of 0", result.stdout)
        self.assertIn("redirected", result.stderr)

    def test_project_delivery_and_conflicted_owner(self):
        hook_path = ENGINE / "providers/claude/memory-load-hook.py"
        spec = importlib.util.spec_from_file_location("startup_hook", hook_path)
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        helpers = hook.load_helpers(str(ENGINE))
        config = self.root / "engine"
        self.add_memory(config, "Common startup", "Check type labels")
        def startup():
            return hook.build(str(self.work), str(config), helpers=helpers, rules_dir=str(self.root / "rules"),
                              deadline=time.monotonic() + 2)
        two_roots = startup()
        with patch.dict(os.environ, {"AGENT_PLAYBOOK_STORES": str(self.org)}):
            self.assertEqual(two_roots, startup())
        self.assertIn("Wait for the flush marker", two_roots)
        self.assertNotIn("Use an idempotency key", two_roots)
        write(self.org / ".git/MERGE_HEAD", "fixture\n")
        during_merge = startup()
        self.assertIn("Corpus batching", during_merge)
        self.assertNotIn("Wait for the flush marker", during_merge)
        self.assertIn("merge in progress", during_merge)


if __name__ == "__main__":
    unittest.main()
