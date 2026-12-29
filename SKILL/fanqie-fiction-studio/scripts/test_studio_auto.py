from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import studio_auto
import studio_run
import task_inputs
from argparse import Namespace


class StudioAutoTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.task = self.root / "任务.md"
        self.task.write_text("试写任务的唯一码", encoding="utf-8")
        self.run = self.root / "run"

    def test_full_revision_flow_uses_only_staged_inputs_and_routes_effort(self):
        (self.root / "unselected.md").write_text("无关文件的唯一码", encoding="utf-8")
        results = ["场景构思", "完整初稿", "DECISION: REVISE\n修订理由", "完整修订稿",
                   "DECISION: KEEP\n复核理由"]
        calls = []

        def fake(prompt, response, effort, timeout):
            self.assertEqual(list(response.parent.iterdir()), [])
            self.assertNotIn(self.root, response.parents)
            self.assertIn("试写任务的唯一码", prompt)
            self.assertNotIn(str(self.task), prompt)
            self.assertNotIn("无关文件的唯一码", prompt)
            for previous in results[:len(calls)]:
                self.assertIn(previous, prompt)
            response.write_text(results[len(calls)], encoding="utf-8", newline="\n")
            calls.append((effort, timeout))

        result = studio_auto.run_auto(self.run, self.task, timeout=12, transport=fake)
        self.assertEqual(calls, [(value, 12) for value in ("medium", "low", "medium", "low", "medium")])
        self.assertEqual(result["status"], "candidate_ready")
        self.assertEqual(result["author_acceptance"], "pending")
        self.assertEqual(Path(result["candidate"]).read_text(encoding="utf-8"), "完整修订稿")
        self.assertEqual(studio_auto.run_auto(self.run, self.task, transport=fake), result)
        self.assertEqual(len(calls), 5)

    def test_explicit_retry_preserves_completed_stage_and_responds_in_fresh_directory(self):
        attempts = []

        def fail_draft(prompt, response, effort, timeout):
            if effort == "medium":
                response.write_text("已完成的构思", encoding="utf-8")
                return
            attempts.append(response)
            response.write_text("失败时留下的部分答复", encoding="utf-8")
            raise studio_auto.CodexError("模拟超时")

        with self.assertRaisesRegex(studio_auto.CodexError, "draft.*2 次"):
            studio_auto.run_auto(self.run, self.task, retries=1, transport=fail_draft)
        self.assertEqual(len(attempts), 2)
        self.assertNotEqual(attempts[0].parent, attempts[1].parent)
        self.assertFalse((self.run / "draft.md").exists())

        def resume(prompt, response, effort, timeout):
            self.assertIn("已完成的构思", prompt)
            content = "恢复后的初稿" if effort == "low" else "DECISION: KEEP\n通过理由"
            response.write_text(content, encoding="utf-8")

        result = studio_auto.run_auto(self.run, self.task, transport=resume)
        self.assertEqual(result["source_stage"], "draft")
        self.assertEqual((self.run / "plan.md").read_text(encoding="utf-8"), "已完成的构思")
        self.assertFalse((self.run / "revision.md").exists())

    def test_stale_input_is_rejected_before_model_invocation(self):
        action = studio_run.next_action(self.run, self.task)
        self.task.write_text("任务在分配发出后被修改", encoding="utf-8")
        with self.assertRaisesRegex(studio_run.StudioError, "未发送"):
            studio_auto.build_prompt(action)

    def prepare_packet(self):
        prior = self.root / "前文.md"
        prior.write_text("候选结尾\n", encoding="utf-8")
        packet = self.root / "已发输入.md"
        task_inputs.build(Namespace(task=self.task, skill=self.task, input=["prior=" + str(prior)],
                                    output=packet, lesson=[], material=[], catalog=None))
        return prior, packet

    def test_changed_source_blocks_dispatch_but_explicit_snapshot_remains_readable(self):
        prior, packet = self.prepare_packet()
        prior.write_text("另一个结尾", encoding="utf-8")
        action = studio_run.next_action(self.run, packet)
        with self.assertRaisesRegex(studio_run.StudioError, "selected_input_changed"):
            studio_auto.build_prompt(action)
        self.assertIn("候选结尾", studio_auto.build_prompt(action, frozen_input=True))

    def test_returned_text_is_preserved_when_source_changes_during_call(self):
        prior, packet = self.prepare_packet()
        def change_while_writing(prompt, response, effort, timeout):
            prior.write_text("改写后的结尾", encoding="utf-8")
            response.write_text("基于旧稿的构思", encoding="utf-8")
        with self.assertRaisesRegex(studio_run.StudioError, "回稿未进入下一阶段"):
            studio_auto.run_auto(self.run, packet, transport=change_while_writing)
        self.assertFalse((self.run / "plan.md").exists())
        saved, = self.run.glob("unsubmitted-plan-*.md")
        self.assertEqual(saved.read_text(encoding="utf-8"), "基于旧稿的构思")

    def test_book_task_is_rejected_before_model_invocation(self):
        from unittest.mock import Mock

        official = self.root / "Novel_Studio_Rebuild" / "BOOK_FAKE" / "任务.md"
        official.parent.mkdir(parents=True)
        official.write_text("不应发送", encoding="utf-8")
        transport = Mock()
        with self.assertRaises(studio_run.StudioError):
            studio_auto.run_auto(self.run, official, transport=transport)
        transport.assert_not_called()

    @patch("studio_auto.locate_codex", return_value="test-codex")
    @patch("studio_auto.subprocess.run")
    def test_codex_transport_uses_utf8_stdin_read_only_and_final_response(self, run, locate):
        response = self.root / "response.md"

        def fake_process(command, **options):
            self.assertEqual(command[:2], ["test-codex", "exec"])
            self.assertEqual(command[command.index("--sandbox") + 1], "read-only")
            self.assertEqual(command[command.index("--model") + 1], "gpt-6.3-astra")
            self.assertIn('model_reasoning_effort="low"', command)
            self.assertIn("--ephemeral", command)
            self.assertIn("--ignore-user-config", command)
            self.assertEqual(command[-3:], ["-o", str(response), "-"])
            self.assertEqual(options["cwd"], self.root)
            self.assertEqual(options["input"], "待写内容".encode("utf-8"))
            self.assertEqual(options["timeout"], 15)
            response.write_text("完成", encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, stderr=b"")

        run.side_effect = fake_process
        studio_auto.run_codex("待写内容", response, "low", 15)
        self.assertEqual(response.read_text(encoding="utf-8"), "完成")
        locate.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
