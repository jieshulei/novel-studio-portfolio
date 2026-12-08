"""Exercise source delivery and stale-evidence behavior through the real CLI."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("task_inputs.py")


class InputsTest(unittest.TestCase):
    def setUp(self):
        # Use workspace-local scratch; Windows sandbox temp rename may be denied.
        self.tmp = tempfile.TemporaryDirectory(prefix="input-check-", dir=Path.cwd())
        self.root = Path(self.tmp.name)
        self.task = self.put("任务.md", "只作测试，不写正文。保留直接喜欢与快乐。\n")
        self.skill = self.put("方法.md", "version: test\n不以词频决定好坏。\n")
        self.prose = self.put("原文.md", "前情\n她有自己的打算。\n后续\n")
        self.ledger = self.put("LEDGER.md", "# 经验\n## LL-004 声音\n别把偏爱删掉。\n## LL-005 状态\n已兑要移出待办。\n")
        self.out = self.root / "INPUT.md"

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, content):
        path = self.root / name
        path.write_text(content, encoding="utf-8")
        return path

    def run_cli(self, *args, success=True):
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", str(SCRIPT), *map(str, args)],
                              capture_output=True, encoding="utf-8")
        result = json.loads(proc.stdout)
        self.assertEqual(proc.returncode, 0 if success else 2, proc.stdout + proc.stderr)
        return result

    def build(self, *args, success=True):
        return self.run_cli("build", "--task", self.task, "--skill", self.skill,
                            "--output", self.out, *args, success=success)

    def test_self_contained_selection_and_lesson_without_source_mutation(self):
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.iterdir()}
        result = self.build("--input", f"prior={self.prose}#L2-L2", "--lesson", "LL-004", "--ledger", self.ledger)
        text = self.out.read_text(encoding="utf-8")
        self.assertIn("她有自己的打算。", text)
        self.assertIn("别把偏爱删掉。", text)
        self.assertNotIn("已兑要移出待办。", text)
        self.assertFalse(result["semantic_reading_verified"])
        for name, old in before.items():
            self.assertEqual(hashlib.sha256((self.root / name).read_bytes()).hexdigest(), old)
        self.assertEqual(self.run_cli("check", "--artifact", self.out)["identity"], "same_selected_content")

    def test_method_update_invalidates_existing_input(self):
        self.build()
        self.skill.write_text("新方法\n", encoding="utf-8")
        result = self.run_cli("check", "--artifact", self.out, success=False)
        self.assertTrue(any(item["role"] == "method" for item in result["stale"]))

    def test_outside_range_change_is_visible_but_selected_change_is_stale(self):
        self.build("--input", f"facts={self.prose}#L2-L2")
        self.prose.write_text("前情改变\n她有自己的打算。\n后续\n", encoding="utf-8")
        result = self.run_cli("check", "--artifact", self.out)
        self.assertEqual(len(result["outside_selection"]), 1)
        self.assertEqual(result["literary_acceptance"], "not_assessed")
        self.prose.write_text("前情改变\n她不再愿意同行。\n后续\n", encoding="utf-8")
        self.run_cli("check", "--artifact", self.out, success=False)

    def test_review_binding_then_prose_update_invalidates_review(self):
        review = self.put("REVIEW.md", "合成测试记录；未发生真人阅读或文学验收。\n")
        self.run_cli("bind-review", "--review", review, "--input", f"prose={self.prose}")
        self.run_cli("check", "--artifact", review)
        old = review.read_bytes()
        self.run_cli("bind-review", "--review", review, "--input", f"prose={self.prose}", success=False)
        self.assertEqual(review.read_bytes(), old)
        self.prose.write_text("正文已变\n", encoding="utf-8")
        result = self.run_cli("check", "--artifact", review, success=False)
        self.assertEqual(result["kind"], "review_evidence")

    def test_missing_or_invalid_source_leaves_no_output(self):
        self.build("--input", f"prior={self.prose}#L2-L99", success=False)
        self.assertFalse(self.out.exists())
        self.build("--lesson", "LL-999", "--ledger", self.ledger, success=False)
        self.assertFalse(self.out.exists())

    def test_existing_output_is_not_overwritten_and_body_changes_are_detected(self):
        self.build()
        old = self.out.read_bytes()
        self.build(success=False)
        self.assertEqual(self.out.read_bytes(), old)
        self.out.write_text(self.out.read_text(encoding="utf-8").replace("保留直接喜欢", "删去直接喜欢"), encoding="utf-8")
        result = self.run_cli("check", "--artifact", self.out, success=False)
        self.assertTrue(any(item["reason"] == "artifact_body_changed" for item in result["stale"]))

    def test_deleted_evidence_and_unbound_review_are_not_fresh(self):
        self.build("--input", f"prior={self.prose}")
        self.prose.unlink()
        self.run_cli("check", "--artifact", self.out, success=False)
        review = self.put("未绑定.md", "这份报告未记录来源版本。\n")
        result = self.run_cli("check", "--artifact", review, success=False)
        self.assertEqual(result["error"], "receipt_missing")

    def catalog(self):
        def item(key, kind, tags, body):
            return {"id": key, "title": key, "kind": kind, "tags": tags,
                    "when_to_use": "Only synthetic CLI testing", "body": body,
                    "sources": [{"input": f"research={self.prose}#L2-L2",
                                 "selected_sha256": hashlib.sha256("她有自己的打算。\n".encode("utf-8")).hexdigest()}]}
        self.materials = [item("A", "story", ["喜剧", "伙伴"], "甲误读，乙带来新事实；不得照搬人名。"),
                          item("B", "voice", ["喜剧"], "心理与认真对白交替，不固定句法。")]
        return self.put("materials.json", json.dumps({"schema": 1, "scope": "synthetic", "materials": self.materials}, ensure_ascii=False))

    def test_recall_filters_then_build_delivers_selected_material_and_real_anchor(self):
        catalog = self.catalog()
        found = self.run_cli("recall", "--catalog", catalog, "--kind", "story", "--tag", "喜剧", "--tag", "伙伴")
        self.assertEqual([row["id"] for row in found["candidates"]], ["A"])
        self.build("--catalog", catalog, "--material", "A")
        text = self.out.read_text(encoding="utf-8")
        self.assertIn("甲误读，乙带来新事实", text)
        self.assertIn("她有自己的打算。", text)
        self.assertNotIn("心理与认真对白交替", text)
        self.run_cli("check", "--artifact", self.out)

    def test_catalog_change_tracks_selected_material_not_unrelated_material(self):
        catalog = self.catalog()
        self.build("--catalog", catalog, "--material", "A")
        data = json.loads(catalog.read_text(encoding="utf-8"))
        data["materials"][1]["body"] = "另一材料发生修改。"
        catalog.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        result = self.run_cli("check", "--artifact", self.out)
        self.assertTrue(result["outside_selection"])
        data["materials"][0]["body"] = "被选材料发生修改。"
        catalog.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.run_cli("check", "--artifact", self.out, success=False)

    def test_missing_material_or_missing_anchor_creates_no_output(self):
        catalog = self.catalog()
        self.build("--catalog", catalog, "--material", "missing", success=False)
        self.assertFalse(self.out.exists())
        data = json.loads(catalog.read_text(encoding="utf-8")); data["materials"][0]["sources"] = []
        catalog.write_text(json.dumps(data), encoding="utf-8")
        self.build("--catalog", catalog, "--material", "A", success=False)
        self.assertFalse(self.out.exists())

    def test_old_material_cannot_be_silently_bound_to_changed_prose(self):
        catalog = self.catalog()
        self.prose.write_text("前情\n她被迫同行。\n后续\n", encoding="utf-8")
        result = self.build("--catalog", catalog, "--material", "A", success=False)
        self.assertIn("material_evidence_changed", result["error"])
        self.assertFalse(self.out.exists())

    def test_shared_original_anchor_is_included_once_for_multiple_materials(self):
        catalog = self.catalog()
        result = self.build("--catalog", catalog, "--material", "A", "--material", "B")
        text = self.out.read_text(encoding="utf-8")
        self.assertEqual(text.count("她有自己的打算。"), 1)
        self.assertEqual(result["source_count"], 5)  # task, skill, two materials, one real anchor


if __name__ == "__main__":
    unittest.main()
