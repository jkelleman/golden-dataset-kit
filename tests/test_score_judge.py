import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


class ScoreJudgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        golden = read_jsonl(ROOT / "data/golden_set.jsonl")
        cls.truth = {(item["id"], cid): verdict
                     for item in golden for cid, verdict in item["labels"].items()}
        cls.perfect = [{"id": iid, "criterion": cid, "verdict": verdict}
                       for (iid, cid), verdict in cls.truth.items()]
        cls.sample = read_jsonl(ROOT / "data/sample_judge_predictions.jsonl")

    def score(self, predictions):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "predictions.jsonl"
            path.write_text("".join(json.dumps(p) + "\n" for p in predictions))
            return subprocess.run(
                [sys.executable, str(ROOT / "scripts/score_judge.py"), str(path)],
                capture_output=True, text=True, check=False,
            )

    def test_complete_predictions_preserve_scoring(self):
        perfect = self.score(self.perfect)
        self.assertEqual(perfect.returncode, 0)
        self.assertIn("Result: judge ready", perfect.stdout)

        sample = self.score(self.sample)
        self.assertEqual(sample.returncode, 1)
        self.assertIn("Result: not ready on factually_grounded, correct_escalation", sample.stdout)

    def test_empty_predictions_list_all_missing_pairs(self):
        result = self.score([])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stderr.count("missing pair:"), len(self.truth))
        self.assertIn("missing pair: gs-001  factually_grounded", result.stderr)
        self.assertNotIn("judge ready", result.stdout)

    def test_dropped_missed_fails_cannot_make_judge_ready(self):
        missed = [p for p in self.sample
                  if self.truth[(p["id"], p["criterion"])] == "fail"
                  and p["verdict"] != "fail"]
        self.assertEqual(len(missed), 4)
        result = self.score([p for p in self.sample if p not in missed])
        self.assertNotEqual(result.returncode, 0)
        for prediction in missed:
            self.assertIn(f"missing pair: {prediction['id']}  {prediction['criterion']}",
                          result.stderr)
        self.assertNotIn("judge ready", result.stdout)

    def test_unknown_pairs_are_reported_even_with_complete_coverage(self):
        unknown = [{"id": "nope-1", "criterion": "concise", "verdict": "pass"},
                   {"id": "gs-001", "criterion": "nope", "verdict": "pass"}]
        result = self.score(self.perfect + unknown)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unknown pair: nope-1  concise", result.stderr)
        self.assertIn("unknown pair: gs-001  nope", result.stderr)
        self.assertNotIn("judge ready", result.stdout)

    def test_duplicate_and_invalid_predictions_are_rejected(self):
        invalid = dict(self.perfect[1], verdict="unknown")
        result = self.score(self.perfect[:1] + [invalid] + self.perfect[2:]
                            + [self.perfect[0], {"id": "gs-001"}])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("duplicate pair:", result.stderr)
        self.assertIn("invalid verdict", result.stderr)
        self.assertIn("expected string id and criterion", result.stderr)
        self.assertNotIn("judge ready", result.stdout)


if __name__ == "__main__":
    unittest.main()
