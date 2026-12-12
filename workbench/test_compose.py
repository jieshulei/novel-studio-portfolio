import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
import compose as c
import desk


class PipelineTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.index=c.recall.Index(c.recall.demo_entries(),4)
        self.brief=c.HERE/'brief.md'
        self.auth=c.HERE.parent/'interview/fixtures/continuity/handoff-3.json'

    def execute(self,name,answers,**kw):
        calls=[]
        def reply(prompt,path,effort,timeout):
            calls.append(prompt)
            path.write_text(answers[len(calls)-1],encoding='utf8')
        result=c.run(self.root/name,self.brief,self.index,'recall',reply,**kw)
        return result,calls

    def test_versions(self):
        self.assertEqual(len(c.select(self.index,'','recent')),1)
        self.assertEqual({e.number for e,_,_ in c.select(self.index,c.text(self.brief),'recall')},{1,2,3,4})
        with self.assertRaises(ValueError):
            c.select(c.recall.Index(c.recall.demo_entries(),4,'all'),'蓝色','recall')

    def test_recheck_and_resume(self):
        keep='DECISION: KEEP\n测试依据'
        self.execute('old',['测试构思','甲'*2100,keep])
        args=dict(authority=self.auth,replay=self.root/'old')
        result,calls=self.execute('new',['DECISION: REVISE\nROUTE: FACT\n备用钥匙','乙'*2200,keep],**args)
        self.assertEqual(result['status'],'candidate_ready')
        self.assertEqual(result['author_acceptance'],'pending')
        self.assertIn('取消归还备用钥匙',calls[0])
        self.assertIn('回查现行原文',calls[1])
        self.assertEqual(len(calls),3)
        self.assertEqual(self.execute('new',[],**args)[1],[])
        job=self.root/'new'
        self.assertEqual(desk.record(job)['stages']['revision'],'乙'*2200)
        (job/'run/draft.md').write_text('changed')
        with self.assertRaises(ValueError):
            desk.record(job)
        with self.assertRaises(ValueError):
            self.execute('new',[])

    def test_length_blocks_wrong_keep(self):
        keep='DECISION: KEEP\n测试依据'
        result,calls=self.execute('short',['测试构思','# 标题\n'+'甲'*1999,keep,'乙'*3001,keep])
        self.assertEqual(len(calls),5)
        self.assertNotEqual(result['status'],'candidate_ready')
        self.assertFalse((self.root/'short/run/candidate.md').exists())
        self.assertIn('1999',calls[2])

    def test_changed_decision_stops_before_draft(self):
        auth=self.root/'auth.json'
        auth.write_bytes(self.auth.read_bytes())
        def change(prompt,path,effort,timeout):
            path.write_text('plan')
            auth.write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'作者决定已变化'):
            c.run(self.root/'changed',self.brief,self.index,'recall',change,authority=auth)
        self.assertFalse((self.root/'changed/run/draft.md').exists())
