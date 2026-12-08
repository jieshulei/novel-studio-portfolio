import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import prepare_unit
import task_inputs


class PrepareUnitTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="unit-check-", dir=Path.cwd())
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.book = self.root / "book"
        self.task = self.put("task.md", "围绕这次主动邀请写完整来回。\n")
        self.output = self.root / "input.md"
        self.first = "# 第001章 上一次\n\n她主动发出邀请。\n"
        self.last = "# 第002章 眼前\n\n她正等他回话。\n"
        self.prose = self.put("book/chapters/current.md", f"# 连读稿\n\n{self.first}\n---\n\n{self.last}")
        self.put("book/chapters/1.md", self.first)
        self.put("book/chapters/2.md", self.last)
        self.old = self.put("book/chapters/old.md", "# 第001章 旧稿\n\n早已弃用的措辞。\n")
        self.read = self.put("book/READ.md", "# 阅读\n\n当前[001—002全文](chapters/current.md)。\n\n"
                             "## 分章\n| 001 | [001](chapters/1.md) |\n| 002 | [002](chapters/2.md) |\n"
                             "## 旧稿\n[旧连读](chapters/old.md)\n")
        self.put("book/CURRENT_TASK.md", "# 状态\n\n## 下一单元｜接续\n\n写完这次会面便停。\n")
        self.put("book/HANDOFF.md", "# 交接\n\n## 当前未兑与停止点\n\n停在002，彼此尚未说定。\n")

    def put(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8", newline="\n")
        return path

    def prepare(self, **overrides):
        defaults = dict(task=self.task, output=self.output, book=self.book, prose=None, stop_at=None,
                        previous=[], input=[], intent=[], no_method=False, catalog=None, tag=[], material=[])
        return prepare_unit.prepare(argparse.Namespace(**(defaults | overrides)))

    def bundle(self):
        return self.output.read_text(encoding="utf-8")

    def test_picks_current_ending_and_requested_older_scene(self):
        extra = self.put("book/characters.md", "先前许诺。\n其他事。\n")
        result = self.prepare(previous=[1], input=[f"facts={extra}#L1-L1"], intent=["节奏"])
        self.assertTrue(result["source_check"]["ok"])
        for line in ("她正等他回话", "她主动发出邀请", "彼此尚未说定", "先前许诺", "决定展开、略叙和兑现"):
            self.assertIn(line, self.bundle())
        for line in ("早已弃用的措辞", "其他事。"):
            self.assertNotIn(line, self.bundle())
        self.prose.write_text("# 第001章 改稿\n\n改变了已选择的承接。", encoding="utf-8")
        self.assertFalse(task_inputs.check(argparse.Namespace(artifact=self.output))["ok"])

    def test_refuses_wrong_versions_and_ambiguous_current_links(self):
        with self.assertRaisesRegex(ValueError, "不一致"):
            self.prepare(prose=self.old)
        with self.assertRaisesRegex(ValueError, "并非 READ"):
            self.prepare(input=[f"prior={self.old}"])
        self.put("book/chapters/alternate.md", self.first + "\n" + self.last)
        self.read.write_text("# 阅读\n[全文](chapters/current.md) [全本连读](chapters/alternate.md)\n",
                             encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "不唯一"):
            self.prepare()
        self.assertFalse(self.output.exists())
        self.assertTrue(self.prepare(prose=self.prose)["ok"])

    def test_refuses_current_split_or_stop_conflicts(self):
        self.put("book/chapters/2.md", "# 第002章 眼前\n\n换了一版。\n")
        with self.assertRaisesRegex(ValueError, "分章原文不同"):
            self.prepare()
        self.put("book/HANDOFF.md", "## 当前未兑与停止点\n停在001。\n")
        with self.assertRaisesRegex(ValueError, "停点"):
            self.prepare()
        self.assertFalse(self.output.exists())

    def test_independent_zero_sources_and_explicit_candidate(self):
        result = self.prepare(book=None, output=None)
        self.assertEqual(result["selected"], [])
        self.assertFalse(self.output.exists())
        candidate = self.put("candidate.md", "### 第一章　上一次\n\n她主动发出邀请。\n\n"
                             "### 第二章　眼前\n\n她正等他回话。\n")
        self.prepare(book=None, prose=candidate, stop_at=2)
        self.assertIn("她正等他回话", self.bundle())
        self.assertNotIn("她主动发出邀请", self.bundle())
        with self.assertRaisesRegex(ValueError, "output_exists"):
            self.prepare(book=None)

    def test_catalog_recall_and_explicit_attachment_of_verified_anchor(self):
        anchor = self.put("sample.md", "报价后对方提出第二个条件。\n")
        record = {"id": "rhythm-case", "kind": "rhythm", "title": "议价过程", "tags": ["兑现"],
                  "when_to_use": "发生条件交换时。", "body": "展开改变决策的一回。",
                  "sources": [{"input": f"research={anchor}",
                               "selected_sha256": hashlib.sha256(anchor.read_bytes()).hexdigest()}]}
        catalog = self.put("catalog.json", json.dumps({"schema": 1, "materials": [record]}, ensure_ascii=False))
        result = self.prepare(book=None, output=None, catalog=catalog, tag=["兑现"], intent=["节奏"])
        self.assertEqual([entry["id"] for entry in result["catalog_suggestions"]], ["rhythm-case"])
        self.prepare(book=None, catalog=catalog, material=["rhythm-case"])
        self.assertIn("发生条件交换时", self.bundle())
        self.assertIn("报价后对方提出第二个条件", self.bundle())
        self.put("sample.md", "原段已被改写。\n")
        with self.assertRaisesRegex(ValueError, "原段已变化"):
            self.prepare(book=None, output=None, catalog=catalog, material=["rhythm-case"])


if __name__ == "__main__":
    unittest.main()
