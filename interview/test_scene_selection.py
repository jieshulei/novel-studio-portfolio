"""Verify the diagnostic and regression boundaries without any active book."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SceneDiagnostics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.current = json.loads(subprocess.check_output(
            [sys.executable, "-B", "-X", "utf8", str(ROOT / "eval_context.py")]))
        cls.before = json.loads((ROOT / "docs/scene-before.json").read_text(encoding="utf8"))

    def test_reproduce_same_questions_and_current_report(self):
        self.assertEqual(self.before["cases_sha256"], self.current["cases_sha256"])
        self.assertEqual(self.current, json.loads((ROOT / "docs/scene-after.json").read_text(encoding="utf8")))

    def test_respect_boundaries_and_keep_adjacent_clauses(self):
        by_id = {row["id"]: row for row in self.current["rows"]}
        for key in ("07", "08", "09", "10", "11"):
            with self.subTest(key=key):
                self.assertEqual(by_id[key]["selected"], [])
        self.assertEqual(by_id["02"]["selected"], ["key"])
        self.assertCountEqual(by_id["15"]["selected"], ["bill", "key"])

    def test_no_regression_on_original_successes(self):
        reference = {row["id"]: row for row in self.before["rows"]}
        for row in self.current["rows"]:
            old = reference[row["id"]]
            if not (old["missed"] or old["extra"]):
                self.assertCountEqual(row["selected"], old["selected"])
