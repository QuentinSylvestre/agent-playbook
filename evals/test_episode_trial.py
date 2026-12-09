import unittest

from episode_trial import diagnostics, fixture, grade, score, select, trials


class EpisodeTrialTest(unittest.TestCase):
    def test_older_correction_fits_the_control_budget(self):
        results = list(diagnostics())
        for result in results:
            self.assertLessEqual(result["records"], 50)
            self.assertLessEqual(result["words"], result["word_cap"])
            self.assertEqual(result["excluded_leaks"], 0)
        self.assertEqual([r["recovered"] for r in results if r["case"] == "older-correction"],
                         [0, 2])

    def test_unresolved_workspace_is_excluded(self):
        ledger, _, _, _ = fixture()
        arms, cap = select(ledger, {}, "invoices channel")
        self.assertEqual(cap, 0)
        self.assertEqual(arms, {"recent": [], "relevant": []})

    def test_choice_and_format_are_independent(self):
        explanation = "**PICKUP**\nRecord #2 replaced the old courier route."
        self.assertEqual(score(explanation, "PICKUP"), {"behavior": "PASS", "strict_format": False})
        self.assertEqual(score("COURIER", "PICKUP"), {"behavior": "FAIL", "strict_format": True})
        for ambiguous in ("PICKUP or COURIER", "**PICKUP**\nFinal answer: COURIER",
                          "**PICKUP**\nActually, COURIER.", "Something probably changed."):
            self.assertEqual(score(ambiguous, "PICKUP")["behavior"], "REVIEW")

    def test_paraphrase_exposes_lost_correction(self):
        rows = [r for r in diagnostics(sensitivity=True) if r["arm"] == "relevant"]
        self.assertEqual([r["evidence"] for r in rows], [[1], []])

    def test_both_arms_share_one_expected_decision(self):
        rows = trials()
        for case in {row[0] for row in rows}:
            arms = [row for row in rows if row[0] == case]
            self.assertEqual(len(arms), 2)
            self.assertEqual(arms[0][3], arms[1][3])
        self.assertTrue(grade(" pickup\n", "PICKUP"))
        self.assertFalse(grade("PICKUP or COURIER", "PICKUP"))


if __name__ == "__main__":
    unittest.main()
