"""Exercise workspace moves on disposable local Git repositories."""
import argparse
import contextlib
import io
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location("migrate_store", Path(__file__).with_name("migrate_store.py"))
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


class StoreMove(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.personal, self.org, self.ws, self.second = [self.root / n for n in ("personal", "org", "one", "two")]
        for root in (self.personal, self.org, self.ws, self.second):
            subprocess.run(["git", "init", "-q", str(root)], check=True)
        for root in (self.ws, self.second):
            subprocess.run(["git", "-C", str(root), "remote", "add", "origin", "https://example.org/demo.git"], check=True)
        pointer = self.root / "config"
        pointer.write_text("stores=%s\nstore.Organization=%s\n" % (self.personal, self.org), encoding="utf-8")
        for key, value in (("AGENT_PLAYBOOK_STORES", ""), ("AGENT_PLAYBOOK_CONFIG", str(pointer))):
            if key in os.environ:
                self.addCleanup(os.environ.__setitem__, key, os.environ[key])
            else:
                self.addCleanup(os.environ.pop, key, None)
            os.environ[key] = value
        patch = mock.patch.dict(migration.resolver._TEST, {"home": str(self.root / "fixture-home"),
                                                            "temp": [], "downloads": []})
        patch.start()
        self.addCleanup(patch.stop)
        result = migration.resolver.find_or_create(self.ws, home="Personal")
        self.assertEqual(result.status, "created", result.reason)
        self.src = result.path
        self.dst = self.org / self.src.name
        self.mem = self.src / "memory" / "MEMORY.md"
        self.mem.parent.mkdir()
        self.mem.write_text("A synthetic lesson.\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.personal), "add", "--", self.src.name], check=True)
        self.token = ""

    def run_action(self, action, checkouts=()):
        args = argparse.Namespace(action=action, source="Personal", to="Organization", store=self.src.name,
                                  expect=self.token, checkout=checkouts)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            migration.run(args)
        if action == "preview":
            self.token = json.loads(output.getvalue())["expect"]
        return output.getvalue()

    def wire(self, checkout):
        steering = checkout / ".kiro/steering"
        steering.mkdir(parents=True)
        (steering / "__store__.md").write_text(sorted(migration.generated_pointer(self.src))[0], encoding="utf-8")
        link = steering / "__store_memory__.md"
        try:
            link.symlink_to(self.mem)
        except OSError as exc:
            self.skipTest("symlink capability unavailable: %s" % exc)
        return steering, link

    def test_cutover_reopen_and_rollback_two_checkouts(self):
        steering, link = self.wire(self.ws)
        other, second_link = self.wire(self.second)
        self.run_action("preview", [self.ws])
        self.assertTrue(self.src.exists())
        self.assertFalse(self.dst.exists())
        self.run_action("apply", [self.ws])
        self.run_action("apply", [self.ws])
        self.assertEqual(migration.resolver.find(self.second).path, self.dst)
        self.assertEqual(link.read_text(), "A synthetic lesson.\n")
        self.assertFalse(second_link.exists())
        self.run_action("repair", [self.second])
        for s, lnk in ((steering, link), (other, second_link)):
            self.assertIn((s / "__store__.md").read_text(encoding="utf-8"), migration.generated_pointer(self.dst))
            self.assertTrue(lnk.samefile(self.dst / "memory/MEMORY.md"))
        self.run_action("rollback", [self.ws, self.second])
        self.run_action("rollback", [self.ws, self.second])
        self.assertEqual(migration.resolver.find(self.ws).path, self.src)
        self.assertTrue(second_link.samefile(self.mem))
        self.assertFalse(self.dst.exists())
        self.run_action("preview", [self.ws, self.second])
        self.run_action("apply", [self.ws, self.second])
        self.assertTrue(link.samefile(self.dst / "memory/MEMORY.md"))

    def test_rollback_can_resume_between_restoring_and_withdrawing(self):
        self.run_action("preview")
        self.run_action("apply")
        rename = Path.rename
        def interrupt(path, target):
            result = rename(path, target)
            if target == self.src:
                raise InterruptedError("simulated termination after source restoration")
            return result
        with mock.patch.object(Path, "rename", interrupt), self.assertRaises(InterruptedError):
            self.run_action("rollback")
        self.assertEqual(migration.resolver.find(self.ws).status, "failed")
        self.run_action("rollback")
        self.assertEqual(migration.resolver.find(self.ws).path, self.src)

    def test_recovery_after_publish_and_later_write(self):
        self.run_action("preview")
        rename = Path.rename
        def interrupt(path, target):
            result = rename(path, target)
            if target == self.dst:
                raise InterruptedError("simulated termination after destination publication")
            return result
        with mock.patch.object(Path, "rename", interrupt), self.assertRaises(InterruptedError):
            self.run_action("apply")
        self.assertEqual(migration.resolver.find(self.ws).status, "failed")
        self.run_action("apply")
        (self.dst / "memory/MEMORY.md").write_text("later work")
        with self.assertRaisesRegex(ValueError, "destination changed"):
            self.run_action("rollback")
        self.assertEqual(migration.resolver.find(self.ws).path, self.dst)
        self.assertEqual((self.dst / "memory/MEMORY.md").read_text(), "later work")

    def test_changed_manifest_and_hand_edited_pointer(self):
        self.run_action("preview")
        (self.src / "untracked.txt").write_text("excluded")
        with self.assertRaisesRegex(ValueError, "untracked"):
            self.run_action("apply")
        (self.src / "untracked.txt").unlink()
        self.mem.write_text("modified tracked file")
        with self.assertRaisesRegex(ValueError, "manifest changed"):
            self.run_action("apply")
        steering = self.ws / ".kiro/steering"
        steering.mkdir(parents=True)
        (steering / "__store__.md").write_text("hand authored")
        with self.assertRaisesRegex(ValueError, "preserving it"):
            self.run_action("preview", [self.ws])
        self.assertFalse(self.dst.exists())

    def test_duplicate_identity_before_cutover_and_after_resume(self):
        self.run_action("preview")
        duplicate = self.personal / "other-name"
        duplicate.mkdir()
        marker = duplicate / "STORE"
        marker.write_bytes((self.src / "STORE").read_bytes())
        for action in ("preview", "apply"):
            with self.assertRaisesRegex(ValueError, "duplicate"):
                self.run_action(action)
        self.assertFalse(self.dst.exists())
        marker.unlink()
        duplicate.rmdir()
        self.run_action("apply")
        twin = self.org / "second-claim"
        twin.mkdir()
        (twin / "STORE").write_bytes((self.dst / "STORE").read_bytes())
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.run_action("apply")
        (twin / "STORE").unlink()
        twin.rmdir()
        (self.dst / "STORE").write_text("remote example.org/other\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "identity differs"):
            self.run_action("apply")


if __name__ == "__main__":
    unittest.main()
