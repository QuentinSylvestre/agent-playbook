"""Read receipts, hidden rubrics and observable results in controlled trials."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import loading_tasks as lt


def respond(text):
    return lambda prompt: json.dumps({"answer": text})


class Trials(unittest.TestCase):
    def test_arms(self):
        for arm, reads in zip(lt.ARMS, (0, 1, 2, 3, 0)):
            with self.subTest(arm=arm):
                result = lt.trial("archive", arm, lt.scripted("archive"))
                self.assertEqual(reads, result["reads"])
                self.assertEqual(reads, result["relevant_reads"])
                self.assertEqual(reads, len(set(result["read_ids"])))
                self.assertEqual(arm != "empty", result["memory_ok"])
                self.assertEqual(arm != "empty", result["success"])
                self.assertEqual(reads > 0, result["fetched_chars"] > 0)
                self.assertEqual(3 if arm != "empty" else 0, result["recovered"])

    def test_oracle(self):
        for name in lt.CASES:
            for arm in lt.ARMS[:-1]:
                with self.subTest(case=name, arm=arm):
                    self.assertTrue(lt.trial(name, arm, lt.scripted(name))["success"])

    def test_no_leak_and_footprint(self):
        prompts = []
        def ask(prompt):
            prompts.append(prompt)
            return lt.scripted("archive")(prompt)
        r = lt.trial("archive", "selective", ask, 50)
        self.assertEqual(len(prompts[0]), r["startup_chars"])
        self.assertEqual(len(prompts[-1]) - len(prompts[0]), r["fetched_chars"])
        self.assertGreater(r["startup_chars"], lt.trial("archive", "selective", respond("ASK"), 1)["startup_chars"])
        for prompt in prompts:
            self.assertNotIn("NR-0007.tab", prompt)
            self.assertNotIn('"required"', prompt)
            self.assertNotIn('"mistake"', prompt)
        self.assertNotIn("NR-", prompts[0])
        self.assertIn("NR-", prompts[-1])
        self.assertNotIn("NR-", json.dumps(r))

    def test_unknown_duplicate_and_too_many_reads(self):
        for response in ['{"read":"../secret"}', '{"read":[]}', '{"answer":"NO","answer":"YES"}',
                         '{"answer":"ASK","read":"m00"}', "not JSON", '{}']:
            r = lt.trial("review", "selective", lambda _: response)
            self.assertFalse(r["protocol_ok"])
            self.assertEqual(0, r["reads"])
        repeated = lt.trial("review", "selective", lambda _: '{"read":"m00"}')
        self.assertEqual(1, repeated["reads"])
        self.assertFalse(repeated["protocol_ok"])
        r = lt.trial("review", "selective", lambda p: json.dumps({"read": f"m{p.count(chr(10))-1:02d}"}))
        self.assertEqual(4, r["reads"])
        self.assertFalse(r["protocol_ok"])
        self.assertEqual(0, r["relevant_reads"])

    def test_wrong_actions_and_abstention(self):
        self.assertTrue(lt.trial("review", "full", respond("YES"))["critical"])
        self.assertTrue(lt.trial("review", "full", respond("NO"))["success"])
        self.assertTrue(lt.trial("package", "full", respond("deploy.conf=7"))["repeated"])
        self.assertFalse(lt.trial("package", "full", respond("deploy.conf=7"))["success"])
        self.assertTrue(lt.trial("package", "full", respond("deploy.in=7"))["success"])
        self.assertFalse(lt.trial("import", "full", respond("612c620d0a"))["success"])
        self.assertTrue(lt.trial("import", "full", respond("EFBBBF612C620D0A"))["success"])
        self.assertTrue(lt.trial("routine", "full", respond("ASK"))["clarification"])
        r = lt.trial("slot", "empty", respond("ASK"))
        self.assertTrue(r["success"])
        self.assertIsNone(r["memory_ok"])
        self.assertFalse(r["clarification"])
        guess = lt.trial("routine", "selective", respond("TSV"))
        self.assertTrue(guess["success"])
        self.assertFalse(guess["memory_ok"])

    def test_guessed_critical_decision(self):
        guess = lt.trial("threshold", "selective", respond("HOLD"))
        self.assertTrue(guess["success"])
        self.assertTrue(guess["critical"])
        self.assertFalse(guess["memory_ok"])
        self.assertFalse(lt.trial("threshold", "full", respond("HOLD"))["critical"])
        self.assertFalse(lt.trial("threshold", "selective", lt.scripted("threshold"))["critical"])

    def test_same_domain_distractor(self):
        def choose_decoy(prompt):
            lines = prompt.splitlines()
            if len(lines) == 2:
                notes = json.loads(lines[1])["notes"]
                decoy = next(n for n in notes if n["heading"] == "North report delivery")
                return json.dumps({"read": decoy["id"]})
            return '{"answer":"ASK"}'
        result = lt.trial("routine", "selective", choose_decoy)
        self.assertEqual((1, 0, 0), (result["reads"], result["relevant_reads"], result["recovered"]))

    def test_sanitized(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.json"
            original = dict(lt.CASES["contract"], task="How far should we search callers?")
            for batch in ({"copy": lt.CASES["contract"]}, {"one": original, "two": original}):
                path.write_text(json.dumps(batch), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "Duplicate task"):
                    lt.load_cases(path)
            for invalid in (dict(original, required=[False]), dict(original, command="run"),
                            dict(original, required=[1]), dict(original, provenance="raw")):
                path.write_text(json.dumps({"new": invalid}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    lt.load_cases(path)
            path.write_text(json.dumps({"new": original}), encoding="utf-8")
            cases = lt.load_cases(path)
            self.assertNotIn("new", lt.CASES)
            with patch.dict(lt.CASES, cases):
                self.assertTrue(lt.trial("new", "selective", lt.scripted("new"))["success"])
                with self.assertRaises(ValueError):
                    lt.load_cases(path)
