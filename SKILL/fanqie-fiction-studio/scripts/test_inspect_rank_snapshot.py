import json, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name('inspect_rank_snapshot.py')

def page(url='a', status='ok', time='T1'):
    return {'url': url, 'status': status, 'stats_time': time}
def row(book='1', url='a', time='T1', **kw):
    return dict({'source_url': url, 'stats_time': time, 'book_id': book, 'gender': 'male', 'category': 'urban', 'category_id': '1', 'list_type': 'read', 'title': 'Literal [x]', 'abstract': '', 'position': 1, 'read_count': 10}, **kw)

class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=SCRIPT.parent); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); self.src = self.root/'in.json'; self.out = self.root/'out.json'
    def run_script(self, data, *args, output=None):
        self.src.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        return subprocess.run([sys.executable, str(SCRIPT), str(self.src), '--output', str(output or self.out), *args], capture_output=True, text=True)
    def result(self): return json.loads(self.out.read_text(encoding='utf-8'))
    def test_failed_conflicting_unattributed(self):
        d={'pages':[page(),page('b','failed'),page('c'),page('c','failed')], 'rows':[row(),row('2','b'),row('3','c'),row('4','missing')]}
        self.assertEqual(self.run_script(d).returncode,0)
        x=self.result(); self.assertEqual(x['matched_entries'],1)
        self.assertEqual(x['warnings']['isolated_rows'],{'unattributed':1,'failed_page':1,'conflicting_page':1,'period_mismatch_or_missing':0})
    def test_mixed_period_and_explicit_selection(self):
        d={'pages':[page(),page('b',time='T2')], 'rows':[row(),row('2','b','T2')]}
        self.assertNotEqual(self.run_script(d).returncode,0); self.assertFalse(self.out.exists())
        self.assertEqual(self.run_script(d,'--stats-time','T2').returncode,0)
        x=self.result(); self.assertEqual(x['matched_entries'],1); self.assertEqual(x['warnings']['other_period_rows_excluded'],1)
    def test_invalid_data_leaves_no_file(self):
        for d in ({'pages':[], 'rows':[1]}, {'pages':[None], 'rows':[]}, [], {'pages':[page()], 'rows':[row(read_count=float('nan'))]}, {'pages':[page()], 'rows':[row(read_count=float('inf'))]}, {'pages':[page()], 'rows':[row(extra=float('-inf'))]}):
            with self.subTest(d=d):
                self.assertNotEqual(self.run_script(d).returncode,0); self.assertFalse(self.out.exists())
    def test_unknown_counts_and_scope_dedup(self):
        rows=[row(),row('1',list_type='new',position=2),row('2',read_count=None),row('3',read_count='unknown'),row('4',read_count=-1),row('5',title='other')]
        d={'pages':[page()], 'rows':rows}
        self.assertEqual(self.run_script(d,'--query','[x]','--sample-size','2').returncode,0)
        x=self.result(); self.assertEqual(x['matched_entries'],5); self.assertEqual(x['matched_unique_book_ids'],4); self.assertEqual(len(x['samples']),2)
        self.assertEqual(x['warnings']['unknown_read_count_entries'],3)
        self.assertEqual(sum(g['valid_read_count_entries'] for g in x['groups']),2)
        self.assertEqual(len(next(s for s in x['samples'] if s['book_id']=='1')['appearances']),2)
    def test_missing_parent_publish_failure(self):
        result = self.run_script({'pages':[page()], 'rows':[row()]}, output=self.root/'missing'/'out.json')
        self.assertNotEqual(result.returncode, 0); self.assertFalse((self.root/'missing').exists())
        self.assertFalse(list(self.root.glob('.rank-snapshot-*')))
    def test_existing_and_input_protected(self):
        d={'pages':[page()], 'rows':[row()]}; self.out.write_text('keep')
        self.assertNotEqual(self.run_script(d).returncode,0); self.assertEqual(self.out.read_text(),'keep'); self.assertFalse(list(self.root.glob('.rank-snapshot-*')))
        self.assertNotEqual(self.run_script(d,output=self.src).returncode,0); self.assertEqual(json.loads(self.src.read_text()),d)

if __name__ == '__main__': unittest.main()
