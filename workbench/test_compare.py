import json
from pathlib import Path
import unittest

import compare


class ComparisonTest(unittest.TestCase):
    def test_inputs_only(self):
        rows = list(compare.prepare())
        self.assertEqual(len(rows), 18)
        for key in compare.TASKS:
            direct, search, checked = [r for r in rows if r["task"] == key]
            self.assertEqual(len(direct["records"]), 6)
            self.assertEqual(search["records"], checked["records"])
            self.assertNotIn("最新决定：", search["prompt"])
            self.assertTrue(checked["prompt"].endswith(compare.DECISION))
            self.assertTrue(direct["prompt"].endswith(compare.DECISION))
            self.assertFalse(set(checked["records"]) & {"C","F"})
        self.assertEqual(rows, json.loads((Path(__file__).parents[1]/"docs/inputs.json").read_text(encoding="utf8")))

    def test_no_results_are_claimed_for_missing_answers(self):
        answers = {k:dict.fromkeys(compare.ARMS) for k in compare.TASKS}
        self.assertEqual([r["status"] for r in compare.score(answers)], ["unrun"]*18)
        answers["01"].update(direct=["A","C","F"], checked=["B"], search=["B","B"])
        first, second, third = compare.score(answers)[:3]
        self.assertEqual(first["missed"], ["B"])
        self.assertEqual([first[k] for k in ("cancelled","retired","future")], [["A"],["C"],["F"]])
        self.assertEqual((second["status"],third["status"]), ("invalid","exact"))
        del answers["01"]
        with self.assertRaises(ValueError):
            compare.score(answers)
