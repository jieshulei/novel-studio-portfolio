import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

import reviewer
import evaluate_review
from studio import diagnose, load, ROOT, task_inputs


class ReviewTests(unittest.TestCase):
    def test_saved_trials(self):
        for name,cases in [('development',evaluate_review.CASES),('holdout',evaluate_review.HOLDOUT)]:
            data=load(ROOT/(name+'.json'))
            self.assertEqual([(r['name'],r['text'],r['target']) for r in data['rows']],cases)
            self.assertEqual(sum(r['match'] for r in data['rows']),data['matches'])
            for row in data['rows']:
                r=row['review']
                self.assertEqual(r['quote'],row['text'].splitlines()[r['line']-1])
                self.assertEqual(r['action']==row['target'],row['match'])
                self.assertEqual(reviewer.evidence(row['text'].splitlines())[0],r['rule'])

    def test_empty_no_inference(self):
        self.assertEqual(reviewer.check(' ',0,'unused')['calls'],0)

    def test_bad_source_does_not_pass(self):
        for i in (0,True,3,'1'):
            result=reviewer.check('第一行',0,'test',lambda *_:dict(line=i,verdict='NEW',reason='x'))
            self.assertEqual(result['action'],'missing')

    def test_invalid_response(self):
        def broken(*_):
            raise ValueError()
        self.assertTrue(reviewer.check('一行',0,'test',broken)['invalid'])

    def test_model_cannot_force_keep(self):
        result=reviewer.check('只有收尾。',0,'test',lambda *_:dict(line=1,verdict='NEW',reason='推测'))
        self.assertEqual(result['action'],'plot')
        self.assertIn('guard',result)

    def test_reference_only_when_requested(self):
        for action in ('missing','plot','keep'):
            with tempfile.TemporaryDirectory() as tmp,patch.object(reviewer,'check',return_value=dict(action=action)):
                result=diagnose(Path(tmp),'结果记录',0,'test')
                path=Path(tmp)/'case-input.md'
                self.assertEqual(path.exists(),action=='plot')
                if path.exists():
                    content=path.read_text(encoding='utf-8')
                    self.assertTrue(task_inputs.check_content(content)['ok'])
                    self.assertNotIn('UNUSED_ANCHOR',content)
                    self.assertIn('research.md',result['sources'])
