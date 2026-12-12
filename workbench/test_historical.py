import tempfile
from pathlib import Path
import unittest
import historical


class HistoricalTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        self.files=[self.base/f'{i}.md' for i in range(3)]
        for i,p in enumerate(self.files):
            p.write_text(f'# {i}\n测试行{i}',encoding='utf8')
        self.job=self.base/'job'

    def run_case(self,replies,**kwargs):
        calls=[]
        def fake(prompt,path,effort,timeout):
            calls.append((effort,prompt))
            path.write_text(replies[len(calls)-1],encoding='utf8')
        result=historical.execute(self.job,self.files,transport=fake,**kwargs)
        return result,calls

    def test_resume_and_integrity(self):
        before=[p.read_bytes() for p in self.files]
        targets,calls=self.run_case(['意见\nSELECT 2','# 标题\n'+'甲'*2200,'复核'])
        self.assertEqual(targets,[2])
        self.assertEqual([s for s,p in calls],['medium','low','medium'])
        self.assertEqual(self.run_case([])[1],[])
        self.assertEqual(before,[p.read_bytes() for p in self.files])
        (self.job/'review.md').write_text('invalid')
        with self.assertRaises(ValueError):
            self.run_case([])

    def test_sequence_independent_and_length(self):
        targets,calls=self.run_case(['诊断词\nSELECT 3','独立意见\nSELECT 2','短稿','复核'],sequence=True)
        self.assertNotIn('诊断词',calls[1][1])
        self.assertIn('诊断词',calls[2][1])
        self.assertEqual(targets,[2])
        self.assertEqual(historical.c.load(self.job/'result.json')['length_issues'],[2])

    def test_reject_context(self):
        with self.assertRaises(ValueError):
            self.run_case(['意见\nSELECT 1'])

    def test_no_revision(self):
        selected,calls=self.run_case(['无需修改\nSELECT NONE'])
        self.assertEqual(selected,[])
        self.assertEqual(len(calls),1)
