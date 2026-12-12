import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from studio import CASE, memory, followup, workflow, load, task_inputs


class Demo(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name)
        self.text = load(CASE/'handoff.json')['pending_payoffs'][0]
        self.prior = dict(id=memory.payoff_id(self.text), text=self.text, origin={'unit': 1})

    def test_omission_becomes_next_task(self):
        r = followup(self.tmp,self.prior,['另一个未结项'],False)
        self.assertEqual(r['tag'],'fact')
        self.assertEqual(json.loads(r['packet'])['pending_payoffs'],[self.text,'另一个未结项'])
        self.assertEqual(r['sha'],hashlib.sha256((self.tmp/'next.json').read_bytes()).hexdigest())

    def test_repeat_no_duplicate(self):
        r = followup(self.tmp,self.prior,[self.text]*2,False)
        self.assertEqual((r['tag'],r['pending']),('keep',[self.text]))

    def test_recovered_fact_activates_only_relevant_lesson(self):
        r=followup(self.tmp,self.prior,[],False)
        self.assertEqual(r['lesson'],['LL-001'])
        text=(self.tmp/'next-input.md').read_text(encoding='utf-8')
        self.assertIn('LL-001',text)
        self.assertNotIn('UNUSED_LESSON',text)
        self.assertIn('handoff.json',r['sources'])
        self.assertTrue(task_inputs.check_content(text)['ok'])
        (self.tmp/'next.json').write_text('{}',encoding='utf-8')
        self.assertFalse(task_inputs.check_content(text)['ok'])

    def test_no_extra_context_on_clean_return(self):
        r=followup(self.tmp,self.prior,[self.text],False)
        self.assertEqual(r['lesson'],[])
        self.assertNotIn('feedback.md',r['sources'])
        self.assertNotIn('handoff.json',r['sources'])

    def test_refuse_unverified_recovery(self):
        with self.assertRaises(ValueError):
            followup(self.tmp,dict(self.prior,text='前章不存在该条目'),[],False)
        self.assertFalse((self.tmp/'next-input.md').exists())

    def test_unproved_no_file(self):
        r = followup(self.tmp,self.prior,[],True)
        self.assertEqual(r['code'],'unproved_happened')
        self.assertFalse((self.tmp/'next.json').exists())

    def test_semantic_limit(self):
        r = followup(self.tmp,self.prior,['录音带柜尚未打开，编号未知。'],False)
        self.assertEqual(len(r['pending']),2)

    def test_diagnosis_changes_input(self):
        for tag,source in [('plot','research.md'),('fact','book/current.md'),('style','feedback.md')]:
            folder=self.tmp/tag
            folder.mkdir()
            result=workflow(folder,tag,'本次反馈 A')
            self.assertIn(source,result['packet'])
            self.assertIn('本次反馈 A',result['packet'])
            self.assertEqual(result['trace'][-1],'candidate_ready')
            self.assertEqual(result['trace'].count('draft'),1)

    def test_stop(self):
        for tag in ('keep','missing'):
            self.assertEqual(workflow(self.tmp,tag,'')['calls'],0)
        self.assertFalse((self.tmp/'run').exists())

    def test_invalid(self):
        with self.assertRaises(ValueError):
            workflow(self.tmp,'unknown','')

if __name__=='__main__':
    unittest.main()
