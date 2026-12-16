"""Offline reservation and restart tests."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from loading_budget import Budget, BudgetStop


class BudgetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "private" / "pool.db"
        clock = patch("loading_budget.time.time", return_value=1000)
        self.time = clock.start()
        self.addCleanup(clock.stop)
        self.a = dict(id="one", run_id="A", stage="pilot", pool="shared", model="sol",
                      provider="codex", effort="medium", max_calls=5, expires_at=3000, manual=True)

    def test_concurrent_restarts_do_not_renew_approval(self):
        def attempt(_):
            try:
                Budget(self.path, self.a).reserve()  # process interrupted
            except BudgetStop:
                return 0
            return 1
        with ThreadPoolExecutor(4) as workers:
            self.assertEqual(sum(workers.map(attempt, range(10))), 5)
        self.assertEqual(attempt(None), 0)

    def test_binding_and_time(self):
        Budget(self.path, self.a).reserve()
        for key, value in (("stage", "expanded"), ("run_id", "B"), ("model", "astra"),
                           ("effort", "high"), ("max_calls", 6), ("expires_at", 4000)):
            with self.subTest(key=key), self.assertRaises(BudgetStop):
                Budget(self.path, dict(self.a, **{key: value})).reserve()
        self.time.return_value = 2600
        with self.assertRaises(BudgetStop):
            Budget(self.path, self.a).reserve()

    def test_required_cost(self):
        self.a.update(max_cost=10, cost_per_call=6)
        budget = Budget(self.path, self.a)
        budget.reserve()
        budget.finish({"cost": 4})
        budget.reserve()
        with self.assertRaises(BudgetStop):
            budget.finish({"api_equivalent_usd": 1})
        with self.assertRaises(BudgetStop):
            Budget(self.path, self.a).reserve()

    def test_overrun_invalidates_allowance_on_restart(self):
        self.a.update(max_cost=10, cost_per_call=1)
        budget = Budget(self.path, self.a)
        budget.reserve()
        with self.assertRaises(BudgetStop):
            budget.finish({"cost": 2})
        with self.assertRaises(BudgetStop):
            budget.finish({"cost": 1})
        with self.assertRaises(BudgetStop):
            Budget(self.path, self.a).reserve()

    def test_unsupported_measured_cost_refused_before_reservation(self):
        for provider in ("claude", "kiro"):
            with self.subTest(provider=provider), self.assertRaises(BudgetStop):
                Budget(self.path, dict(self.a, provider=provider, max_cost=10, cost_per_call=1))
        self.assertFalse(self.path.exists())

    def test_bad_approvals(self):
        for key, value in (("manual", False), ("max_calls", True), ("max_calls", -1),
                           ("max_age", float("inf")), ("max_cost", 1), ("expires_at", None)):
            with self.subTest(key=key), self.assertRaises(BudgetStop):
                Budget(self.path, dict(self.a, **{key: value})).reserve()

    def test_windows_atomic_shared_and_fresh(self):
        del self.a["manual"]
        self.a["windows"] = {
            "week": dict(remaining=80, share=.5, per_call=10, reset_at=9000),
            "short": dict(remaining=30, share=.2, per_call=3, reset_at=2000)}
        short = dict(remaining=30, reset_at=2000)
        reading = dict(pool="shared", observed_at=999,
                       windows=dict(week=dict(remaining=80, reset_at=9000), short=short))
        for invalid in (dict(reading, observed_at=879), dict(reading, windows={}),
                        dict(reading, pool="other"), None):
            with self.assertRaises(BudgetStop):
                Budget(self.path, self.a, lambda: invalid).reserve()
        for key, value in (("remaining", 26), ("reset_at", 2010), ("remaining", float("nan"))):
            with patch.dict(short, {key: value}), self.assertRaises(BudgetStop):
                Budget(self.path, self.a, lambda: reading).reserve()
        # A still-fresh but unchanged reading must not restore the margin
        # already consumed by outside use and the first reservation.
        with patch.dict(short, {"remaining": 27}):
            other_path = self.path.with_name("other.db")
            Budget(other_path, self.a, lambda: reading).reserve()
            with self.assertRaises(BudgetStop):
                Budget(other_path, self.a, lambda: reading).reserve()
        Budget(self.path, self.a, lambda: reading).reserve()
        other = Budget(self.path, dict(self.a, id="two", model="astra"), lambda: reading)
        other.reserve()
        other.finish({})
        with self.assertRaises(BudgetStop):
            other.reserve()
        with self.assertRaises(BudgetStop):
            Budget(self.path, dict(self.a, id="three"), lambda: reading).reserve()
