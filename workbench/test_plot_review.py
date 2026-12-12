import tempfile
import unittest
from pathlib import Path
import plot_review as p

class Flow(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.sources=[]
        for n in (5,6,7):
            f=self.root/f'{n}.md'
            f.write_text(f'# {n}\n正文{n}',encoding='utf8')
            self.sources.append(f)
        self.memory=self.root/'memory.json'
        evidence=self.root/'evidence'
        evidence.write_text('早期偏好，答案，其他书，撤销，推测',encoding='utf8')
        row=dict(book='a',chapters=[2],source=evidence.name,sha256=p.sha(evidence.read_bytes()),kind='author',status='active')
        p.c.save(self.memory,[dict(row,quote='早期偏好'),dict(row,quote='答案',chapters=[7]),
            dict(row,book='b',quote='其他书'),dict(row,status='inactive',quote='撤销'),dict(row,kind='model',quote='推测')])
        self.calls=[]
    def fake(self,prompt,out,effort,timeout,**kw):
        self.calls.append((prompt,effort))
        if effort=='low':
            self.assertEqual(kw['model'],'gpt-6.3-astra')
            n=6 if '第6章' in prompt.splitlines()[1] else 7
            answer=f'# {n}\n'+'甲'*(1999 if n==6 else 2100)
        elif '损失复核' in prompt:
            answer='依据\nREPAIR NONE'
        else:
            answer='审读'
        out.write_text(answer,encoding='utf8')
    def execute(self):
        return p.run(self.root/'job',self.sources,5,'a',self.memory,transport=self.fake)
    def test_isolation_repair_and_resume(self):
        result=self.execute()
        self.assertNotIn('早期偏好',self.calls[0][0])
        self.assertNotIn('3000',self.calls[0][0])
        self.assertEqual(p.c.load(self.root/'job/lengths.json')['too_short'],[6,7])
        self.assertIn('早期偏好',self.calls[1][0])
        self.assertEqual(p.preference(self.memory,'a',[6,7]),'早期偏好')
        self.assertEqual(result['repaired'],[6])
        self.assertEqual(result['pending'],[6])
        self.assertEqual(result['versions'][7]['status'],'candidate')
        self.calls=[]
        self.execute()
        self.assertFalse(self.calls)
        self.sources[0].write_text('changed',encoding='utf8')
        with self.assertRaises(ValueError):
            self.execute()
    def test_evidence(self):
        (self.root/'evidence').write_text('changed')
        with self.assertRaises(ValueError):
            p.preference(self.memory,'a',[6,7])
    def test_stop_on_drift(self):
        def drift(*args,**kw):
            self.fake(*args,**kw)
            self.sources[2].write_text('new')
        with self.assertRaisesRegex(ValueError,'运行中'):
            p.run(self.root/'job',self.sources,5,'a',self.memory,transport=drift)
        self.assertFalse((self.root/'job/result.json').exists())
    def test_invalid_scope(self):
        with self.assertRaises(ValueError):
            p.prepare(self.root,[self.sources[0]]*3,5,'a',transport=self.fake)
        self.assertFalse(self.calls)

    def test_patch_bounds(self):
        text='# 标题\n甲乙丙'+'文'*2100
        def change(*pairs):
            return p.apply_edits(text,p.json.dumps([dict(before=a,after=b) for a,b in pairs]))
        self.assertEqual(change(('乙','丁')),text.replace('乙','丁'))
        for edits in [[('文','乙')],[('甲乙','甲'),('乙丙','丙')],[('标题','X')],[('错','X')],[('甲','字'*421)]]:
            with self.assertRaises(ValueError):
                change(*edits)
        with self.assertRaises(ValueError):
            p.apply_edits('# 标题\n'+'文'*3100,'[]')

    def test_bounded_fix_and_restore(self):
        reviews=[]
        def model(prompt,out,effort,timeout,**kw):
            if '输出 JSON 数组' in prompt:
                old,new=('乙','丙') if '核对第' in prompt else ('甲','乙')
                answer=p.json.dumps([dict(before=old,after=new)])
            elif effort=='low':
                n=6 if '第6章' in prompt.splitlines()[1] else 7
                answer=f'# {n}\n甲'+'文'*2200
            elif '损失复核' in prompt:
                reviews.append(prompt)
                answer='证据\nREPAIR 6'
            else:
                answer='审读'
            out.write_text(answer,encoding='utf8')
        job=self.root/'trial'
        result=p.run(job,self.sources,5,'a',transport=model,local_fix=True)
        self.assertEqual(len(reviews),4)
        self.assertEqual(result['pending'],[6])
        self.assertIn('丙',p.c.text(job/'restored-6.md'))
        self.assertEqual(result['versions'][7]['path'],'astra-7.md')
