"""Paired memory trial comparisons, using synthetic receipts only."""
import json
import unittest

from loading_report import report


def trial(case, arm, repeat=0, **updates):
    row = dict(case=case, arm=arm, repeat=repeat, model="test", effort="medium",
               provider="codex", stage="expanded", revision="fixture", run_id="run",
               provenance="synthetic", path="mediated", mode="live", diagnostic=False,
               success=True, critical=False, repeated=False, clarification=False,
               memory_ok=True, reads=1, relevant_reads=1, required=2, recovered=2,
               startup_chars=200, fetched_chars=100, status="ok", seconds=1,
               input_tokens=100 if arm == "full" else 70, cached_tokens=45,
               output_tokens=10, cost=1 if arm == "full" else .75)
    return dict(row, **updates)


def compare(rows, planned):
    return report(rows, planned)["groups"][0]["comparisons"]["hybrid"]


class CompareTests(unittest.TestCase):
    def test_manifest_is_required_and_failures_do_not_disappear(self):
        plan = [trial(c, a) for c in ("a", "b") for a in ("full", "hybrid")]
        for rows, manifest in (
                (plan, None), (plan, plan[:-1]), (plan[:2], plan), (plan + plan[:1], plan),
                (plan, plan + plan[:1]), (plan[:-1] + [dict(plan[-1], status="error")], plan),
                (plan[:-1] + [dict(plan[-1], repeat=1)], plan),
                (plan[:-1] + [dict(plan[-1], provenance="sanitized")], plan)):
            self.assertIn("reason", compare(rows, manifest))
        self.assertEqual(report([], plan)["groups"][0]["coverage"]["full"]["missing"], 2)

    def test_nested_repeats_and_resource_ratios(self):
        # Three repeats of the easy task must not drown out the one hard task.
        rows = [trial("easy", a, i) for a in ("full", "hybrid") for i in range(3)]
        rows += [trial("hard", "full", input_tokens=300),
                 trial("hard", "hybrid", input_tokens=270, success=False, memory_ok=False,
                       repeated=True, critical=True, cost=None, api_equivalent_usd=.01)]
        result = compare(rows, rows)
        self.assertEqual(result["success"]["delta"], -.5)
        self.assertEqual(result["input_tokens"]["ratio"], .85)  # (70 + 270)/(100 + 300)
        self.assertEqual(result["new_critical"], ["hard"])
        self.assertEqual(result["new_repeated"], ["hard"])
        self.assertEqual(result["status"], "threshold_miss")
        self.assertIsNone(result["cost"])
        self.assertEqual(report(rows, rows)["groups"][0]["arms"]["full"]["cached_tokens"], 45)

    def test_repeating_one_case_cannot_establish_equivalence(self):
        rows = [trial("same", a, i) for a in ("full", "hybrid") for i in range(151)]
        result = compare(rows, rows)
        self.assertEqual(result["status"], "inconclusive")
        self.assertEqual(result["success"]["tasks"], 1)
        self.assertAlmostEqual(result["memory_ok"]["loss_upper95"], .95)
        independent = [dict(r, case=str(r["repeat"])) for r in rows]
        self.assertEqual(compare(independent, independent)["status"], "review_required")
        independent[-1]["seconds"] = None
        self.assertEqual(compare(independent, independent)["status"], "inconclusive")

    def test_controls_and_other_providers_are_separate(self):
        rows = [trial("a", "full"), trial("a", "hybrid"), trial("a", "empty", status="error")]
        for cfg in (dict(provider="kiro"), dict(diagnostic=True), dict(path="native"),
                    dict(mode="offline"), dict(mode="mock")):
            rows.extend([trial("a", "full", **cfg), trial("a", "hybrid", critical=True, **cfg)])
        output = report(rows, rows)
        json.dumps(output, allow_nan=False)
        results = [g["comparisons"]["hybrid"] for g in output["groups"]]
        self.assertEqual(sum(r["status"] == "informational" for r in results), 5)
        self.assertEqual([r["new_critical"] for r in results if r["status"] == "inconclusive"], [[]])

    def test_thresholds_and_separate_units(self):
        rows = [trial("a", "full"), trial("a", "hybrid", input_tokens=86, seconds=1.11,
                                         cost=.91, credits=1, api_equivalent_usd=.1)]
        self.assertEqual(set(compare(rows, rows)["failed"]), {"cost", "input_tokens", "seconds"})
        rows[0]["input_tokens"] = None
        self.assertIsNone(compare(rows, rows)["input_tokens"])
        arm = report(rows, rows)["groups"][0]["arms"]["hybrid"]
        self.assertEqual((arm["cost"], arm["credits"], arm["api_equivalent_usd"]), (.91, 1, .1))
