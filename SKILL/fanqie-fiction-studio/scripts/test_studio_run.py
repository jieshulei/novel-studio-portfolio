"""Check stage ordering, durable resume and guarded local publication."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from studio_run import StudioError, next_action, submit_stage


SCRIPT = Path(__file__).with_name("studio_run.py")


class StudioRunTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="studio-check-", dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.run = self.root / "试写"
        self.task = self.write(self.root / "任务.md", "为虚构故事完成独立场景。\n")

    def write(self, path, content):
        path.write_text(content, encoding="utf-8")
        return path

    def cli(self, expected_exit=0, task=None):
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(SCRIPT), "next", str(self.run), str(task or self.task)],
            capture_output=True,
            encoding="utf-8",
        )
        self.assertEqual(proc.returncode, expected_exit, proc.stdout + proc.stderr)
        return json.loads(proc.stdout)

    def accept(self, stage, content):
        self.assertEqual(self.cli()["stage"], stage)
        return self.write(self.run / f"{stage}.md", content)

    def initial_review(self, decision):
        self.accept("plan", "先安排一次可见的选择。\n")
        draft = self.accept("draft", "人物第一版。\n")
        self.accept("review", f"DECISION: {decision}\n对照选择与回应。\n")
        return draft

    def test_keep_copies_and_resumes_exact_candidate(self):
        first = self.cli()
        self.assertEqual(first["stage"], "plan")
        self.assertEqual(first, self.cli())
        self.assertEqual(first["read"], [str(self.task.resolve())])
        self.assertEqual(first["dependencies"][first["read"][0]], hashlib.sha256(self.task.read_bytes()).hexdigest())
        draft = self.initial_review("KEEP")
        done = self.cli()
        self.assertEqual(done["status"], "candidate_ready")
        self.assertEqual(done["source_stage"], "draft")
        self.assertEqual(done["author_acceptance"], "pending")
        candidate = Path(done["candidate"])
        self.assertEqual(candidate.read_bytes(), draft.read_bytes())
        self.assertEqual(done, self.cli())
        candidate.unlink()
        self.assertEqual(done, self.cli())
        self.assertEqual(candidate.read_bytes(), draft.read_bytes())
        self.write(candidate, "其他候选")
        self.assertEqual(self.cli(2)["status"], "error")
        self.assertEqual(candidate.read_text(encoding="utf-8"), "其他候选")

    def test_revision_branch_rereads_changed_text(self):
        self.initial_review("REVISE")
        revision = self.accept("revision", "人物修订版。\n")
        action = self.cli()
        self.assertEqual(action["stage"], "final-review")
        self.assertIn(str(revision.resolve()), action["read"])
        self.assertFalse((self.run / "candidate.md").exists())
        self.accept("final-review", "DECISION: KEEP\n人物的回应已改变选择。\n")
        done = self.cli()
        self.assertEqual(done["source_stage"], "revision")
        self.assertEqual(Path(done["candidate"]).read_bytes(), revision.read_bytes())

    def test_unresolved_final_review_never_materializes_candidate(self):
        self.initial_review("REVISE")
        self.accept("revision", "人物修订版。\n")
        self.accept("final-review", "DECISION: REVISE\n关键选择仍然缺少原因。\n")
        done = self.cli()
        self.assertEqual(done["status"], "unresolved")
        self.assertFalse((self.run / "candidate.md").exists())
        self.assertEqual(done, self.cli())

    def test_changed_inputs_and_out_of_order_files_are_rejected(self):
        self.cli()
        future = self.write(self.run / "draft.md", "未有构思先提交。\n")
        self.assertIn("未到阶段", self.cli(2)["message"])
        future.unlink()
        plan = self.accept("plan", "构思。\n")
        self.assertEqual(self.cli()["stage"], "draft")
        alternate = self.write(self.root / "替代任务.md", self.task.read_text(encoding="utf-8"))
        self.assertIn("任务路径", self.cli(2, alternate)["message"])
        self.write(plan, "改过的构思。\n")
        self.assertIn("plan.md", self.cli(2)["message"])
        self.write(plan, "构思。\n")
        self.write(self.task, "换任务。\n")
        self.assertIn("内容已变", self.cli(2)["message"])

    def test_invalid_review_can_be_corrected_before_acceptance(self):
        self.accept("plan", "构思。\n")
        self.accept("draft", "初稿。\n")
        review = self.accept("review", "DECISION: KEEP\n")
        self.assertIn("须有依据", self.cli(2)["message"])
        self.assertFalse((self.run / "candidate.md").exists())
        self.write(review, "DECISION: KEEP\n场面完成了原任务的关键选择。\n")
        self.assertEqual(self.cli()["status"], "candidate_ready")

    def test_submit_rejects_stale_or_competing_results(self):
        action = next_action(self.run, self.task)
        src = self.write(self.root / "回执.md", "构思。\n")

        def submit():
            try:
                return submit_stage(self.run, self.task, action, src)["stage"]
            except StudioError as exc:
                return str(exc)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: submit(), range(2)))
        self.assertEqual(results.count("draft"), 1)
        self.assertEqual(sum("已经失效" in result for result in results), 1)
        self.assertEqual((self.run / "plan.md").read_bytes(), src.read_bytes())

    def test_untracked_existing_output_and_protected_paths_refuse_writes(self):
        protected = self.root / "Novel_Studio_Rebuild" / "BOOK_example" / "run"
        with self.assertRaisesRegex(StudioError, "独立试写"):
            next_action(protected, self.task)
        self.assertFalse(protected.exists())
        self.run.mkdir()
        target = self.write(self.run / "draft.md", "目录已有别的稿件。\n")
        self.assertEqual(self.cli(2)["status"], "error")
        self.assertEqual(target.read_text(encoding="utf-8"), "目录已有别的稿件。\n")


if __name__ == "__main__":
    unittest.main()
