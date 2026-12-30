import unittest, tempfile
from pathlib import Path
from unittest.mock import patch
import database as db
from ai import analyzer


class Context(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'test.db'
        self.c = db.connect(self.path)
        self.addCleanup(self.c.close)
        self.files = sorted(db.DEMO.glob('*.xlsx'))

    def add(self,i):
        f = self.files[i]
        db.import_snapshot(self.c,f,f.name[:10])
        self.c.commit()

    def history(self):
        return analyzer.dispatch('history',self.path)

    @patch('ai.client._request')
    def test_history(self,call):
        self.add(0)
        history = self.history()
        s = history['source']['summary']
        self.assertEqual(s['daily_paid'],s['paid'])
        tool = dict(type='function', id='call1', function=dict(name='collection_analysis',arguments='{}'))
        call.side_effect = [(tool,dict(model='mock')), (dict(summary='进度稳定',observations='关注租金',risks='逾期',actions='核实',ids=[]),dict(model='mock'))]
        analyzer.dispatch('analyze',self.path,dict(fingerprint=history['fingerprint']))
        messages = call.call_args.args[0]
        self.assertEqual(messages[-1]['tool_call_id'], 'call1')
        self.assertIn('collection-analysis', messages[-1]['content'])
        self.assertTrue(self.history()['records'][0]['current'])
        self.add(2)
        self.assertIsNone(self.history()['source']['summary']['daily_paid'])
        self.assertFalse(self.history()['records'][0]['current'])

    def test_five_days(self):
        previous = 0
        for i in range(5):
            self.add(i)
            source = self.history()['source']
            summary = source['summary']
            self.assertEqual(summary['daily_paid'],summary['paid']-previous)
            self.assertEqual(sum(f['balance'] for f in source['fees']),summary['balance'])
            self.assertEqual(sum(b['balance_cents'] for b in source['bills'].values()),summary['balance'])
            self.assertEqual(len(source['trend']),i+1)
            previous = summary['paid']
