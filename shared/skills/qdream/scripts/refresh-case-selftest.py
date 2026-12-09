"""Verify tracked-case updates against isolated configured stores."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).with_name("refresh-case.py")
BASE = """# Example
<!-- tracked-case -->
Last complete mail check: never
<!-- position:start -->
Review pending.
<!-- position:end -->
## Chronology
<!-- events -->
"""


class CaseRefreshTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = self.root / "store"
        (self.store / ".git").mkdir(parents=True)
        self.case = self.store / "user/knowledge/cases/fixture/Case.md"
        self.case.parent.mkdir(parents=True)
        self.case.write_bytes(BASE.encode())
        self.initial = self.digest()
        self.first = {"key": "one", "source": "message:1", "text": "First verified event."}
        self.second = {"key": "two", "source": "message:2", "text": "Second verified event."}

    def digest(self):
        return hashlib.sha256(self.case.read_bytes()).hexdigest()

    def run_update(self, events, expected=None, through="2026-01-01T01:00:00Z",
                   complete=True, position="One finding.", case=None):
        fd, name = tempfile.mkstemp(dir=self.root)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(dict(events=events, position=position, complete=complete, checked_through=through), stream)
        return subprocess.run([sys.executable, "-I", str(SCRIPT), "--case", str(case or self.case),
                               "--expected", expected or self.initial, "--update", name],
                              env=dict(os.environ, AGENT_PLAYBOOK_STORES=str(self.store)),
                              capture_output=True, text=True)

    def test_replay_overlap_and_watermark(self):
        first = self.run_update([self.first, self.first])
        self.assertEqual(first.returncode, 0, first.stderr)
        saved = self.digest()
        self.assertEqual(self.run_update([self.first]).returncode, 0)  # exact stale replay
        self.assertEqual(self.digest(), saved)
        update = self.run_update([dict(self.first, key="regrouped", text="Rephrased."), self.second],
                                 expected=saved, through="2026-01-02T00:00:00Z")
        self.assertEqual(update.returncode, 0, update.stderr)
        page = self.case.read_text()
        self.assertEqual(page.count("verified event."), 2)
        self.assertIn("Last complete mail check: 2026-01-02T00:00:00Z", page)
        result = self.run_update([], expected=self.digest(), through="2026-01-03T00:00:00Z", position="No evidence")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("No evidence", self.case.read_text())
        self.assertIn("Last complete mail check: 2026-01-03T00:00:00Z", self.case.read_text())

    def test_ambiguous_key_does_not_drop_source_or_advance_watermark(self):
        self.assertEqual(self.run_update([self.first]).returncode, 0)
        before = self.digest()
        collision = dict(self.second, key=self.first["key"])
        result = self.run_update([collision], expected=before, through="2026-01-02T00:00:00Z")
        self.assertEqual(result.returncode, 2)
        self.assertIn("different source", result.stderr)
        self.assertEqual(self.digest(), before)
        result = self.run_update([self.second], expected=before, through="2026-01-02T00:00:00Z")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.case.read_text().count("Second verified event."), 1)

    @unittest.skipUnless(os.name == "nt", "Windows DACL")
    def test_file_specific_dacl_survives_refresh(self):
        account = subprocess.check_output(["whoami"], text=True).strip()
        def acl():
            output = self.root / "acl.txt"
            subprocess.run(["icacls", str(self.case), "/save", str(output)], capture_output=True, check=True)
            return output.read_bytes()
        for inherit, event in (("e", self.first), ("r", self.second)):
            with self.subTest(inheritance=inherit):
                subprocess.run(["icacls", str(self.case), "/grant:r", account + ":(F)", "/inheritance:" + inherit],
                               capture_output=True, check=True)
                before = acl()
                result = self.run_update([event], expected=self.digest())
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(acl(), before)

    @unittest.skipUnless(os.name == "posix" and hasattr(os, "setxattr"), "POSIX xattrs")
    def test_posix_security_survives_refresh(self):
        self.case.chmod(0o640)
        os.setxattr(self.case, "user.pilot", b"private fixture")
        if sys.platform.startswith("linux"):
            # A named-user ACL changes who can read a file even when mode bits match.
            undefined = 0xffffffff
            rules = [(1, 6, undefined), (2, 4, 65534), (4, 0, undefined),
                     (16, 4, undefined), (32, 0, undefined)]
            acl = struct.pack("<I", 2) + b"".join(struct.pack("<HHI", *rule) for rule in rules)
            os.setxattr(self.case, "system.posix_acl_access", acl)
        before = self.case.stat()
        result = self.run_update([self.first])
        self.assertEqual(result.returncode, 0, result.stderr)
        after = self.case.stat()
        self.assertEqual((before.st_uid, before.st_gid, before.st_mode), (after.st_uid, after.st_gid, after.st_mode))
        self.assertEqual(os.getxattr(self.case, "user.pilot"), b"private fixture")
        if sys.platform.startswith("linux"):
            self.assertEqual(os.getxattr(self.case, "system.posix_acl_access"), acl)

    def test_security_copy_failure_leaves_original(self):
        def load(path):
            spec = importlib.util.spec_from_file_location(path.stem, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
        writer = load(SCRIPT)
        resolver = load(SCRIPT.with_name("store-resolver.py"))
        update = dict(events=[self.first], complete=True, checked_through="2026-01-01T01:00:00Z")
        method = "protect_windows_temp" if os.name == "nt" else "copy_posix_security"
        with patch.dict(os.environ, AGENT_PLAYBOOK_STORES=str(self.store)), \
                patch.object(writer, method, side_effect=PermissionError("cannot preserve access")), \
                self.assertRaises(PermissionError):
            writer.refresh(resolver, self.case, self.initial, update)
        self.assertEqual(self.digest(), self.initial)
        self.assertEqual(list(self.case.parent.glob(".case-*.tmp")), [])

    def test_concurrent_writers_reconcile(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.run_update, ([self.first], [self.second])))
        self.assertEqual(sorted(r.returncode for r in results), [0, 2], results)
        self.assertIn("changed since read", next(r.stderr for r in results if r.returncode))
        retried = self.run_update([self.first, self.second], expected=self.digest())
        self.assertEqual(retried.returncode, 0, retried.stderr)
        self.assertEqual(self.case.read_text().count("verified event."), 2)

    def test_failed_scan_and_invalid_update_leave_all_bytes(self):
        for kwargs in (dict(events=[self.first], complete=False), dict(events=[self.first], through="yesterday"),
                       dict(events=[self.first, dict(self.second, text="<!-- events -->")])):
            with self.subTest(kwargs=kwargs):
                self.assertEqual(self.run_update(**kwargs).returncode, 2)
                self.assertEqual(self.digest(), self.initial)

    def test_authorization_and_destination_boundaries(self):
        for other in (self.root / "external/Case.md", self.store / "user/memory/Case.md",
                      self.store / "user/knowledge/subjects/subject/Case.md"):
            other.parent.mkdir(parents=True)
            other.write_bytes(BASE.encode())
            self.assertEqual(self.run_update([self.first], case=other).returncode, 2)
            self.assertEqual(other.read_bytes(), BASE.encode())
        self.case.write_text(BASE.replace("<!-- tracked-case -->", ""), encoding="utf-8")
        original = self.digest()
        self.assertEqual(self.run_update([self.first], expected=original).returncode, 2)
        self.assertEqual(self.digest(), original)

    def test_redirected_case_refused(self):
        external = self.root / "alias-target.md"
        self.case.rename(external)
        try:
            self.case.symlink_to(external)
        except OSError as exc:
            self.skipTest("symlink creation unavailable: %s" % exc)
        self.assertEqual(self.run_update([self.first]).returncode, 2)
        self.assertEqual(external.read_bytes(), BASE.encode())


if __name__ == "__main__":
    unittest.main()
