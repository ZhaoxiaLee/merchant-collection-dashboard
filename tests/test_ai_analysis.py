import unittest
from unittest.mock import patch
from tests import test_ai_context
from ai import analyzer, operations, validator


class Operations(test_ai_context.Context):
    def test_rules(self):
        self.add(0)
        h = self.history()
        source = h['source']
        bills = source['bills']
        keys = [(b['priority'],-b['balance_cents']) for b in bills.values()]
        self.assertEqual(keys,sorted(keys))
        preview = operations.prepare(source,'strategy','masked')
        self.assertNotIn('merchant',str(preview))
        self.assertNotIn('bill_id',str(preview))
        opts = dict(fingerprint=h['fingerprint'],mode='masked')
        with self.assertRaisesRegex(ValueError,'授权'):
            analyzer.dispatch('arrears',self.path,opts)
        opts['authorized'] = True
        def mock(task,data):
            from ai.manager import catalog
            name = catalog()[0][task]
            if '分类字符串' in name:
                response = {k:'总部审批流程' if '总部' in v['reason'] else '待核实' for k,v in data.items()}
            elif 'strategy 和 message' in name:
                response = {k:dict(strategy='核实付款安排',message='请问付款进度如何？') for k in data}
            else:
                response = dict(summary='进度稳定',observations='关注租金',risks='逾期',actions='核实',ids=[])
            return response,dict(model='mock')
        with patch('ai.manager.run',side_effect=mock):
            for kind in ('arrears','strategy','report'):
                result = analyzer.dispatch(kind,self.path,opts)['result']
                if kind=='strategy':
                    self.assertEqual(list(result),list(bills))
                else:
                    self.assertEqual(sum(g['balance'] for g in result['groups'].values()),source['summary']['balance'])
                    for k,b in bills.items():
                        if '总部' in (b['reason'] or ''):
                            self.assertEqual(result['categories'][k],'总部审批流程')
        self.assertEqual(self.history()['source'],source)
        self.assertEqual(len(self.history()['records']),3)

    def test_invalid(self):
        for text in ('百货商户的付款渠道较多元','重点核实付款节点','核查财务凭证'):
            validator.verify_text(text)
        for text in ('收缴率99%', '余额三万元','欠款五万','回款两成','百分之十'):
            with self.assertRaises(ValueError):
                validator.verify_text(text)
        with self.assertRaises(ValueError):
            validator.narrative(dict(summary='正常',observations='正常',risks='无',actions='核实',ids=['B9']),['B1'])

    def test_empty(self):
        self.add(0)
        self.c.execute('UPDATE snapshots SET paid_cents=due_cents,balance_cents=0')
        self.c.execute('UPDATE bills SET paid_cents=due_cents,balance_cents=0')
        self.c.commit()
        h = self.history()
        for kind in ('arrears','strategy'):
            r = analyzer.dispatch(kind,self.path,dict(fingerprint=h['fingerprint'],authorized=True,mode='masked'))
            self.assertEqual(r['usage'],[])
