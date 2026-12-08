"""Exercise the interview CLI and freshness gates on disposable fixtures."""

from argparse import Namespace
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock

import handoff
import studio_auto
import studio_run
import task_inputs


class HandoffTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="handoff test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / "handoff run"
        self.fixtures = self.root / "input fixtures"
        shutil.copytree(handoff.HERE / "fixtures", self.fixtures, ignore=shutil.ignore_patterns("variants"))

    def cli(self, *args, exit_code=0, script=handoff.HERE / "handoff.py"):
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(script), *map(str, args)],
            cwd=self.root, capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(proc.returncode, exit_code, proc.stdout + proc.stderr)
        return json.loads(proc.stdout), proc.stderr

    def prepare(self, output=None):
        return self.cli("prepare", output or self.output, "--fixtures", self.fixtures)[0]

    def pause(self, output=None):
        return self.cli("run", output or self.output, "--stop-after", "draft")[0]

    def test_cli_pauses_resumes_and_repeats_without_regenerating(self):
        prepared = self.prepare()
        self.assertEqual(prepared["spec_version"], "V2")
        self.assertEqual({entry["file"] for entry in prepared["input"]["sources"]},
                         {"task.md", "method.json", "brief-v2.md", "review-notes.md", "brief-v1.md"})
        paused = self.pause()
        self.assertEqual((paused["status"], paused["stage"], paused["candidate_count"]), ("paused", "review", 0))
        self.assertEqual([call["stage"] for call in paused["calls"]], ["plan", "draft"])
        rerun_pause = self.pause()
        self.assertEqual(rerun_pause["status"], "paused")
        self.assertEqual(rerun_pause["calls"], [])

        result, _ = self.cli("run", self.output)
        self.assertNotEqual(paused["pid"], result["pid"])
        self.assertEqual(result["state_before"], paused["state_after"])
        for stage, fingerprint in paused["state_after"]["completed"].items():
            self.assertEqual(result["state_after"]["completed"][stage], fingerprint)
            self.assertEqual(studio_run.digest((self.output / fingerprint["path"]).read_bytes()), fingerprint["sha256"])
        self.assertEqual([call["stage"] for call in result["calls"]], ["review"])
        self.assertEqual(result["status"], "candidate_ready")
        self.assertEqual(result["candidate_count"], 1)
        candidate = (self.output / result["candidate"]["path"]).read_text(encoding="utf-8")
        self.assertIn("| 活动封面 | 1 张 | 16:9 | 已确认 |", candidate)
        self.assertIn("| 社交媒体静态配图 | 3 张 | 4:5 | 已确认 |", candidate)
        self.assertIn("核实图片素材的授权范围 | 待确认", candidate)
        self.assertIn("确认各发布渠道的负责人 | 待确认", candidate)
        self.assertNotIn("REHEARSAL_ORBIT", candidate)
        repeated, _ = self.cli("run", self.output)
        self.assertEqual(repeated["calls"], [])
        self.assertEqual(repeated["candidate"], result["candidate"])
        self.assertEqual(json.loads((self.output / result["report"]).read_text(encoding="utf-8")), result)

    def test_staged_run_cannot_change_transport_or_example(self):
        self.prepare()
        paused = self.pause()
        for options in (("--mode", "codex"), ("--offline-case", "updated")):
            with self.subTest(options=options):
                rejected, _ = self.cli("run", self.output, *options, exit_code=2)
                self.assertIn("运行来源或输入已变化", rejected["error"])
                self.assertEqual(rejected["calls"], [])
                self.assertEqual(rejected["run_mode"], "offline_replay")
                self.assertEqual(rejected["state_after"], paused["state_after"])
        resumed, _ = self.cli("run", self.output)
        self.assertEqual(resumed["status"], "candidate_ready")
        self.assertEqual(resumed["run_mode"], "offline_replay")

    def test_existing_run_without_transport_has_unverified_provenance(self):
        self.prepare()
        self.pause()
        (self.output / "transport.json").unlink()
        resumed, _ = self.cli("run", self.output)
        self.assertEqual(resumed["status"], "candidate_ready")
        self.assertEqual(resumed["run_mode"], "unverified_legacy")
        self.assertFalse((self.output / "transport.json").exists())

    def change_spec(self):
        for name in ("brief-v2.md", "review-notes.md"):
            variant = handoff.HERE / "fixtures" / "variants" / "ratio" / name
            shutil.copyfile(variant, self.fixtures / name)

    def test_selected_change_blocks_even_when_the_old_review_is_on_disk(self):
        self.prepare()
        old = self.pause()
        run = self.output / "run"
        old_draft = (run / "draft.md").read_bytes()
        self.change_spec()
        stale, _ = self.cli("run", self.output, exit_code=2)
        self.assertIn("brief-v2.md", stale["error"])
        self.assertIn("selected_input_changed", stale["error"])
        self.assertNotIn(str(self.root), stale["error"])
        self.assertEqual(stale["calls"], [])

        review = run / "review.md"
        review.write_text("DECISION: KEEP\n根据旧任务核对过配图。\n", encoding="utf-8")
        task_inputs.bind_review(Namespace(review=review, input=[f"prose={run / 'draft.md'}"]))
        blocked, _ = self.cli("run", self.output, exit_code=2)
        self.assertEqual(blocked["status"], "error")
        self.assertEqual(blocked["state_after"], old["state_after"])
        self.assertEqual(blocked["candidate_count"], 0)
        self.assertEqual((run / "draft.md").read_bytes(), old_draft)

        fresh = self.root / "fresh run"
        self.prepare(fresh)
        updated, _ = self.cli("run", fresh, "--offline-case", "updated")
        self.assertEqual(updated["status"], "candidate_ready")
        self.assertNotEqual(updated["input"]["sha256"], stale["input"]["sha256"])
        self.assertIn("3:4", (fresh / updated["candidate"]["path"]).read_text(encoding="utf-8"))

    def test_outside_selected_lines_are_reported_and_do_not_block(self):
        self.prepare()
        self.pause()
        with (self.fixtures / "brief-v2.md").open("a", encoding="utf-8") as stream:
            stream.write("\n内部归档备注。\n")
        result, stderr = self.cli("run", self.output)
        self.assertIn("选段原文一致", stderr)
        self.assertEqual(result["status"], "candidate_ready")

    def test_bound_review_for_a_different_manuscript_is_rejected(self):
        self.prepare()
        self.cli("run", self.output)
        old_review = self.output / "run" / "review.md"
        check, _ = self.cli("check", "--artifact", old_review, script=Path(task_inputs.__file__))
        self.assertTrue(check["ok"])

        self.change_spec()
        fresh = self.root / "new manuscript"
        self.prepare(fresh)
        self.cli("run", fresh, "--offline-case", "updated", "--stop-after", "draft")
        shutil.copyfile(old_review, fresh / "run" / "review.md")
        result, _ = self.cli("run", fresh, "--offline-case", "updated", exit_code=2)
        self.assertIn("review_manuscript_mismatch", result["error"])
        self.assertIn("draft.md", result["error"])
        self.assertEqual(result["calls"], [])
        self.assertEqual(result["candidate_count"], 0)
        self.assertNotIn("review", result["state_after"]["completed"])

    def test_bound_review_needs_reasoning_and_confirmed_draft_cannot_change(self):
        self.prepare()
        self.pause()
        draft = self.output / "run" / "draft.md"
        review = draft.with_name("review.md")
        review.write_text("DECISION: KEEP\n", encoding="utf-8")
        task_inputs.bind_review(Namespace(review=review, input=[f"prose={draft}"]))
        missing, _ = self.cli("run", self.output, exit_code=2)
        self.assertIn("须有依据", missing["error"])
        self.assertEqual(missing["candidate_count"], 0)
        draft.write_text("已变动的初稿\n", encoding="utf-8")
        tampered, _ = self.cli("run", self.output, exit_code=2)
        self.assertIn("已确认的 draft.md 内容已变", tampered["error"])

    def test_final_revise_is_unresolved_and_keeps_revision(self):
        self.prepare()
        report, _ = self.cli("run", self.output, "--offline-case", "unresolved", exit_code=2)
        self.assertEqual(report["status"], "unresolved")
        self.assertEqual([call["stage"] for call in report["calls"]], list(studio_run.STAGES))
        self.assertEqual(report["candidate_count"], 0)
        self.assertTrue((self.output / "run" / "revision.md").is_file())
        review = self.output / "run" / "final-review.md"
        body, receipt = task_inputs.decode_receipt(review.read_text(encoding="utf-8"))
        self.assertIn("渠道负责人", body)
        self.assertEqual(receipt["sources"][0]["file_sha256"],
                         report["state_after"]["completed"]["revision"]["sha256"])

    def test_staged_prompts_are_pinned_and_only_selected_text_reaches_model(self):
        self.prepare()
        packet = self.output / "input.md"
        action = studio_run.next_action(self.output / "run", packet)
        prompt = studio_auto.build_prompt(action)
        self.assertIn("拟定素材交接单的整理计划", prompt)
        self.assertNotIn("据完整初稿和审读意见", prompt)
        self.assertNotIn("以实际修订稿为准", prompt)
        self.assertNotIn(task_inputs.MARKER, prompt)
        self.assertNotIn(str(self.root), prompt)
        self.assertNotIn("首例验收预期", prompt)
        self.assertNotIn("REHEARSAL_ORBIT", prompt)
        plain = studio_run.next_action(self.root / "fiction run", self.fixtures / "task.md")
        self.assertEqual(plain["prompt"], studio_run.PROMPTS["plan"])
        edited = packet.read_text(encoding="utf-8").replace("拟定素材交接单的整理计划", "替换组包后的构思指令")
        packet.write_text(edited, encoding="utf-8")
        with self.assertRaisesRegex(studio_run.StudioError, "stage_prompts_changed"):
            studio_run.next_action(self.root / "new output", packet)

        method = self.root / "method.json"
        shutil.copyfile(handoff.HERE / "method.json", method)
        alternate = self.root / "alternate packet.md"
        task_inputs.build(Namespace(task=self.fixtures / "task.md", skill=method, staged_method=True,
                                    input=[], lesson=[], material=[], output=alternate, catalog=None))
        studio_run.next_action(self.root / "alternate run", alternate)
        method.write_text(method.read_text(encoding="utf-8").replace("整理计划", "另拟计划"), encoding="utf-8")
        with self.assertRaisesRegex(studio_run.StudioError, "method.json.*selected_input_changed"):
            studio_auto.run_auto(self.root / "alternate run", alternate, frozen_input=True, transport=Mock())

    def test_legacy_auto_checks_freshness_before_consuming_queued_review(self):
        task = self.fixtures / "task.md"
        brief = self.fixtures / "brief-v2.md"
        packet = self.root / "legacy input.md"
        task_inputs.build(Namespace(task=task, skill=task, input=[f"authority={brief}#L1-L10"],
                                    output=packet, lesson=[], material=[], catalog=None))
        run = self.root / "legacy run"
        self.assertEqual(studio_run.next_action(run, packet)["stage"], "plan")
        for stage in ("plan", "draft"):
            (run / studio_run.STAGE_FILES[stage]).write_text("配图 4:5\n", encoding="utf-8")
            studio_run.next_action(run, packet)
        (run / "review.md").write_text("DECISION: KEEP\n配图符合已组包规格。\n", encoding="utf-8")
        self.change_spec()
        with self.assertRaisesRegex(studio_run.StudioError, "selected_input_changed"):
            studio_auto.run_auto(run, packet, transport=Mock())
        self.assertFalse((run / studio_run.CANDIDATE).exists())
        self.assertEqual(studio_auto.run_auto(run, packet, frozen_input=True, transport=Mock())["status"],
                         "candidate_ready")


if __name__ == "__main__":
    unittest.main()
