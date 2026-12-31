"""Isolated checks of the transition from review to private shelf."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from argparse import Namespace
import reviewed as r
from task_inputs import bind_review, build

class ReviewTests(unittest.TestCase):
    def test_portfolio_rejects_real_identity_checks_without_reading_home(self):
        with patch.object(Path, "home", side_effect=AssertionError("private home access")):
            for identity in ("demo/low@00000000-0000-0000-0000-000000000000", "external/demo@one"):
                with self.assertRaisesRegex(ValueError, "独立展示版禁用"):
                    r.session_config(identity)

    def test_regression_and_restart(self):
        old = [["第一章 旧",["原文"]],["第二章 续",["原文二"]]]
        new = r.parse_text("# 第一章　见面\n\n再见。")
        self.assertEqual(r.merge(old,new,False,1), [new[1],old[1]])
        self.assertEqual(r.merge(old,new,True,1), [new[1]])
        self.assertEqual(len(r.merge(old,{3:["第三章 新",["续读"]]},False,3)),3)
        with self.assertRaises(ValueError):
            r.merge(old,{4:new[1]},False,4)
        with self.assertRaises(ValueError):
            r.parse_text("# 第一章 见面\n全文\n# 第三章 分开\n全文")

    def test_roles(self):
        with patch.object(r,"session_config",side_effect=lambda identity: identity.split("@")):
            for writer, reviewer in [("gpt-6.3-astra/high@one","gpt-6.3-astra/high@two"),
                                     ("gpt-6.3-astra/low@one","gpt-6.3-astra/low@one"),
                                     ("gpt-6.2-sol/low@one","gpt-6.3-astra/medium@two")]:
                with self.assertRaises(ValueError):
                    r.check_roles("sample-red",writer,reviewer)
            r.check_roles("sample-blue","gpt-6.3-astra/low@one","gpt-6.3-astra/medium@two")

    def test_city_draft_exception(self):
        target = Path("Codex_Workspaces/novels/sample-book")
        r.unit_delivery.validate_destination(target/"drafts"/"new")
        for p in [target/"chapters"/"new",target.parent/"其他书"/"drafts"/"new"]:
            with self.assertRaises(r.unit_delivery.StudioError):
                r.unit_delivery.validate_destination(p)

    def test_full_archive_and_reader(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as td:
            tmp = Path(td)
            def write(name,text):
                p = tmp/name
                p.write_text(text, encoding="utf8")
                return p
            src=write("前文.md","旧场景")
            task=write("任务.md","书架 ID sample-red。独立试读。")
            skill=write("方法.md","读原文")
            pack=tmp/"输入.md"
            build(Namespace(task=task,skill=skill,input=["voice="+str(src)],lesson=[],material=[],output=pack))
            prose=write("正文.md","# 第一章 一 & 二\n\nA < B\n\n# 第二章 相遇\n\n再见。")
            review=write("审读.md","DECISION: PASS\n复读第一、二章，人物来意成立。")
            bind_review(Namespace(review=review,input=["prose="+str(prose),"task="+str(pack)]))
            handoff=write("交接.json",json.dumps(dict(stop_point="出门",happened=["遇见"],pending_payoffs=[],author_decisions=[])))
            result=r.unit_delivery.receive(tmp/"receipts",1,pack,prose,review,handoff,"gpt-6.3-astra/low@a","gpt-6.3-astra/medium@b")
            unit=Path(result["receipt"]).parent
            target=tmp/"test.epub"
            with patch.object(r,"session_config",side_effect=lambda identity: identity.split("@")):
                proof=r.prepare("sample-red","书名",target,unit,1,None,True)
                record=dict(epub=str(target),**proof)
                data=r.checked_file(record)
                self.assertEqual(r.read_book(data)[0],["第一章 一 & 二",["A < B"]])
                with self.assertRaisesRegex(ValueError,"ID 不匹配"):
                    r.approved("sample-blue",unit)
                target.write_bytes(r.epub("书名",[["第一章 被改",["未审稿"]]]))
                with self.assertRaisesRegex(ValueError,"build"):
                    r.checked_file(record)
                with self.assertRaisesRegex(ValueError,"EPUB 内容"):
                    r.prepare("sample-red","书名",target,unit,1,None,True)
                (unit/"candidate.md").write_text("被改",encoding="utf8")
                with self.assertRaises(r.unit_delivery.StudioError):
                    r.approved("sample-red",unit)

if __name__ == "__main__":
    unittest.main()
