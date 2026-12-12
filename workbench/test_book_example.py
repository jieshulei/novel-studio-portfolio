"""Regression checks for the actual, saved public example. No model calls."""
import hashlib
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent


class SavedExample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.book = json.loads((ROOT / 'book-example.json').read_text(encoding='utf8'))
        cls.old = cls.book['runs']['recall']
        cls.new = cls.book['runs']['checked']

    def test_same_draft_different_review(self):
        for stage in ('plan', 'draft'):
            self.assertEqual(self.old['stages'][stage], self.new['stages'][stage])
            event = next(e for e in self.new['events'] if e['stage'] == stage)
            self.assertEqual(event['source'], 'reused')
            raw = self.old['stages'][stage]
            self.assertIn(event['sha256'], {
                hashlib.sha256(s.encode()).hexdigest()
                for s in (raw, raw.replace('\n', '\r\n'))
            })
        self.assertFalse(self.old['decisions'])
        self.assertIn('作者取消归还备用钥匙的后续情节。', self.new['decisions'])
        self.assertEqual(self.old['stages']['review'].splitlines()[0], 'DECISION: KEEP')
        self.assertEqual(self.new['stages']['review'].splitlines()[:2],
                         ['DECISION: REVISE', 'ROUTE: FACT'])
        self.assertEqual(self.new['stages']['final-review'].splitlines()[0], 'DECISION: KEEP')

    def test_only_cancelled_action_removed(self):
        draft = self.new['stages']['draft'].splitlines()
        revised = self.new['stages']['revision'].splitlines()
        self.assertEqual(len(draft), len(revised))
        [(before, after)] = [(a, b) for a, b in zip(draft, revised) if a != b]
        self.assertIn('那把要等见了档案员再还', before)
        self.assertNotIn('备用钥匙', '\n'.join(revised))
        anchor = '店主从腰间解下一串钥匙'
        self.assertIn(anchor, after)
        self.assertEqual(before.partition(anchor)[2], after.partition(anchor)[2])

    def test_browser_uses_same_evidence(self):
        html = (ROOT / 'index.html').read_text(encoding='utf8')
        data, _ = json.JSONDecoder().raw_decode(html.split('const DATA=', 1)[1])
        self.assertEqual(data['book'], self.book)
        self.assertIn('id="caseDialog"', html)
