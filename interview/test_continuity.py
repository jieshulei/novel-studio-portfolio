"""Verify archive continuity through the replay and independent handoffs."""

from argparse import Namespace
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from continuity_replay import TOOLS, bind, invoke, write_json

sys.path.insert(0, str(TOOLS))
import unit_continuity
import unit_delivery


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class ContinuityReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory(prefix="continuity replay ")
        cls.addClassCleanup(directory.cleanup)
        cls.output = Path(directory.name) / "run with spaces"
        script = Path(__file__).with_name("continuity_replay.py")
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", str(script), str(cls.output)],
                              capture_output=True, encoding="utf-8", timeout=40)
        if proc.returncode:
            raise AssertionError(proc.stdout + proc.stderr)
        cls.report = json.loads(proc.stdout)
        cls.archive = cls.output / cls.report["archive"]

    def test_legacy_omission_reappears_in_both_recovered_units(self):
        compare = self.report["same_omission"]
        old = compare["item"]
        self.assertNotIn(old["text"], compare["legacy_pending"])
        self.assertEqual(compare["checked_pending"].count(old["text"]), 1)
        self.assertTrue(compare["original_inputs_unchanged"])
        self.assertTrue(compare["seed_files_unchanged"])
        for unit in ("unit_2", "unit_3"):
            result = self.report[unit]
            self.assertEqual((result["status"], result["restore"], result["author_acceptance"]),
                             ("received", "resumed", "pending"))
            self.assertIn(old, result["pending"])
        packet = (self.output / self.report["next_input"]).read_text(encoding="utf-8")
        self.assertEqual(packet.count(old["text"]), 1)
        self.assertIn(old["origin"]["handoff_sha256"], packet)
        self.assertTrue(self.report["next_source_check"])

    def test_resumed_revision_reaches_blind_comparison_and_archive(self):
        seed = self.output / "01-writing"
        report = read_json(seed / "report.json")
        automation = report["automation"]
        self.assertEqual(automation["paused_before"], "review")
        self.assertEqual(automation["stages_before_pause"], ["plan", "draft"])
        self.assertEqual(automation["stages_after_resume"], ["review", "revision", "final-review"])
        self.assertEqual(automation["candidate_from"], "revision")
        self.assertEqual(report["model_calls"], 0)
        self.assertEqual(report["anonymous_drafts"], 2)
        run = seed / "run"
        candidate = (run / "candidate.md").read_bytes()
        self.assertEqual(candidate, (run / "revision.md").read_bytes())
        self.assertNotEqual(candidate, (run / "draft.md").read_bytes())
        self.assertEqual(candidate, (self.archive / "unit-0001/candidate.md").read_bytes())
        variants = list((seed / report["blind_read_dir"]).glob("候选*.md"))
        self.assertTrue(any(candidate == variant.read_bytes() for variant in variants))

    def test_closures_keep_draft_and_author_evidence_separate(self):
        closed = read_json(self.archive / "unit-0003/continuity.json")["dispositions"]
        fulfilled, withdrawn = closed
        self.assertEqual(fulfilled["status"], "fulfilled")
        self.assertIn("从夹层取出", fulfilled["passage"]["text"])
        self.assertIn(fulfilled["id"], fulfilled["review"]["text"])
        self.assertEqual(withdrawn["status"], "withdrawn")
        self.assertIn("作者甲决定", withdrawn["author_decision"]["text"])
        self.assertNotIn("passage", withdrawn)
        pending = self.report["unit_3"]["pending"]
        self.assertEqual([item["origin"]["unit"] for item in pending], [1, 3])
        self.assertFalse({item["id"] for item in pending} & {item["id"] for item in closed})
        handoff = read_json(self.archive / "unit-0003/handoff.json")
        self.assertEqual(set(handoff), {"stop_point", "happened", "pending_payoffs", "author_decisions"})
        self.assertEqual(handoff["pending_payoffs"], [item["text"] for item in pending])

    def test_rejections_keep_the_archive_at_the_last_successful_unit(self):
        cases = self.report["rejections"]
        self.assertEqual({name: entry["code"] for name, entry in cases.items()}, {
            "wrong-review": "review_manuscript_mismatch",
            "changed-passage": "draft_passage_changed",
            "no-author": "author_decision_required",
            "moved-to-happened": "unproved_happened",
            "stale-base": "latest_delivery_changed",
        })
        for name in list(cases)[:-1]:
            self.assertTrue(cases[name]["items"])
        self.assertEqual(cases["changed-passage"]["lines"], [3, 3])
        self.assertEqual(cases["stale-base"]["prepared"]["unit"], 2)
        self.assertEqual(cases["stale-base"]["current"]["unit"], 3)
        self.assertFalse((self.archive / "unit-0004").exists())

    def test_selected_candidate_lesson_comes_from_the_actual_omission(self):
        lesson = self.report["lesson"]
        packet = (self.output / lesson["selected_in"]).read_text(encoding="utf-8")
        check = read_json(self.output / lesson["source_check"])
        self.assertEqual(check["omissions"][0]["id"], lesson["payoff"])
        self.assertIn(self.report["same_omission"]["candidate_sha256"], packet)
        self.assertIn("状态为候选", packet)
        self.assertIn("LL-003", packet)
        self.assertNotIn("UNUSED_LESSON", packet)
        self.assertNotIn("LL-003", (self.output / self.report["next_input"]).read_text(encoding="utf-8"))

    def test_archived_continuity_is_verified_by_the_original_resume(self):
        with tempfile.TemporaryDirectory() as directory:
            clone = Path(directory) / "archive"
            shutil.copytree(self.archive, clone)
            self.assertEqual(unit_delivery.resume(clone)["unit"], 3)
            (clone / "unit-0003/continuity.json").write_text("{}\n", encoding="utf-8")
            with self.assertRaisesRegex(unit_delivery.StudioError, "continuity.json"):
                unit_delivery.resume(clone)


class UnseenHandoffTest(unittest.TestCase):
    OLD = ["等电报站交还失物单。", "无人确认候车室挂钟的编号。"]

    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="unseen continuity ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.archive = self.root / "archive"
        self.task = self.root / "task.md"
        self.task.write_text("接续车站的故事。\n", encoding="utf-8")
        first = self.root / "first.md"
        invoke("task_inputs.py", "build", "--task", self.task, "--output", first)
        start = self.make_submission("seed", first, self.OLD)
        unit_delivery.receive(self.archive, 1, first, start.prose, start.review, start.handoff, "作者甲", "审读乙")
        self.packet = self.root / "next.md"
        self.prepared = invoke("unit_continuity.py", "prepare", self.archive,
                               "--task", self.task, "--output", self.packet)

    def make_submission(self, label, packet, pending):
        prose = self.root / f"{label}-prose.md"
        prose.write_text(f"# 候选\n\n本段 {label} 中，她等来了开站铃。\n", encoding="utf-8")
        review = self.root / f"{label}-review.md"
        bind(review, "DECISION: KEEP\n已核对本段等铃的内容。\n", packet, prose)
        handoff = self.root / f"{label}-handoff.json"
        write_json(handoff, {"stop_point": "她听到了开站铃。", "happened": [],
                             "pending_payoffs": pending, "author_decisions": []})
        return Namespace(command="receive", archive=self.archive, input=packet, prose=prose, review=review,
                         handoff=handoff, label=label, dispositions=None, author=None,
                         output=self.root / f"{label}-out", writer="作者甲", reviewer="审读乙")

    def test_reordered_and_repeated_text_keeps_original_ids_once(self):
        new = "负责人仍须交还值班笔。"
        args = self.make_submission("reordered", self.packet, [self.OLD[1], new, self.OLD[0], new])
        inputs = ("--input", self.packet, "--prose", args.prose, "--review", args.review, "--handoff", args.handoff)
        check_dir = self.root / "dry check"
        checked = invoke("unit_continuity.py", "check", self.archive, *inputs, "--output", check_dir)
        self.assertEqual(checked["status"], "checked")
        self.assertTrue((check_dir / "handoff.checked.json").is_file())
        self.assertEqual(unit_delivery.resume(self.archive)["unit"], 1)
        result = invoke("unit_continuity.py", "receive", self.archive, *inputs, "--output", args.output,
                        "--writer", args.writer, "--reviewer", args.reviewer)
        self.assertEqual(result["omissions"], [])
        self.assertEqual(result["pending"][:2], self.prepared["pending"])
        self.assertEqual([item["text"] for item in result["pending"]], self.OLD + [new])

    def test_plan_and_unbound_dispositions_do_not_close_a_payoff(self):
        old_id = self.prepared["pending"][0]["id"]
        args = self.make_submission("plan", self.packet, self.OLD)
        args.dispositions = self.root / "plan-dispositions.json"
        entry = {"id": old_id, "status": "fulfilled", "review_lines": [2, 2],
                 "passage": {"lines": [3, 3], "quote": "计划写她已经拿到失物单。"}}
        write_json(args.dispositions, {"dispositions": [entry]})
        first = unit_continuity.check_and_receive(args)
        self.assertEqual(first["issue"]["code"], "draft_passage_changed")
        self.assertEqual(first["issue"]["items"], [old_id])
        entry["passage"]["quote"] = args.prose.read_text(encoding="utf-8").splitlines()[2]
        write_json(args.dispositions, {"dispositions": [entry]})
        args.output = self.root / "unbound"
        second = unit_continuity.check_and_receive(args)
        self.assertEqual(second["issue"]["code"], "review_dispositions_unbound")
        self.assertEqual(unit_delivery.resume(self.archive)["unit"], 1)

    def test_plain_receive_cannot_bypass_prepared_packet(self):
        args = self.make_submission("bypass", self.packet, [])
        with self.assertRaisesRegex(unit_delivery.StudioError, "接续校验"):
            unit_delivery.receive(self.archive, 2, self.packet, args.prose, args.review, args.handoff,
                                  args.writer, args.reviewer)
        self.assertEqual(unit_delivery.resume(self.archive)["unit"], 1)

    def test_revise_with_trailing_whitespace_keeps_the_previous_archive(self):
        args = self.make_submission("needs-revision", self.packet, self.OLD)
        args.review = self.root / "revised-review.md"
        bind(args.review, "DECISION: REVISE  \n须交代前章约定。\n", self.packet, args.prose)
        blocked = unit_continuity.check_and_receive(args)
        self.assertEqual(blocked["status"], "error")
        self.assertEqual(blocked["issue"]["code"], "review_not_ready")
        self.assertEqual(unit_delivery.resume(self.archive)["unit"], 1)
        self.assertFalse((self.archive / "unit-0002").exists())

    def test_only_one_checked_competitor_can_archive_under_the_lock(self):
        first = self.make_submission("first", self.packet, self.OLD)
        second = self.make_submission("second", self.packet, [])
        checked = unit_continuity.verify
        ready = Barrier(2, timeout=10)

        def both_validate(args, report):
            result = checked(args, report)
            ready.wait()
            return result

        with patch.object(unit_continuity, "verify", side_effect=both_validate):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(unit_continuity.check_and_receive, (first, second)))
        self.assertCountEqual([result["status"] for result in results], ["received", "error"])
        failed = next(result for result in results if result["status"] == "error")
        self.assertEqual(failed["issue"]["code"], "latest_delivery_changed")
        self.assertEqual(unit_delivery.resume(self.archive)["unit"], 2)


if __name__ == "__main__":
    unittest.main()
