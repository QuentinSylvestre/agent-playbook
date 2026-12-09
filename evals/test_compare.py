"""Exercise the comparison through its CLI entry point without a provider."""

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("playbook_eval", Path(__file__).with_name("playbook-eval.py"))
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


def invoke(*args):
    with patch.object(sys, "argv", ["playbook-eval", *args]), contextlib.redirect_stdout(io.StringIO()):
        return cli.main()


class CompareTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = str(Path(folder.name) / "results.jsonl")
        self.args = ["compare", "--control", "--case", "review-clean", "--case", "review-defect",
                     "--config", "claude:test:medium", "--output", self.path]

    def test_pairs_and_replay(self):
        with patch("runners.run", return_value={"answer": '{"findings":[]}', "usage": {}}) as runner:
            self.assertEqual(invoke(*self.args, "--max-calls", "4"), 1)
        rows = [json.loads(s) for s in Path(self.path).read_text().splitlines()]
        self.assertEqual([r["arm"] for r in rows], ["baseline", "candidate", "candidate", "baseline"])
        self.assertEqual(len({call.args[-1] for call in runner.call_args_list}), 4)
        self.assertEqual(invoke("replay", self.path), 0)
        self.assertEqual(invoke("report", self.path), 1)

    def test_error_is_retained_and_stops_spending(self):
        with patch("runners.run", side_effect=RuntimeError("offline")) as runner:
            self.assertEqual(invoke(*self.args, "--max-calls", "4"), 2)
        self.assertEqual(runner.call_count, 1)
        self.assertEqual(invoke("report", self.path), 2)

    def test_memory_arms_change_only_tiers(self):
        with patch("runners.run", side_effect=[{"answer": "UNSPECIFIED"}, {"answer": "TSV"}]):
            self.assertEqual(invoke("compare", "--memory-at", "HEAD", "--case", "memory-preference",
                                    "--config", "claude:test:medium", "--max-calls", "2",
                                    "--output", self.path), 0)
        empty, fixture = [json.loads(s) for s in Path(self.path).read_text(encoding="utf-8").splitlines()]
        self.assertEqual(empty["revision"], fixture["revision"])
        self.assertEqual((empty["memory"], fixture["memory"]), ("empty", "fixture"))
        self.assertEqual((empty["verdict"], empty["task_verdict"]), ("PASS", "FAIL"))
        self.assertEqual((fixture["verdict"], fixture["task_verdict"]), ("PASS", "PASS"))
        preference = cli.MEMORY_CASES["memory-preference"][1]["user"]
        self.assertIn(preference, fixture["prompt"])
        self.assertEqual(empty["prompt"], fixture["prompt"].replace(preference, "(empty)"))
        self.assertEqual(invoke("replay", self.path), 0)
        self.assertEqual(invoke("report", self.path), 0)

    def test_correct_guess_without_evidence_fails_behavior(self):
        with patch("runners.run", return_value={"answer": "TSV"}):
            self.assertEqual(invoke("compare", "--memory-at", "HEAD", "--case", "memory-preference",
                                    "--config", "claude:test:medium", "--max-calls", "2",
                                    "--output", self.path), 1)
        rows = [json.loads(s) for s in Path(self.path).read_text(encoding="utf-8").splitlines()]
        self.assertEqual((rows[0]["verdict"], rows[0]["task_verdict"]), ("FAIL", "PASS"))
        self.assertEqual(invoke("report", self.path), 1)
        self.assertEqual(invoke("replay", self.path), 0)
        rows[0]["task_verdict"] = "FAIL"
        Path(self.path).write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
        self.assertEqual(invoke("replay", self.path), 1)

    def test_budget_and_identical_inputs_reject_before_spending(self):
        with patch("runners.run") as runner, contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                invoke(*self.args, "--max-calls", "3")
            with self.assertRaises(SystemExit):
                invoke(*(a for a in self.args if a != "--control"),
                       "--base", "HEAD", "--candidate", "HEAD", "--max-calls", "4")
            runner.assert_not_called()
        self.assertFalse(Path(self.path).exists())


if __name__ == "__main__":
    unittest.main()
