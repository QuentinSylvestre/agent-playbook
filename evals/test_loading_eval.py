"""Campaign boundaries. All provider calls are doubles, even on failing tests."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import loading_eval as ev


class Campaign(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = ["--output", str(self.root / "campaign")]
        self.options = ["--model", "SIMULATED", "--case", "routine"]
        self.file = self.root / "approval.json"
        self.live = ["live", "--approval", str(self.file), "--approve-id", "a"]
        for target, name, value in [(Path, "home", self.root), (ev.provider, "call", None)]:
            hook = patch.object(target, name, return_value=value)
            self.mock = hook.start()
            self.addCleanup(hook.stop)
        self.mock.return_value = ('{"answer":"TSV"}', {"input_tokens": 45})

    def invoke(self, *args, code=0):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(io.StringIO()):
            self.assertEqual(ev.main(list(args)), code)
        if not code:
            return json.loads(output.getvalue())

    def approve(self, cap=5):
        fields = self.invoke("plan", *self.options)["approval_fields"]
        fields.update(id="a", pool="pool", manual=True, max_calls=cap, expires_at=time.time()+2000)
        self.file.write_text(json.dumps(fields))
        return fields

    def test_offline(self):
        before = self.invoke("offline", *self.out, "--repeat", "2")
        self.assertEqual(before, self.invoke("report", *self.out))
        self.assertEqual(before, self.invoke("offline", *self.out, "--repeat", "2"))
        group = before["groups"][0]
        self.assertTrue(group["informational"])
        self.assertEqual(len(group["arms"]), 5)
        self.assertGreater(group["arms"]["selective"]["reads"], 0)
        self.assertEqual(group["arms"]["full"]["reads"], 0)
        self.invoke("offline", *self.out, "--seed", "44", code=2)
        self.mock.assert_not_called()

    def test_budget_and_resume(self):
        self.approve(2)
        self.invoke(*self.live, *self.options, *self.out, code=2)
        self.assertEqual(self.mock.call_count, 2)
        self.invoke(*self.live, *self.options, "--output", str(self.root/"other"), code=2)
        self.assertEqual(self.mock.call_count, 2)
        self.assertTrue(any(self.invoke("report", *self.out)["groups"][0]["coverage"].values()))
        fields = self.approve(3)
        self.invoke(*self.live, *self.options, *self.out, code=2)
        self.assertEqual(self.mock.call_count, 2)
        fields["id"] = self.live[-1] = "b"
        self.file.write_text(json.dumps(fields))
        result = self.invoke(*self.live, *self.options, *self.out)
        self.assertFalse(any(result["groups"][0]["coverage"].values()))
        self.assertEqual(self.mock.call_count, 5)
        self.assertEqual(len({args.args[-1] for args in self.mock.call_args_list}), 5)

    def test_bind_arms_stage_and_fixtures(self):
        p = self.root / "reviewed.json"
        case = {"provenance":"sanitized", "task":"Choose a slot", "notes":[],
                "required":[], "answer":"ASK"}
        p.write_text(json.dumps({"extra-slot":case}))
        self.options = ["--model", "SIMULATED", "--fixtures", str(p), "--case", "extra-slot"]
        self.approve()
        self.invoke(*self.live, *self.options, *self.out, "--stage", "expanded", code=2)
        self.invoke(*self.live, *self.options, *self.out, "--profile", "astra", code=2)
        case["answer"] = "MORNING"
        p.write_text(json.dumps({"extra-slot":case}))
        self.invoke(*self.live, *self.options, *self.out, code=2)
        self.mock.assert_not_called()
        fields = self.invoke("plan", *self.options, "--stage", "validation", "--profile",
                             "sonnet-4.6", "--candidate", "hybrid")["approval_fields"]
        self.assertEqual(fields["arms"], ["full", "hybrid"])
        self.assertEqual(fields["provider"], "kiro")

    def test_approval_binds_adapters(self):
        with patch.dict(ev.os.environ, LOADING_CODEX_SHA256="a" * 64):
            self.approve()
            ev.os.environ["LOADING_CODEX_SHA256"] = "b" * 64
            self.invoke(*self.live, *self.options, *self.out, code=2)
        self.options.extend(["--stage", "validation", "--profile", "sonnet-4.6",
                             "--candidate", "hybrid"])
        with patch.object(ev, "DRIVER", self.root / "driver.py"):
            ev.DRIVER.write_text("original")
            self.approve()
            ev.DRIVER.write_text("changed")
            self.invoke(*self.live, *self.options, *self.out, code=2)
        self.mock.assert_not_called()

    def test_failure(self):
        self.approve()
        self.mock.side_effect = ev.provider.ProviderError("sensitive")
        self.invoke(*self.live, *self.options, *self.out, code=2)
        report = self.invoke("report", *self.out)
        self.assertNotIn("sensitive", json.dumps(report))
        self.assertEqual(sum(c.get("error", 0) for c in report["groups"][0]["coverage"].values()), 1)

    def test_interrupted_call(self):
        self.approve(6)
        self.mock.side_effect = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.invoke(*self.live, *self.options, *self.out)
        self.mock.side_effect = None
        report = self.invoke(*self.live, *self.options, *self.out)
        self.assertEqual(self.mock.call_count, 6)
        self.assertEqual(report["retried_trials"], 1)
        arms = report["groups"][0]["arms"]
        self.assertEqual(sum(v["input_tokens"] is None for v in arms.values()), 1)

    def test_quota(self):
        fields = self.approve()
        del fields["manual"]
        reset = time.time() + 6000
        fields["windows"] = {"week": dict(remaining=50, share=0.1, per_call=1, reset_at=reset)}
        self.file.write_text(json.dumps(fields))
        path = self.root / "snapshot.json"
        args = [*self.live, *self.options, *self.out, "--telemetry", str(path)]
        reading = dict(pool="pool", observed_at=time.time()-500,
                       windows={"week": dict(remaining=50, reset_at=reset)})
        path.write_text(json.dumps(reading))
        self.invoke(*args, code=2)
        self.mock.assert_not_called()
        reading["observed_at"] = time.time()
        path.write_text(json.dumps(reading))
        self.invoke(*args)
        self.assertEqual(self.mock.call_count, 5)
