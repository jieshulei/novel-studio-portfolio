"""Offline regression tests use a temporary database. Run python -B -m unittest test_annotations."""
import json, secrets, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import annotations as api


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root=Path(folder.name)
        self.patch=patch.multiple(api,STATE=root,DB=root/"test.db")
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.a={"id":"test-a","title":"甲","chapters":[["第一章 标题",["同句。","同句。","最后一行"]]]}
        self.b={"id":"test-b","title":"乙","chapters":self.a["chapters"]}
        api.register([self.a,self.b])
        self.note=dict(id=secrets.token_hex(16),op=secrets.token_hex(16),rev=0,book="test-a",
                       version=self.a["versions"][0],chapter=1,start=4,end=7,quote="同句。",
                       body="例子",kind="想改",scope="此处",state="open")

    def test_source_snapshot_and_handoff(self):
        first=api.store(self.note)
        self.assertEqual(first["para"],2)
        self.a["chapters"]=[["第一章 标题",["第一行","修订过的段落"]]]
        api.register([self.a])
        snap=api.api(dict(action="history",id=first["id"]))
        self.assertEqual(snap["page"][1][1],"同句。")
        with api.connection() as db:
            after=api.before_after(db,first,"1:2:2")
        self.assertEqual(after["text"],"修订过的段落")
        self.assertNotEqual(first["version"],after["version"])
        with self.assertRaises(ValueError):
            api.store(dict(self.note,book="test-b",rev=1,op=secrets.token_hex(16)))
        api.register([self.b])
        self.assertEqual(api.api(dict(action="history",id=first["id"]))["page"],snap["page"])

    def test_edits_offline_retry_and_conflict(self):
        original=api.store(self.note)
        self.assertEqual(api.store(self.note),original)
        nxt=dict(original,body="增补意见",op=secrets.token_hex(16))
        edited=api.store(nxt)
        with self.assertRaises(api.Conflict):
            api.store(dict(nxt,op=secrets.token_hex(16),body="并发编辑"))
        self.assertEqual(api.store(self.note),edited)
        api.store(dict(edited,state="trash",op=secrets.token_hex(16)))
        old=api.api(dict(action="history",id=original["id"]))
        self.assertEqual([n["rev"] for n in old["events"]],[3,2,1])
        self.assertEqual(old["events"][-1]["body"],original["body"])
        self.assertTrue(list((api.STATE/"feedback-backups").glob("*.sqlite3")))

    def test_invalid_input_and_script_text(self):
        for fields in [{"quote":"不存在"},{"book":"../bad"},{"rev":False},{"op":"bad"},
                       {"chapter":5},{"version":"0"*64},{"scope":"global"},
                       {"state":"accepted"},{"state":"review"},{"body":"长"*4001}]:
            with self.assertRaises(ValueError):
                api.store(dict(self.note,**fields))
        text="</script><script>example()</script>"
        api.store(dict(self.note,body=text,reply="untrusted"))
        n=api.api({"action":"list"})["notes"][0]
        self.assertEqual(n["body"],text)
        self.assertNotIn("reply",n)

    def test_whole_and_multiple_paragraph(self):
        api.store(dict(self.note,start=2,end=7,quote="。\n同句。"))
        full=api.store(dict(self.note,op=secrets.token_hex(16),id=secrets.token_hex(16),
                            start=0,end=0,quote="",kind="想法",scope="本书"))
        self.assertEqual(full["para"],0)
        self.assertEqual(len(api.api({"action":"list"})["notes"]),2)
