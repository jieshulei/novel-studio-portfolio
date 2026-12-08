"""Exercise candidate archiving with real writer bundles and review receipts."""

from argparse import Namespace
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from studio_run import StudioError
from task_inputs import bind_review, build
from unit_delivery import receive, resume


class UnitDeliveryTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="delivery-check-", dir=Path.cwd())
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name).resolve()
        self.root = self.directory / "候选序列"
        self.method = self.write(self.directory / "方法.md", "分开已发生与待决定。\n")

    @staticmethod
    def write(path, text):
        path.write_text(text, encoding="utf-8")
        return path

    def sources(self, name, extra=(), *, review_decision="审读结论。", prose_range="", role="task"):
        working = self.directory / name
        working.mkdir(parents=True)
        task = self.write(working / "TASK.md", "本次完成独立试写，不涉及正式书。\n")
        bundle = working / "INPUT.md"
        build(Namespace(task=task, skill=self.method, input=list(extra), lesson=[], material=[], output=bundle))
        prose = self.write(working / "正文.md", "第一段发生了交付。\n第二段发生了告别。\n")
        review = self.write(working / "REVIEW.md", review_decision + "\n已读独立正文中的交付与告别。\n")
        bind_review(Namespace(review=review, input=[f"prose={prose}{prose_range}", f"{role}={bundle}"]))
        handoff = self.write(working / "HANDOFF.json", json.dumps({
            "stop_point": "人物在店门口告别。",
            "happened": ["第一批货已交付"],
            "pending_payoffs": ["第二批订货尚未交付"],
            "author_decisions": ["是否把门店搬到学校旁"],
        }, ensure_ascii=False))
        return bundle, prose, review, handoff

    def accept(self, unit, source, **kwargs):
        return receive(self.root, unit, *source, "主笔甲", "审读乙", **kwargs)

    def test_archives_exact_candidate_and_continues_with_selected_prior(self):
        self.assertEqual(resume(self.root), {"status": "empty", "next_unit": 1})
        first = self.sources("第六章")
        received = self.accept(1, first, label="第六章")
        self.assertEqual(received["status"], "received")
        self.assertEqual(received["author_acceptance"], "pending")
        self.assertEqual(Path(received["candidate"]).read_bytes(), first[1].read_bytes())
        self.assertEqual(resume(self.root)["handoff"]["pending_payoffs"], ["第二批订货尚未交付"])
        next_inputs = [received["next_input"][0] + "#L2-L2", received["next_input"][1]]
        later = self.sources("第七章", next_inputs)
        advanced = self.accept(2, later, label="第七章")
        for path in first:
            path.unlink()
        self.assertEqual(resume(self.root)["unit"], 2)
        self.assertEqual(resume(self.root)["next_unit"], 3)
        self.assertEqual(Path(advanced["candidate"]).read_bytes(), later[1].read_bytes())

    def test_requires_current_full_prose_and_input_binding_before_archiving(self):
        partial = self.sources("局部审读", prose_range="#L1-L1")
        with self.assertRaisesRegex(StudioError, "缺少 prose"):
            self.accept(1, partial)
        taskless = self.sources("缺输入审读", role="prior")
        with self.assertRaisesRegex(StudioError, "缺少 task"):
            self.accept(1, taskless)
        modified = self.sources("改稿")
        self.write(modified[1], "已修改的原文。\n")
        with self.assertRaisesRegex(StudioError, "已变化"):
            self.accept(1, modified)
        self.assertEqual(resume(self.root)["status"], "empty")

    def test_retry_keeps_original_and_refuses_modified_archive(self):
        first = self.sources("稿件")

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(lambda _: self.accept(1, first)["status"], range(2)))
        self.assertCountEqual(statuses, ["received", "already_received"])
        with self.assertRaisesRegex(StudioError, "不同接回"):
            self.accept(1, first, label="另一个标题")
        entry = resume(self.root)
        self.write(Path(entry["candidate"]), "篡改历史候选。\n")
        with self.assertRaisesRegex(StudioError, "已接回的文件发生变化"):
            resume(self.root)

    def test_unresolved_independence_and_continuity_stop_receive(self):
        revision = self.sources("待修改", review_decision="DECISION: REVISE")
        with self.assertRaisesRegex(StudioError, "仍要求修订"):
            self.accept(1, revision)
        first = self.sources("第一份")
        with self.assertRaisesRegex(StudioError, "实际执笔者和独立审读者"):
            receive(self.root, 1, *first, "主笔", " 主笔 ")
        self.accept(1, first)
        second = self.sources("没有前情")
        with self.assertRaisesRegex(StudioError, "缺少 prior"):
            self.accept(2, second)
        self.assertEqual(resume(self.root)["unit"], 1)

    def test_requires_revision_even_with_trailing_whitespace(self):
        revision = self.sources("审读标记含尾随空白", review_decision="DECISION: REVISE  ")
        with self.assertRaisesRegex(StudioError, "仍要求修订"):
            self.accept(1, revision)
        self.assertEqual(resume(self.root)["status"], "empty")

    def test_source_changes_and_handoff_misclassification_are_rejected(self):
        first = self.sources("初次")
        self.write(self.method, "实际方法已改。\n")
        with self.assertRaisesRegex(StudioError, "已变化"):
            self.accept(1, first)
        updated = self.sources("重新组包")
        handoff = json.loads(updated[-1].read_text(encoding="utf-8"))
        handoff["author_decisions"] = handoff["happened"]
        self.write(updated[-1], json.dumps(handoff, ensure_ascii=False))
        with self.assertRaisesRegex(StudioError, "条目重复"):
            self.accept(1, updated)

    def test_cli_resume_new_root_creates_nothing(self):
        cli = Path(__file__).with_name("unit_delivery.py")
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", str(cli), "resume", str(self.root)],
                              capture_output=True, encoding="utf-8", check=True)
        self.assertFalse(self.root.exists())
        self.assertEqual(json.loads(proc.stdout)["next_unit"], 1)

    def test_formal_book_sources_stay_read_only_and_candidate_is_isolated(self):
        book = self.directory / "Novel_Studio_Rebuild" / "BOOK_3K_AI"
        originals = self.sources(book / "REVIEW" / "原始回稿")
        before = [path.read_bytes() for path in originals]
        self.root = book / "chapters" / "current" / "接回"
        with self.assertRaisesRegex(StudioError, "独立子目录"):
            self.accept(1, originals)
        self.assertFalse(self.root.exists())
        self.root = book / "chapters" / "candidates" / "本次指定候选"
        candidate = self.accept(1, originals)["candidate"]
        self.assertTrue(Path(candidate).is_relative_to(self.root))
        self.assertEqual(before, [path.read_bytes() for path in originals])
        self.assertEqual(resume(self.root)["author_acceptance"], "pending")


if __name__ == "__main__":
    unittest.main()
