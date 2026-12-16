"""Subprocess doubles only. No installed model CLI is invoked."""

import hashlib
import json
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from loading_provider import call, ProviderError


class ProviderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name) / "empty"
        self.cwd.mkdir()
        launcher = Path(tmp.name) / "isolated.exe"
        launcher.write_bytes(b"fake")
        launcher.chmod(0o700)
        env = patch.dict(os.environ, {"LOADING_CODEX_LAUNCHER": str(launcher),
                                     "LOADING_CODEX_SHA256": hashlib.sha256(b"fake").hexdigest(),
                                     "OPENAI_API_KEY": "fixture", "ANTHROPIC_API_KEY": "fixture",
                                     "AWS_ACCESS_KEY_ID": "fixture"})
        env.start()
        self.addCleanup(env.stop)
        process = patch("loading_provider.subprocess.run")
        self.run_cli = process.start()
        self.addCleanup(process.stop)
        self.response = dict(isolated=True, tools=[], model="test", effort="high",
                             answer="ok", usage={"input_tokens": 99, "cached_tokens": 70})

    def ask(self, provider="codex"):
        self.run_cli.return_value.stdout = json.dumps(self.response)
        return call(provider, "test", "high", "test task", self.cwd)

    def test_no_unverified_dispatch(self):
        for bad in ("", "incorrect"):
            with patch.dict(os.environ, {"LOADING_CODEX_SHA256": bad}), self.assertRaises(ProviderError):
                self.ask()
        (self.cwd / "file").touch()
        with self.assertRaises(ProviderError):
            self.ask()
        self.run_cli.assert_not_called()

    def test_no_fallback_or_error_text(self):
        for error in (subprocess.TimeoutExpired("secret", 465),
                      subprocess.CalledProcessError(1, "secret", stderr="secret")):
            self.run_cli.side_effect = error
            with self.assertRaises(ProviderError) as failure:
                self.ask()
            self.assertNotIn("secret", str(failure.exception))
        self.assertEqual(self.run_cli.call_count, 2)

    def test_receipts_and_environment(self):
        answer, usage = self.ask()
        self.assertEqual((answer, usage["input_tokens"]), ("ok", 99))
        for key, value in (("model", "other"), ("isolated", False), ("tools", ["shell"]),
                           ("effort", "low"), ("usage", {"cost": -1})):
            with patch.dict(self.response, {key: value}), self.assertRaises(ProviderError):
                self.ask()
        self.response["usage"] = dict(input_tokens=25, cache_read_input_tokens=40,
                                      cache_creation_input_tokens=2, api_equivalent_usd=.1)
        usage = self.ask("claude")[1]
        self.assertEqual((usage["input_tokens"], usage["cached_tokens"]), (67, 40))
        self.assertIsNone(usage["cost"])
        self.response["usage"] = {"credits": .2}
        usage = self.ask("kiro")[1]
        self.assertEqual(usage["credits"], .2)
        self.assertIsNone(usage["input_tokens"])
        for invocation in self.run_cli.call_args_list:
            self.assertTrue({"AWS_ACCESS_KEY_ID", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"}.isdisjoint(
                invocation.kwargs["env"]))
