from pathlib import Path
import tempfile
import json
import unittest
from dataclasses import replace
from unittest.mock import patch
import recall
from studio import recall_demo


class MemoryTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.path=self.root/'稿 件.md'
        self.path.write_bytes('标题\r\n蓝色收音机待修。\r\n明天验货。\r\n蓝色收音机已经修好。'.encode())
        self.e=recall.chapter(self.path,1,2,3)
        self.out=self.root/'task'

    def test_future_is_not_evidence(self):
        before=recall_demo('旧目录第七页在哪里',3)
        after=recall_demo('旧目录第七页在哪里',4)
        self.assertNotIn('夹层',str(before))
        self.assertIn('夹层',str(after))
        self.assertIn('后文',str(before['skipped']))

    def test_old_plan_and_candidate(self):
        for state in ('retired','candidate','plan'):
            e=replace(self.e,status=state)
            self.assertFalse(recall.Index([e],1).search('收音机'))
            self.assertTrue(recall.Index([e],1,'all').search('收音机'))

    def test_conflicting_current(self):
        with self.assertRaises(ValueError):
            recall.Index([self.e,replace(self.e,start=4,end=4)],1)

    def test_overlap(self):
        with self.assertRaises(ValueError):
            recall.Index([self.e,replace(self.e,number=2,start=3,end=4)],1)

    def test_no_hit_no_task(self):
        with self.assertRaises(ValueError):
            recall.package(recall.Index([self.e],1),'紫色天空',self.out)
        self.assertFalse(self.out.exists())

    def test_reject_baseline(self):
        for mode in ['recent','all']:
            with self.assertRaises(ValueError):
                recall.package(recall.Index([self.e],1,mode),'收音机',self.out)

    def test_stale_read(self):
        index=recall.Index([self.e],1)
        self.path.write_text('原文已修改',encoding='utf8')
        with self.assertRaises(ValueError):
            index.search('收音机')
        with self.assertRaises(ValueError):
            recall.Index([self.e],1)

    def test_no_overwrite(self):
        self.out.mkdir()
        with self.assertRaises(FileExistsError):
            recall.package(recall.Index([self.e],1),'收音机',self.out)

    def test_version_changed_between_build_and_check(self):
        build=recall.task_inputs.build
        def change(args):
            build(args)
            self.path.write_text('另一个版本',encoding='utf8')
        with patch.object(recall.task_inputs,'build',change):
            with self.assertRaises(ValueError):
                recall.package(recall.Index([self.e],1),'收音机',self.out)
        self.assertFalse((self.out/'input.md').exists())

    def test_crlf_receipt(self):
        entries=[self.e,replace(self.e,number=2,start=4,end=4)]
        recall.package(recall.Index(entries,1),'收音机',self.out)
        content=(self.out/'input.md').read_text(encoding='utf8')
        self.assertTrue(recall.task_inputs.check_content(content)['ok'])
        self.assertIn('蓝色收音机待修',content)
        self.assertNotIn('蓝色收音机已经修好',content)

    def test_manifest_change_requires_new_packet(self):
        manifest=self.root/'book.json'
        manifest.write_text(json.dumps([dict(file=self.path.name,number=1,start=2,end=3,
                                           status='current',sha256=self.e.digest)]),encoding='utf8')
        recall.package(recall.from_manifest(manifest,1),'收音机',self.out)
        self.assertTrue(recall.verify_packet(self.out,manifest)['verified'])
        manifest.write_text('[]',encoding='utf8')
        with self.assertRaises(ValueError):
            recall.verify_packet(self.out,manifest)

    def test_task_consumed_without_future(self):
        import studio_run, studio_auto
        recall.package(recall.Index(recall.demo_entries(),3),'旧目录第七页在哪里',self.out)
        action=studio_run.next_action(self.root/'run',self.out/'input.md',check_sources=True)
        prompt=studio_auto.build_prompt(action)
        self.assertEqual(action['stage'],'plan')
        self.assertIn('旧目录少了第七页',prompt)
        self.assertNotIn('夹层',prompt)
        self.assertNotIn('RETIRED_STORY',prompt)
