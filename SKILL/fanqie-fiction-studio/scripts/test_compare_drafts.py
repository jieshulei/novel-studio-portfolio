import json
from pathlib import Path
import tempfile
import unittest

from compare_drafts import prepare, verify


class BlindComparisonTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.out = self.root / "comparison"
        self.task = self.root / "委托.md"
        self.task.write_text("同一场面", encoding="utf-8")
        self.drafts = [self.root / "有署名的文件名.md", self.root / "修订人.md"]
        for i, path in enumerate(self.drafts):
            path.write_bytes(f"第一章\r\n\r\n场面{i}\r\n\r\n第二章\r\n末句".encode("utf-8-sig"))

    def build(self):
        prepare(self.task, self.drafts, self.out)

    def test_versions_and_public_files(self):
        self.build()
        verify(self.out)
        mapping = json.loads((self.out / "private-map.json").read_text(encoding="utf-8"))
        self.assertEqual({str(p) for p in self.drafts}, {v["path"] for v in mapping["drafts"].values()})
        for label, record in mapping["drafts"].items():
            self.assertEqual(Path(record["path"]).read_bytes(), (self.out / "read" / f"{label}.md").read_bytes())
        self.assertEqual({"候选01.md", "候选02.md", "读后记录.md"}, {p.name for p in (self.out / "read").iterdir()})
        with self.assertRaises(ValueError):
            self.build()
        (self.out / "read" / "候选01.md").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "盲稿"):
            verify(self.out)

    def test_refuses_incomplete_or_unsigned_input_problems(self):
        for data in [self.drafts[1].read_bytes(), b"  ", "模型：测试\n正文".encode()]:
            self.drafts[0].write_bytes(data)
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.build()
            self.assertFalse(self.out.exists())

    def test_changed_original_and_mismatched_record(self):
        self.build()
        note = self.out / "read" / "读后记录.md"
        note.write_text("其他批次", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "编号"):
            verify(self.out)
        self.task.write_text("新任务", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "来源版本"):
            verify(self.out)


if __name__ == "__main__":
    unittest.main()
